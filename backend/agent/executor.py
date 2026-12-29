"""确定性本体推理执行器：严格校验 AgentQueryPlan 实体合法性后调用 GridOntologyReasoner 并输出带 Proof Trace 的回答。"""

from __future__ import annotations

from typing import Any

from rdflib import RDF, URIRef

from backend.api.schemas import (
    AgentQueryPlan,
    ChatResponse,
    GraphHighlightOut,
)
from backend.api.service import GridApiService, to_proof_out, to_transfer_out
from backend.reasoner import PD
from .translator import DualModeTranslator


class AgentExecutor:
    """神经符号执行器：翻译与推理严格解耦，所有实体经服务端类型校验，所有结论与数值 100% 由本体引擎生成。"""

    def __init__(self, service: GridApiService) -> None:
        self.service = service
        self.reasoner = service.reasoner
        self.translator = DualModeTranslator(service.get_entity_catalog())

    def _require_entity_type(self, entity_id: str, expected_class: URIRef, type_label: str) -> None:
        """校验实体存在（否则抛 KeyError->404）且属于预期 OWL 类（否则抛 ValueError->400）。"""
        uri = self.reasoner._uri(entity_id)
        if (uri, RDF.type, expected_class) not in self.reasoner._static_expanded_graph:
            raise ValueError(f"实体 {entity_id} 不是有效的{type_label} ({expected_class.split('#')[-1]})")

    def _validate_plan(self, plan: AgentQueryPlan) -> None:
        """对翻译产物（无论是本地解析还是 LLM 输出）执行统一服务端严格校验（修复 M3）。"""
        intent = plan.intent

        if intent == "simulate_switch_outage":
            if not plan.switches_to_open and not plan.faulted_equipment:
                raise ValueError("simulate_switch_outage 至少需要指定 switches_to_open 或 faulted_equipment")
            for sw in plan.switches_to_open:
                self._require_entity_type(sw, PD.Switch, "开关")
            for eq in plan.faulted_equipment:
                self._require_entity_type(eq, PD.ConductingEquipment, "一次导电设备")

        elif intent == "detect_overload_and_relief":
            if plan.feeder_id is not None:
                self._require_entity_type(plan.feeder_id, PD.Feeder, "10kV馈线")

        elif intent == "evaluate_transfer":
            if not plan.tie_switch_id:
                raise ValueError("evaluate_transfer 必须明确指定联络开关 tie_switch_id（如 L1、L2）")
            self._require_entity_type(plan.tie_switch_id, PD.TieSwitch, "联络开关")
            for seg in plan.target_segments or []:
                self._require_entity_type(seg, PD.LineSegment, "线路段")
            for sw in plan.pre_open_switches or []:
                self._require_entity_type(sw, PD.Switch, "开关")

        elif intent == "assess_maintenance":
            if not plan.order_id:
                raise ValueError("assess_maintenance 必须明确指定检修工单 order_id（如 WO-2026-01）")
            self._require_entity_type(plan.order_id, PD.MaintenanceOrder, "检修工单")

        elif intent == "locate_fault_and_simulate":
            if not plan.outage_transformers:
                raise ValueError("locate_fault_and_simulate 必须至少指定 1 台失电配变 (outage_transformers)")
            for tr in plan.outage_transformers:
                self._require_entity_type(tr, PD.DistributionTransformer, "配电变压器")
            for tr in plan.healthy_transformers:
                self._require_entity_type(tr, PD.DistributionTransformer, "配电变压器")
            for prot in plan.tripped_protections:
                self._require_entity_type(prot, PD.ProtectionDevice, "继电保护装置")
            for sw in plan.follow_up_switches:
                self._require_entity_type(sw, PD.Switch, "开关")

        elif intent == "simulate_what_if":
            if not plan.switch_overrides and not plan.faulted_equipment:
                raise ValueError("simulate_what_if 至少需要指定 switch_overrides 或 faulted_equipment")
            for sw in plan.switch_overrides:
                self._require_entity_type(sw, PD.Switch, "开关")
            for eq in plan.faulted_equipment:
                self._require_entity_type(eq, PD.ConductingEquipment, "一次导电设备")

        elif intent == "query_topology_status":
            if plan.entity_id is not None:
                # 只要明确传了 entity_id，必须真实存在于本体中（绝不静默返回全网概览）
                self.reasoner._uri(plan.entity_id)

    def answer_question(
        self,
        question: str,
        include_topology: bool = False,
    ) -> ChatResponse:
        plan, mode, note = self.translator.translate(question)
        self._validate_plan(plan)
        answer, proof_steps, structured, highlight, snap = self._execute_plan(plan, include_topology)
        _, llm_model, llm_thinking = self.translator.get_llm_status()
        return ChatResponse(
            question=question,
            translator_mode=mode,
            translator_note=note,
            llm_model=llm_model if mode == "llm_translator" else None,
            llm_thinking_enabled=llm_thinking if mode == "llm_translator" else None,
            parsed_query=plan,
            answer=answer,
            proof_trace=to_proof_out(proof_steps),
            structured_result=structured,
            highlight=highlight,
            topology_snapshot=snap,
        )

    def _execute_plan(
        self,
        plan: AgentQueryPlan,
        include_topology: bool,
    ) -> tuple[str, list, dict[str, Any], GraphHighlightOut, Any]:
        intent = plan.intent

        # 0. 未能识别的闲聊或乱码（修复 m1）
        if intent == "unrecognized":
            answer = (
                "未能识别该输入对应的配电网推理意图。请提问具体设备或调度场景，例如："
                "「S1 断开后哪些配变失电」「当前哪些设备过载」「能否通过 L2 转供至馈线 Z」"
                "「评估计划检修工单 WO-2026-01」「配变 B 和 C 失电、配变 A 正常，反推故障点」。"
            )
            return (
                answer,
                [],
                {"recognized": False},
                GraphHighlightOut(view_hint="abox"),
                None,
            )

        # 1. 本体结构查询
        if intent == "query_ontology":
            ont = self.service.get_ontology()
            rule_ids = [r.rule_id for r in ont.rules]
            answer = (
                f"当前配电网 OWL 2 本体（tbox.ttl）共定义 {ont.class_count} 个核心类、"
                f"{len(ont.inheritance_edges)} 条继承关系、{ont.total_object_property_count} 条对象属性"
                f"（图中呈现 {len(ont.object_properties)} 条主属性，{ont.inverse_property_count} 条逆属性，{ont.merged_subproperty_count} 条合并子属性）、"
                f"{len(ont.data_properties)} 条数据属性，以及 {len(ont.rules)} 条推理规则（{', '.join(rule_ids)}）。"
            )
            highlight = GraphHighlightOut(view_hint="tbox")
            return (
                answer,
                [],
                {
                    "class_count": ont.class_count,
                    "classes": [c.id for c in ont.classes],
                    "rule_ids": rule_ids,
                },
                highlight,
                None,
            )

        # 2. 开关断开或设备故障失电影响推演
        if intent == "simulate_switch_outage":
            overrides = {sw: False for sw in plan.switches_to_open}
            faults = set(plan.faulted_equipment)
            state = self.reasoner.run_state(switch_overrides=overrides, faulted_equipment=faults)
            cands, t_steps = self.reasoner.discover_outage_transfers(state)
            trace = state.proof_trace + t_steps
            best = next((c for c in cands if c.feasible), None)
            trigger_desc = []
            if plan.switches_to_open:
                trigger_desc.append(f"断开开关 {plan.switches_to_open}")
            if plan.faulted_equipment:
                trigger_desc.append(f"注入故障 {plan.faulted_equipment}")
            best_txt = (
                f"最优恢复方案：{'先断开 ' + str(best.required_open_switches) + '，再' if best.required_open_switches else ''}"
                f"合上联络开关 {best.tie_switch_id}，将 {best.transfer_segments} ({best.transfer_load_kw:.0f} kW, {best.transfer_households} 户) "
                f"转供至 {best.backup_feeder_id}（转供后 {best.backup_projected_load_kw:.0f}/{best.backup_rated_capacity_kw:.0f} kW = "
                f"{best.backup_projected_load_rate*100:.1f}%，满足 ≤{self.reasoner.policy.transfer_safety_limit*100:.0f}% 工程安全假设线"
                f"{'；' + '；'.join(best.advisory_notes) if best.advisory_notes else ''}）。"
                if best
                else "当前无满足全部硬约束的可行转供方案。"
            )
            answer = (
                f"推演条件（{'、'.join(trigger_desc)}）下，失电线路段 {state.outage.de_energized_segments}，"
                f"失电配变 {state.outage.de_energized_transformers}，共影响 {state.outage.total_affected_households} 户。"
                f"重要用户保电告警：{'；'.join(state.outage.critical_alerts) or '无'}。{best_txt}"
            )
            highlight = GraphHighlightOut(
                view_hint="abox",
                de_energized_nodes=(
                    state.outage.de_energized_segments
                    + state.outage.de_energized_transformers
                    + [c.customer_id for c in state.outage.affected_customers]
                    + plan.switches_to_open
                ),
                locked_nodes=sorted(state.maintenance_locked_equipment.keys()),
                transfer_nodes=([best.tie_switch_id] + best.transfer_segments) if best else [],
                vip_alert_nodes=list(
                    dict.fromkeys(
                        nid
                        for c in state.outage.affected_customers
                        if c.is_important
                        for nid in (c.transformer_id, c.customer_id)
                    )
                ),
                switch_overrides_applied=overrides,
            )
            structured = {
                "de_energized_segments": state.outage.de_energized_segments,
                "de_energized_transformers": state.outage.de_energized_transformers,
                "total_affected_households": state.outage.total_affected_households,
                "critical_alerts": state.outage.critical_alerts,
                "transfer_candidates": [to_transfer_out(c).model_dump() for c in cands],
            }
            snap = self.service.serialize_state(state) if include_topology else None
            return answer, trace, structured, highlight, snap

        # 3. 过载/重载检测与减载转供择优
        if intent == "detect_overload_and_relief":
            state = self.reasoner.run_state()
            target_feeder = plan.feeder_id or "Feeder_X"
            ov_f = [f for f in state.feeders.values() if f.load_status == "Overloaded"]
            hv_f = [f for f in state.feeders.values() if f.load_status == "HeavyLoad"]
            ov_t = [t for t in state.transformers.values() if t.load_status == "Overloaded"]
            cands, t_steps = self.reasoner.discover_overload_relief_transfers(state, target_feeder)
            best = next((c for c in cands if c.feasible), None)
            post = None
            post_overrides: dict[str, bool] = {}
            if best:
                post_overrides = {**{sw: False for sw in best.required_open_switches}, best.tie_switch_id: True}
                post = self.reasoner.simulate_what_if(switch_overrides=post_overrides)
            trace = state.proof_trace + t_steps + ([post.proof_trace[-1]] if post else [])
            ov_f_str = "、".join(f"{f.feeder_id}({f.derived_load_kw:.0f}/{f.rated_capacity_kw:.0f}kW={f.load_rate*100:.1f}%)" for f in ov_f) or "无"
            hv_f_str = "、".join(f"{f.feeder_id}({f.derived_load_kw:.0f}/{f.rated_capacity_kw:.0f}kW={f.load_rate*100:.1f}%)" for f in hv_f) or "无"
            ov_t_str = "、".join(f"{t.transformer_id}({t.load_rate*100:.1f}%，{t.relief_note})" for t in ov_t) or "无"
            best_str = (
                f"针对 {target_feeder}，推荐先断开 {best.required_open_switches} 再合上 {best.tie_switch_id}，"
                f"将 {best.transfer_segments} ({best.transfer_load_kw:.0f} kW) 转供至 {best.backup_feeder_id}；"
                f"校核后 {target_feeder}={post.feeders[target_feeder].derived_load_kw:.0f} kW ({post.feeders[target_feeder].load_rate*100:.1f}%, {post.feeders[target_feeder].load_status})，"
                f"{best.backup_feeder_id}={post.feeders[best.backup_feeder_id].derived_load_kw:.0f} kW ({post.feeders[best.backup_feeder_id].load_rate*100:.1f}%, {post.feeders[best.backup_feeder_id].load_status})。"
                if best and post
                else f"针对 {target_feeder} 当前无满足约束的 10kV 减载转供方案。"
            )
            answer = f"过载馈线：{ov_f_str}；重载馈线：{hv_f_str}；过载配变：{ov_t_str}。{best_str}"
            highlight = GraphHighlightOut(
                view_hint="abox",
                overloaded_nodes=[t.transformer_id for t in ov_t],
                heavyload_nodes=[f.feeder_id for f in hv_f],
                locked_nodes=sorted(state.maintenance_locked_equipment.keys()),
                transfer_nodes=(best.required_open_switches + [best.tie_switch_id] + best.transfer_segments) if best else [],
                switch_overrides_applied=post_overrides,
            )
            structured = {
                "overloaded_feeders": [f.feeder_id for f in ov_f],
                "heavyload_feeders": [f.feeder_id for f in hv_f],
                "baseline_feeders": {
                    fid: {
                        "derived_load_kw": f.derived_load_kw,
                        "rated_capacity_kw": f.rated_capacity_kw,
                        "load_rate": f.load_rate,
                        "load_status": f.load_status,
                    }
                    for fid, f in state.feeders.items()
                },
                "overloaded_transformers": [t.transformer_id for t in ov_t],
                "overloaded_transformer_details": [
                    {
                        "id": t.transformer_id,
                        "current_load_kw": t.current_load_kw,
                        "rated_capacity_kw": t.rated_capacity_kw,
                        "load_rate": t.load_rate,
                        "relief_note": t.relief_note,
                    }
                    for t in ov_t
                ],
                "transfer_candidates": [to_transfer_out(c).model_dump() for c in cands],
                "post_transfer_feeders": {
                    fid: {
                        "derived_load_kw": f.derived_load_kw,
                        "rated_capacity_kw": f.rated_capacity_kw,
                        "load_rate": f.load_rate,
                        "load_status": f.load_status,
                    }
                    for fid, f in post.feeders.items()
                }
                if post
                else {},
            }
            snap = self.service.serialize_state(post or state) if include_topology else None
            return answer, trace, structured, highlight, snap

        # 4. 指定联络开关转供可行性判定
        if intent == "evaluate_transfer":
            state = self.reasoner.run_state()
            ts = plan.tie_switch_id
            assert ts is not None
            cand, steps = self.reasoner.evaluate_tie_switch_transfer(
                state,
                tie_switch_id=ts,
                target_segments=plan.target_segments,
                pre_open_switches=plan.pre_open_switches,
                check_direct_close_loop=plan.check_direct_close_loop,
            )
            trace = [s for s in state.proof_trace if s.rule_id in {"R1", "R7"}] + steps
            if cand.feasible:
                answer = (
                    f"经 {ts} 将 {cand.transfer_segments} ({cand.transfer_load_kw:.0f} kW) 转供至 {cand.backup_feeder_id} 判定为【可行】"
                    f"（转供后负载率 {cand.backup_projected_load_rate*100:.1f}% ≤ {self.reasoner.policy.transfer_safety_limit*100:.0f}% 工程安全假设线）。"
                )
            else:
                reasons = "；".join(f"（{i}）{r}" for i, r in enumerate(cand.rejection_reasons, start=1))
                answer = f"经 {ts} 向 {cand.backup_feeder_id} 转供判定为【不可行】，共 {len(cand.rejection_reasons)} 项拒因：{reasons}。"
            highlight = GraphHighlightOut(
                view_hint="abox",
                locked_nodes=sorted(state.maintenance_locked_equipment.keys()),
                transfer_nodes=[ts] + cand.transfer_segments,
            )
            snap = self.service.serialize_state(state) if include_topology else None
            return answer, trace, to_transfer_out(cand).model_dump(), highlight, snap

        # 5. 检修工单预评估
        if intent == "assess_maintenance":
            oid = plan.order_id
            assert oid is not None
            res = self.reasoner.assess_maintenance_order(oid)
            pre = res.recommended_pre_transfer
            pre_txt = (
                f"推荐同步合上 {pre.tie_switch_id} 预转 {pre.transfer_segments} ({res.reduced_outage_households} 户) 至 {pre.backup_feeder_id}，"
                f"停电户数由 {res.without_pre_transfer_outage.total_affected_households} 户降至 "
                f"{res.with_pre_transfer_outage.total_affected_households} 户。"
                if pre and res.with_pre_transfer_outage
                else "当前无可行预转供方案。"
            )
            alerts = res.with_pre_transfer_outage.critical_alerts if res.with_pre_transfer_outage else res.without_pre_transfer_outage.critical_alerts
            answer = (
                f"工单 {res.order_id}（状态 {res.order_status}，目标 {res.target_equipment_id}）："
                f"当前运行态闭锁={res.is_currently_locked}；检修窗口需拉开 {res.isolation_switches} 隔离，"
                f"无预转供停电 {res.without_pre_transfer_outage.total_affected_households} 户；{pre_txt}"
                f"保电告警：{'；'.join(alerts) or '无'}。"
            )
            overrides = {sw: False for sw in res.isolation_switches}
            if pre:
                overrides[pre.tie_switch_id] = True
            snap_state = self.reasoner.run_state(
                switch_overrides=overrides,
                isolated_equipment={res.target_equipment_id},
                extra_locked_equipment={res.target_equipment_id: res.order_id},
            )
            highlight = GraphHighlightOut(
                view_hint="abox",
                de_energized_nodes=(
                    snap_state.outage.de_energized_segments
                    + snap_state.outage.de_energized_transformers
                    + [c.customer_id for c in snap_state.outage.affected_customers]
                ),
                locked_nodes=sorted(snap_state.maintenance_locked_equipment.keys()),
                transfer_nodes=([pre.tie_switch_id] + pre.transfer_segments) if pre else [],
                vip_alert_nodes=list(
                    dict.fromkeys(
                        nid
                        for c in snap_state.outage.affected_customers
                        if c.is_important
                        for nid in (c.transformer_id, c.customer_id)
                    )
                ),
                switch_overrides_applied=overrides,
            )
            structured = {
                "order_id": res.order_id,
                "order_status": res.order_status,
                "is_currently_locked": res.is_currently_locked,
                "target_equipment_id": res.target_equipment_id,
                "isolation_switches": res.isolation_switches,
                "without_pre_transfer_households": res.without_pre_transfer_outage.total_affected_households,
                "with_pre_transfer_households": res.with_pre_transfer_outage.total_affected_households if res.with_pre_transfer_outage else None,
                "reduced_outage_households": res.reduced_outage_households,
                "recommended_pre_transfer": to_transfer_out(pre).model_dump() if pre else None,
                "critical_alerts": alerts,
                "post_transfer_feeders": {
                    fid: {
                        "derived_load_kw": f.derived_load_kw,
                        "rated_capacity_kw": f.rated_capacity_kw,
                        "load_rate": f.load_rate,
                        "load_status": f.load_status,
                    }
                    for fid, f in res.post_transfer_feeders.items()
                },
            }
            snap = self.service.serialize_state(snap_state) if include_topology else None
            return answer, res.proof_trace, structured, highlight, snap

        # 6. 反向故障溯源 + 可选后续 What-if 校核
        if intent == "locate_fault_and_simulate":
            loc = self.reasoner.locate_fault_upstream(
                plan.outage_transformers,
                plan.healthy_transformers,
                plan.tripped_protections,
            )
            trace = list(loc.proof_trace)
            sim = None
            sim_txt = ""
            if plan.follow_up_switches:
                sim = self.reasoner.simulate_what_if(switch_overrides=plan.follow_up_switches)
                trace.extend(sim.proof_trace)
                status_zh = {"Overloaded": "过载", "HeavyLoad": "负荷较重", "Normal": "正常"}
                f_brief = "、".join(
                    f"{fid} 为 {f.derived_load_kw:.0f} kW（{f.load_rate*100:.1f}%，{status_zh.get(f.load_status, f.load_status)}）"
                    for fid, f in sorted(sim.feeders.items())
                )
                sim_txt = (
                    f" 模拟开关调整后：停电 {sim.outage.total_affected_households} 户，"
                    f"并网冲突 {len(sim.loop_warnings)} 处、检修锁定冲突 {len(sim.lock_violations)} 处，各线路负荷：{f_brief}。"
                )
            answer = (
                f"根据停电范围倒推，最可能出问题的是 {' 或 '.join(loc.suspect_equipment)}"
                f"（锁定结果：{'、'.join(loc.refined_root_cause)}）。{loc.explanation}{sim_txt}"
            )
            highlight = GraphHighlightOut(
                view_hint="abox",
                suspect_nodes=list(loc.suspect_equipment),
                transfer_nodes=[k for k, v in plan.follow_up_switches.items() if v],
                switch_overrides_applied=dict(plan.follow_up_switches),
            )
            structured = {
                "suspect_equipment": loc.suspect_equipment,
                "refined_root_cause": loc.refined_root_cause,
                "tripped_protections": loc.tripped_protections,
                "explanation": loc.explanation,
                "post_outage_households": sim.outage.total_affected_households if sim else None,
                "loop_warnings": list(sim.loop_warnings) if sim else [],
                "lock_violations": list(sim.lock_violations) if sim else [],
                "feeders": {
                    fid: {
                        "derived_load_kw": f.derived_load_kw,
                        "rated_capacity_kw": f.rated_capacity_kw,
                        "load_rate": f.load_rate,
                        "load_status": f.load_status,
                    }
                    for fid, f in sim.feeders.items()
                }
                if sim
                else {},
            }
            snap = self.service.serialize_state(sim) if (include_topology and sim) else None
            return answer, trace, structured, highlight, snap

        # 7. What-if 变位仿真
        if intent == "simulate_what_if":
            sim = self.reasoner.simulate_what_if(
                switch_overrides=plan.switch_overrides,
                faulted_equipment=set(plan.faulted_equipment),
            )
            f_brief = "、".join(
                f"{fid}={f.derived_load_kw:.0f}/{f.rated_capacity_kw:.0f}kW({f.load_rate*100:.1f}%, {f.load_status})"
                for fid, f in sorted(sim.feeders.items())
            )
            warn_parts = []
            if sim.loop_warnings:
                warn_parts.append(f"合环告警：{'；'.join(sim.loop_warnings)}")
            if sim.lock_violations:
                warn_parts.append(f"检修闭锁违规：{'；'.join(sim.lock_violations)}")
            answer = (
                f"What-if 模拟开关变位 {plan.switch_overrides} 完成：当前停电 {sim.outage.total_affected_households} 户，"
                f"各馈线动态负荷：{f_brief}。" + (" ".join(warn_parts) if warn_parts else "无合环及闭锁违规。")
            )
            highlight = GraphHighlightOut(
                view_hint="abox",
                de_energized_nodes=sim.outage.de_energized_segments + sim.outage.de_energized_transformers,
                locked_nodes=sorted(sim.maintenance_locked_equipment.keys()),
                transfer_nodes=[k for k, v in plan.switch_overrides.items() if v],
                switch_overrides_applied=dict(plan.switch_overrides),
            )
            structured = {
                "outage_households": sim.outage.total_affected_households,
                "loop_warnings": sim.loop_warnings,
                "lock_violations": sim.lock_violations,
                "feeders": {
                    fid: {
                        "derived_load_kw": f.derived_load_kw,
                        "rated_capacity_kw": f.rated_capacity_kw,
                        "load_rate": f.load_rate,
                        "load_status": f.load_status,
                    }
                    for fid, f in sim.feeders.items()
                },
            }
            snap = self.service.serialize_state(sim) if include_topology else None
            return answer, sim.proof_trace, structured, highlight, snap

        # 8. 通用电网运行态 / 单设备状态查询
        state = self.reasoner.run_state()
        if plan.entity_id and plan.entity_id in state.feeders:
            f = state.feeders[plan.entity_id]
            answer = (
                f"{f.label} ({f.feeder_id}) 当前动态聚合负荷 {f.derived_load_kw:.0f}/{f.rated_capacity_kw:.0f} kW "
                f"（负载率 {f.load_rate*100:.1f}%，状态 {f.load_status}），由带电配变 {f.supplied_transformers} 聚合得出，"
                f"距 {self.reasoner.policy.transfer_safety_limit*100:.0f}% 安全假设线剩余裕度 {f.available_safety_margin_kw:.0f} kW。"
            )
        elif plan.entity_id and plan.entity_id in state.transformers:
            t = state.transformers[plan.entity_id]
            answer = (
                f"{t.label} ({t.transformer_id}) 当前带电={t.is_energized}，由 {t.currently_supplied_by} 供电，"
                f"负荷 {t.current_load_kw:.0f}/{t.rated_capacity_kw:.0f} kW（负载率 {t.load_rate*100:.1f}%，状态 {t.load_status}）。"
                + (f" {t.relief_note}" if t.relief_note else "")
            )
        elif plan.entity_id and plan.entity_id in state.switch_states:
            sw = plan.entity_id
            lock_o = state.maintenance_locked_equipment.get(sw)
            answer = (
                f"开关 {sw} 当前状态={'闭合' if state.switch_states[sw] else '断开'}，"
                f"{'被 Active 工单 ' + lock_o + ' 闭锁' if lock_o else '当前未被 Active 检修闭锁'}。"
            )
        elif plan.entity_id:
            en = plan.entity_id in state.energized_equipment
            sup = state.currently_supplied_by.get(plan.entity_id)
            answer = f"实体 {plan.entity_id} 当前带电态={en}，实际供电馈线={sup or '无'}。"
        else:
            f_brief = "；".join(
                f"{fid}: {f.derived_load_kw:.0f}/{f.rated_capacity_kw:.0f}kW ({f.load_rate*100:.1f}%, {f.load_status})"
                for fid, f in sorted(state.feeders.items())
            )
            answer = (
                f"当前配网基线运行态：{len(state.energized_equipment)} 个一次设备带电，停电 0 户；"
                f"Active 闭锁设备 {state.maintenance_locked_equipment}，Planned 计划工单(未闭锁) {state.planned_maintenance_orders}；"
                f"各馈线动态负荷：{f_brief}。"
            )
        highlight = GraphHighlightOut(
            view_hint="abox",
            overloaded_nodes=[tid for tid, t in state.transformers.items() if t.load_status == "Overloaded"],
            heavyload_nodes=[fid for fid, f in state.feeders.items() if f.load_status == "HeavyLoad"],
            locked_nodes=sorted(state.maintenance_locked_equipment.keys()),
        )
        structured = {
            "entity_id": plan.entity_id,
            "feeders": {
                fid: {
                    "derived_load_kw": f.derived_load_kw,
                    "rated_capacity_kw": f.rated_capacity_kw,
                    "load_rate": f.load_rate,
                    "load_status": f.load_status,
                }
                for fid, f in state.feeders.items()
            },
            "maintenance_locked_equipment": state.maintenance_locked_equipment,
            "planned_maintenance_orders": state.planned_maintenance_orders,
        }
        snap = self.service.serialize_state(state) if include_topology else None
        return answer, state.proof_trace, structured, highlight, snap
