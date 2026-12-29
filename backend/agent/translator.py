"""双模式自然语言 -> 结构化查询计划 (AgentQueryPlan) 翻译器。

硬约束：
  1. 大模型仅通过服务端环境变量 (LLM_BASE_URL / LLM_API_KEY / LLM_MODEL) 配置，
     不接受来自 HTTP 请求体的任意 URL，消除 SSRF 风险；
  2. 大模型只负责将自然语言翻译为严格符合 AgentQueryPlan 契约的 JSON，绝不编造推理结论；
  3. 本地确定性解析器严格依据本体实体目录识别实体：若用户提及不存在的设备 ID（如 S9、
     Line_X99、WO-2026-99、L3、馈线W、配变Z），直接抛出 KeyError(404)，绝不静默替换默认值；
     对无关闲聊/乱码返回 unrecognized 意图与清晰指引，不静默倾倒全网概览。
"""

from __future__ import annotations

import json
import os
import re
from typing import Literal
from urllib.parse import urlparse

import httpx

from backend.api.schemas import AgentQueryPlan


class DualModeTranslator:
    """将用户自然语言问题翻译为结构化 AgentQueryPlan。"""

    def __init__(self, entity_catalog: dict[str, list[str]]) -> None:
        self.entity_catalog = entity_catalog
        # 构造规范实体索引（忽略大小写及 _/- 差异）
        self._canonical_by_norm: dict[str, str] = {}
        self._class_by_id: dict[str, str] = {}
        for cls_name, ids in entity_catalog.items():
            for eid in ids:
                self._canonical_by_norm[self._norm(eid)] = eid
                self._class_by_id[eid] = cls_name

    @staticmethod
    def _norm(token: str) -> str:
        return token.strip().upper().replace("-", "_")

    @staticmethod
    def resolve_llm_config() -> tuple[str | None, str, str]:
        api_key = os.getenv("LLM_API_KEY") or os.getenv("OPENAI_API_KEY")
        base_url = (
            os.getenv("LLM_BASE_URL")
            or os.getenv("OPENAI_BASE_URL")
            or "https://api.openai.com/v1"
        ).rstrip("/")
        model = os.getenv("LLM_MODEL") or os.getenv("OPENAI_MODEL") or "gpt-4o-mini"
        return api_key, base_url, model

    @staticmethod
    def resolve_thinking_mode(base_url: str | None = None) -> bool | None:
        raw = os.getenv("LLM_ENABLE_THINKING")
        if raw is not None and raw.strip() != "":
            val = raw.strip().lower()
            if val in {"false", "0", "no", "off"}:
                return False
            if val in {"true", "1", "yes", "on"}:
                return True
        if base_url and "siliconflow" in base_url.lower():
            return False
        return None

    def is_llm_configured(self) -> tuple[bool, str | None]:
        api_key, _, model = self.resolve_llm_config()
        return bool(api_key), (model if api_key else None)

    def get_llm_status(self) -> tuple[bool, str | None, bool | None]:
        api_key, base_url, model = self.resolve_llm_config()
        if not api_key:
            return False, None, None
        return True, model, self.resolve_thinking_mode(base_url)

    def translate(
        self,
        question: str,
    ) -> tuple[AgentQueryPlan, Literal["llm_translator", "local_parser"], str | None]:
        """优先尝试环境变量配置的 OpenAI 兼容模型翻译，未配置或异常时降级到本地解析器。"""
        api_key, base_url, model = self.resolve_llm_config()
        if api_key:
            thinking_mode = self.resolve_thinking_mode(base_url)
            try:
                parsed_url = urlparse(base_url)
                if parsed_url.scheme not in {"http", "https"} or not parsed_url.netloc:
                    raise ValueError(f"非法 LLM_BASE_URL: {base_url}")
                plan = self._translate_with_llm(
                    question,
                    api_key,
                    base_url,
                    model,
                    enable_thinking=thinking_mode,
                )
                thinking_label = (
                    "思考模式：已关闭"
                    if thinking_mode is False
                    else ("思考模式：已开启" if thinking_mode is True else "思考模式：默认")
                )
                return (
                    plan,
                    "llm_translator",
                    f"已使用大模型 {model}（{thinking_label}）理解问题并生成查询条件；具体供电计算与结论均由本体推理引擎实算。",
                )
            except Exception as exc:  # noqa: BLE001
                plan = self._translate_locally(question)
                return (
                    plan,
                    "local_parser",
                    f"大模型 {model} 调用异常（{type(exc).__name__}），本次已切换为本地规则解析（未使用大模型）。",
                )
        plan = self._translate_locally(question)
        return plan, "local_parser", "未配置大模型密钥，本次使用本地规则解析（未使用大模型）。"

    def _translate_with_llm(
        self,
        question: str,
        api_key: str,
        base_url: str,
        model: str,
        enable_thinking: bool | None = None,
    ) -> AgentQueryPlan:
        schema_json = json.dumps(AgentQueryPlan.model_json_schema(), ensure_ascii=False)
        catalog_json = json.dumps(self.entity_catalog, ensure_ascii=False)
        system_prompt = (
            "你是配电网本体推理系统的【结构化查询翻译器】。\n"
            "严格规则：\n"
            "1. 你只能把用户自然语言翻译成符合下方 JSON Schema 的单个 JSON 对象，严禁回答业务问题、严禁编造任何数值或结论。\n"
            "2. 所有实体 ID 必须严格来自实体目录；若用户问的是不存在的设备，原样填入该设备 ID，由服务端校验报错，不要私自替换成其他设备。\n"
            "3. 若用户输入是无关闲聊或乱码，返回 {\"intent\": \"unrecognized\"}。\n"
            "4. 只输出纯 JSON，不要输出 Markdown 代码块或其他解释文字。\n"
            f"合法实体目录：{catalog_json}\n"
            f"输出 JSON Schema：{schema_json}"
        )
        payload: dict[str, object] = {
            "model": model,
            "temperature": 0,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": question},
            ],
        }
        if enable_thinking is not None:
            payload["enable_thinking"] = enable_thinking
        data = self._post_chat_completions(base_url, api_key, payload)
        content = data["choices"][0]["message"]["content"].strip()
        content = re.sub(r"<think>.*?</think>", "", content, flags=re.S).strip()
        m = re.search(r"\{.*\}", content, flags=re.S)
        if not m:
            raise ValueError("LLM 返回内容未包含合法 JSON 对象")
        return AgentQueryPlan.model_validate_json(m.group(0))

    @staticmethod
    def _post_chat_completions(base_url: str, api_key: str, payload: dict) -> dict:
        with httpx.Client(timeout=15.0) as client:
            resp = client.post(
                f"{base_url}/chat/completions",
                headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
                json=payload,
            )
            resp.raise_for_status()
            return resp.json()

    # ------------------------------------------------------------------
    # 本地确定性自然语言解析器（严格实体校验 + 未知实体报错 + 变体覆盖）
    # ------------------------------------------------------------------
    def _extract_entities_and_unknowns(self, text: str) -> tuple[dict[str, list[str]], list[str]]:
        t = text
        found: dict[str, list[str]] = {
            "switches": [],
            "tie_switches": [],
            "non_tie_switches": [],
            "segments": [],
            "transformers": [],
            "feeders": [],
            "orders": [],
            "protections": [],
        }
        unknowns: list[str] = []

        def record(raw_candidate: str, expected_prefix_hint: str | None = None) -> None:
            norm = self._norm(raw_candidate)
            if norm in self._canonical_by_norm:
                cid = self._canonical_by_norm[norm]
                cls = self._class_by_id[cid]
                if cls == "TieSwitch":
                    if cid not in found["switches"]:
                        found["switches"].append(cid)
                    if cid not in found["tie_switches"]:
                        found["tie_switches"].append(cid)
                elif cls in {"CircuitBreaker", "SectionSwitch"}:
                    if cid not in found["switches"]:
                        found["switches"].append(cid)
                    if cid not in found["non_tie_switches"]:
                        found["non_tie_switches"].append(cid)
                elif cls == "LineSegment":
                    if cid not in found["segments"]:
                        found["segments"].append(cid)
                elif cls == "DistributionTransformer":
                    if cid not in found["transformers"]:
                        found["transformers"].append(cid)
                elif cls == "Feeder":
                    if cid not in found["feeders"]:
                        found["feeders"].append(cid)
                elif cls == "MaintenanceOrder":
                    if cid not in found["orders"]:
                        found["orders"].append(cid)
                elif cls == "ProtectionDevice":
                    if cid not in found["protections"]:
                        found["protections"].append(cid)
            else:
                disp = expected_prefix_hint or raw_candidate
                if disp not in unknowns:
                    unknowns.append(disp)

        # 1. 开关模式：CB_X, S_Y1, S_Y2, S1, S9, L1, L3 等
        for m in re.finditer(r"(?<![A-Za-z0-9_])(CB[_-][A-Za-z0-9]+|S[_-][A-Za-z]\d+|S\d+|L\d+)(?![A-Za-z0-9_])", t, flags=re.I):
            record(m.group(1))

        # 2. 线路段模式：Line_X1, Line-X2, Line_X99 等
        for m in re.finditer(r"(?<![A-Za-z0-9_])(Line[_-][A-Za-z0-9]+)(?![A-Za-z0-9_])", t, flags=re.I):
            record(m.group(1))
        if not found["segments"]:
            if "段1" in t or "首段" in t:
                record("Line_X1")
            if "段2" in t or "中段" in t:
                record("Line_X2")
            if "段3" in t or "末段" in t:
                record("Line_X3")

        # 3. 配变模式：Trans_A / 配变A / 配变Z
        for m in re.finditer(r"(?<![A-Za-z0-9_])Trans[_-]?([A-Za-z0-9]+)(?![A-Za-z0-9_])", t, flags=re.I):
            cand = f"Trans_{m.group(1).upper()}"
            record(cand, cand)
        for m in re.finditer(r"配变\s*([A-Za-z0-9]+)(?![A-Za-z0-9_])", t, flags=re.I):
            cand = f"Trans_{m.group(1).upper()}"
            record(cand, cand)

        # 4. 馈线模式：Feeder_X / 馈线X / 馈线W / X线
        for m in re.finditer(r"(?<![A-Za-z0-9_])Feeder[_-]?([A-Za-z0-9]+)(?![A-Za-z0-9_])", t, flags=re.I):
            cand = f"Feeder_{m.group(1).upper()}"
            record(cand, cand)
        for m in re.finditer(r"馈线\s*([A-Za-z0-9]+)(?![A-Za-z0-9_])", t, flags=re.I):
            cand = f"Feeder_{m.group(1).upper()}"
            record(cand, cand)
        for m in re.finditer(r"(?<![A-Za-z0-9_])([A-Za-z])\s*线", t):
            cand = f"Feeder_{m.group(1).upper()}"
            record(cand, cand)

        # 5. 检修工单模式：WO-2026-01 / WO-2026-99
        for m in re.finditer(r"(?<![A-Za-z0-9_])WO[_-](\d{4})[_-](\d+)(?![A-Za-z0-9_])", t, flags=re.I):
            cand = f"WO-{m.group(1)}-{m.group(2)}"
            record(cand, cand)

        # 6. 保护装置模式：Prot_S1 / Prot_XX
        for m in re.finditer(r"(?<![A-Za-z0-9_])(Prot[_-][A-Za-z0-9_]+)(?![A-Za-z0-9_])", t, flags=re.I):
            record(m.group(1))

        return found, unknowns

    def _translate_locally(self, question: str) -> AgentQueryPlan:
        q = question.strip()
        q_lower = q.lower()
        ents, unknowns = self._extract_entities_and_unknowns(q)

        # 严格拦截不存在的实体，绝不静默替换成默认值（修复 M2）
        if unknowns:
            raise KeyError(
                f"问题中提到的实体不在当前配电网本体中: {', '.join(unknowns)}（可调用 GET /api/topology 查看有效设备列表）"
            )

        tie_switches = ents["tie_switches"]
        non_tie_switches = ents["non_tie_switches"]

        # 1. 本体结构/类/属性/规则查询
        if any(k in q for k in ["本体", "哪些类", "核心类", "对象属性", "数据属性", "推理规则", "CIM", "TBox"]):
            return AgentQueryPlan(intent="query_ontology", keyword=q)

        # 2. 检修工单预评估
        if ents["orders"] or any(k in q for k in ["检修工单", "计划检修", "工单", "预评估"]):
            order_id = ents["orders"][0] if ents["orders"] else ("WO-2026-02" if "L2" in tie_switches else "WO-2026-01")
            return AgentQueryPlan(intent="assess_maintenance", order_id=order_id)

        # 3. 反向故障溯源（可附带后续 What-if 转供校核）
        if any(k in q for k in ["反推", "溯源", "反向定位", "疑似故障", "同时上报失电", "同时失电"]):
            outage_trs: list[str] = []
            healthy_trs: list[str] = []
            for tr in ents["transformers"]:
                letter = tr.split("_")[1]
                if re.search(rf"(?:配变\s*{letter}|Trans[_-]?{letter})[^，。；,.]*正常", q, flags=re.I):
                    healthy_trs.append(tr)
                else:
                    outage_trs.append(tr)
            if not outage_trs:
                raise ValueError("反向故障溯源请至少指明失电配变（例如配变B、配变C）")

            follow_up: dict[str, bool] = {}
            if any(k in q for k in ["合上", "闭合", "全量转供", "模拟"]) and tie_switches:
                for sw in non_tie_switches:
                    follow_up[sw] = False
                if not follow_up:
                    follow_up["S1"] = False
                for ts in tie_switches:
                    follow_up[ts] = True

            return AgentQueryPlan(
                intent="locate_fault_and_simulate",
                outage_transformers=outage_trs,
                healthy_transformers=healthy_trs,
                tripped_protections=ents["protections"],
                follow_up_switches=follow_up,
            )

        # 4. 指定联络开关的转供可行性/合环校验（补齐“可行吗/行不行/可不可以”，修复 m2）
        if tie_switches and any(
            k in q for k in ["能否", "能不能", "是否可行", "可行吗", "行不行", "可不可以", "可行性", "合环", "直接合上"]
        ):
            ts = tie_switches[0]
            default_seg = ["Line_X2"] if ts == "L2" else ["Line_X3"]
            target_segs = [s for s in ents["segments"] if s.startswith("Line_X")] or default_seg
            direct_loop = any(k in q for k in ["直接合", "不先断", "合环"]) or not non_tie_switches
            pre_open = [] if direct_loop else non_tie_switches
            return AgentQueryPlan(
                intent="evaluate_transfer",
                tie_switch_id=ts,
                target_segments=target_segs,
                pre_open_switches=pre_open,
                check_direct_close_loop=direct_loop,
            )

        # 5. 过载/重载检测与减载转供方案择优（补齐“减负荷/降负荷/overload”，修复 m2）
        if any(k in q for k in ["过载", "重载", "减载", "减负荷", "降负荷", "切负荷", "缓解负荷", "缓解过载"]) or "overload" in q_lower:
            feeder_id = ents["feeders"][0] if ents["feeders"] else "Feeder_X"
            return AgentQueryPlan(intent="detect_overload_and_relief", feeder_id=feeder_id)

        # 6. What-if 组合开关变位（支持中英文断开/闭合/故障关键词，修复 m2）
        has_open = any(k in q for k in ["断开", "拉开", "分闸", "跳闸"]) or bool(
            re.search(r"\b(open|trip|disconnect)\b", q_lower)
        )
        has_close = any(k in q for k in ["合上", "闭合", "合闸"]) or bool(re.search(r"\bclose\b", q_lower))
        has_fault = any(k in q for k in ["故障", "短路", "损坏"]) or bool(re.search(r"\bfault\b", q_lower))

        if has_close and (has_open or tie_switches):
            overrides: dict[str, bool] = {}
            for sw in non_tie_switches:
                overrides[sw] = False if has_open else True
            for ts in tie_switches:
                overrides[ts] = True
            faults = ents["segments"] if has_fault else []
            return AgentQueryPlan(
                intent="simulate_what_if",
                switch_overrides=overrides,
                faulted_equipment=faults,
            )

        # 7. 开关断开或设备故障失电影响推演（不静默编造默认 S1，修复 M2）
        if has_open or has_fault or any(k in q for k in ["失电", "停电"]) or "outage" in q_lower:
            sw_open = list(non_tie_switches)
            faults = (ents["segments"] + tie_switches) if has_fault else []
            if not sw_open and not faults:
                raise ValueError("请指明要模拟断开的开关或故障设备（例如 S1、S2、Line_X2）")
            return AgentQueryPlan(
                intent="simulate_switch_outage",
                switches_to_open=sw_open,
                faulted_equipment=faults,
            )

        # 8. 常规拓扑/设备/负荷状态查询（仅当命中有效实体或明确电网状态关键词时才查询，修复 m1）
        entity = (
            (ents["feeders"] + ents["transformers"] + ents["switches"] + ents["segments"])[0]
            if (ents["feeders"] or ents["transformers"] or ents["switches"] or ents["segments"])
            else None
        )
        if entity is not None or any(
            k in q for k in ["状态", "负荷", "负载", "全网", "电网", "基线", "拓扑", "概览", "闭锁", "检修", "转供", "保电"]
        ):
            return AgentQueryPlan(intent="query_topology_status", entity_id=entity)

        # 9. 无关闲聊或乱码：明确告知未识别，绝不静默返回全网概览（修复 m1）
        return AgentQueryPlan(intent="unrecognized", keyword=q)
