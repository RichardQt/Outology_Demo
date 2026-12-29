"""FastAPI 后端接口与双模式自然语言 Agent 自动化测试集（含审计 M2-M5 / m1-m7 回归测试）。"""

from __future__ import annotations

import json
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from backend.api.app import create_app


@pytest.fixture(scope="module")
def client() -> TestClient:
    app = create_app()
    return TestClient(app)


def test_api_health_and_ontology(client: TestClient) -> None:
    r_h = client.get("/api/health")
    assert r_h.status_code == 200
    assert "charset=utf-8" in r_h.headers["content-type"].lower()
    health = r_h.json()
    assert health["status"] == "ok"
    assert health["ontology_classes"] == 21
    assert health["base_triples"] == 679
    assert health["inferred_triples"] == 2167
    assert health["policy"]["transfer_safety_limit"] == 0.9

    r_o = client.get("/api/ontology")
    assert r_o.status_code == 200
    ont = r_o.json()
    assert ont["class_count"] == 21
    assert len(ont["inheritance_edges"]) == 16
    assert ont["total_object_property_count"] == 23
    assert len(ont["object_properties"]) == 15
    assert len(ont["data_properties"]) == 23
    assert len(ont["rules"]) == 9


def test_api_topology_and_what_if_simulation(client: TestClient) -> None:
    r_t = client.get("/api/topology")
    assert r_t.status_code == 200
    topo = r_t.json()

    feeders = {f["feeder_id"]: f for f in topo["feeders"]}
    assert feeders["Feeder_X"]["derived_load_kw"] == 3600.0
    assert feeders["Feeder_X"]["load_status"] == "Overloaded"
    assert feeders["Feeder_Y"]["derived_load_kw"] == 1500.0
    assert feeders["Feeder_Z"]["derived_load_kw"] == 2900.0
    assert feeders["Feeder_Z"]["load_status"] == "HeavyLoad"
    assert topo["outage"]["total_affected_households"] == 0

    orders = {o["order_id"]: o for o in topo["maintenance_orders"]}
    assert orders["WO-2026-01"]["is_currently_locked"] is False
    assert orders["WO-2026-02"]["is_currently_locked"] is True

    # What-if: 断 S1 + 合 L1，应看到反向供电边且 Feeder_Y=4100kW
    r_sim = client.post("/api/simulate", json={"switch_overrides": {"S1": False, "L1": True}})
    assert r_sim.status_code == 200
    sim = r_sim.json()
    assert sim["outage"]["total_affected_households"] == 0
    sim_feeders = {f["feeder_id"]: f for f in sim["feeders"]}
    assert sim_feeders["Feeder_X"]["derived_load_kw"] == 1000.0
    assert sim_feeders["Feeder_Y"]["derived_load_kw"] == 4100.0
    assert any(e["edge_type"] == "energizes" and e["is_reversed"] for e in sim["edges"])

    # What-if 试图操作 Active 闭锁开关 L2 应上报闭锁违规
    r_lock = client.post("/api/simulate", json={"switch_overrides": {"L2": True}})
    assert r_lock.status_code == 200
    assert any("L2" in v and "WO-2026-02" in v for v in r_lock.json()["lock_violations"])


def test_api_topology_complete_ontology_entities_and_attributes(client: TestClient) -> None:
    """校验网页拓扑接口完整覆盖本体 ABox 全部 45 个实体及关键属性（零遗漏）。"""
    r = client.get("/api/topology")
    assert r.status_code == 200
    topo = r.json()

    nodes_by_id = {n["id"]: n for n in topo["nodes"]}
    feeders_by_id = {f["feeder_id"]: f for f in topo["feeders"]}

    # 1. 42 个节点 + 3 条馈线容器 = 45 个 ABox 实体零遗漏
    assert len(nodes_by_id) == 42
    assert len(feeders_by_id) == 3

    expected_substations = {"Sub_East", "Sub_West"}
    expected_customers = {
        "Cust_Res_A",
        "Cust_Hospital_East",
        "Cust_Res_B",
        "Cust_Res_C",
        "Cust_Res_D",
        "Cust_Res_E",
        "Cust_Ind_F",
        "Cust_Ind_G",
    }
    expected_orders = {"WO-2026-01", "WO-2026-02"}
    assert expected_substations <= set(nodes_by_id)
    assert expected_customers <= set(nodes_by_id)
    assert expected_orders <= set(nodes_by_id)

    # 2. 变电站关键属性（电压等级、下辖母线/馈线、聚合负荷与户数）
    sub_east = nodes_by_id["Sub_East"]
    assert sub_east["node_type"] == "Substation"
    assert sub_east["voltage_level_kv"] == 10.0
    assert sub_east["busbars"] == ["Bus_East"]
    assert sub_east["feeders"] == ["Feeder_X"]
    assert sub_east["derived_load_kw"] == 3600.0
    assert sub_east["household_count"] == 1600

    sub_west = nodes_by_id["Sub_West"]
    assert sub_west["node_type"] == "Substation"
    assert sub_west["voltage_level_kv"] == 10.0
    assert sub_west["busbars"] == ["Bus_West"]
    assert sub_west["feeders"] == ["Feeder_Y", "Feeder_Z"]
    assert sub_west["derived_load_kw"] == 4400.0
    assert sub_west["household_count"] == 1800

    # 3. 普通用户与重要用户/VIP 区分
    vip = nodes_by_id["Cust_Hospital_East"]
    assert vip["node_type"] == "ImportantCustomer"
    assert vip["is_important_customer"] is True
    assert vip["priority_level"] == 1
    assert vip["household_count"] == 1
    assert vip["served_by_transformer"] == "Trans_B"
    assert vip["is_affected_by_outage"] is False

    for cid in expected_customers - {"Cust_Hospital_East"}:
        c = nodes_by_id[cid]
        assert c["node_type"] == "OrdinaryCustomer"
        assert c["is_important_customer"] is False
        assert c["priority_level"] == 3
        assert c["household_count"] > 0
        assert c["served_by_transformer"] is not None

    # 4. 一次设备电压等级、开关常态/当前态、配变负荷与户数、闭锁状态齐全
    assert nodes_by_id["Bus_East"]["voltage_level_kv"] == 10.0
    assert nodes_by_id["S1"]["normal_closed"] is True
    assert nodes_by_id["S1"]["is_closed"] is True
    assert nodes_by_id["L2"]["normal_closed"] is False
    assert nodes_by_id["L2"]["is_maintenance_locked"] is True
    assert nodes_by_id["L2"]["connects_feeders"] == ["Feeder_X", "Feeder_Z"]
    assert nodes_by_id["Line_X2"]["derived_load_kw"] == 1400.0
    assert nodes_by_id["Line_X2"]["household_count"] == 500
    assert nodes_by_id["Trans_B"]["served_customers"] == ["Cust_Hospital_East", "Cust_Res_B"]
    assert feeders_by_id["Feeder_X"]["voltage_level_kv"] == 10.0
    assert feeders_by_id["Feeder_X"]["household_count"] == 1600

    # 5. 变电站-母线、配变-用户、检修工单关联边完整
    edge_types = {e["edge_type"] for e in topo["edges"]}
    assert {"substation_busbar", "serves_customer", "maintenance", "protects", "energizes", "tie_link"} <= edge_types

    # 6. S1 断开推演后，受影响用户节点同步标红/停电告警
    r_sim = client.post("/api/simulate", json={"switch_overrides": {"S1": False}})
    assert r_sim.status_code == 200
    sim_nodes = {n["id"]: n for n in r_sim.json()["nodes"]}
    assert sim_nodes["Cust_Hospital_East"]["is_affected_by_outage"] is True
    assert sim_nodes["Cust_Hospital_East"]["critical_alert_level"] == "一级保电告警"
    assert sim_nodes["Cust_Res_B"]["is_affected_by_outage"] is True
    assert sim_nodes["Cust_Res_C"]["is_affected_by_outage"] is True
    assert sim_nodes["Cust_Res_A"]["is_affected_by_outage"] is False


def test_api_five_benchmark_questions_match_phase1(client: TestClient) -> None:
    r_list = client.get("/api/questions")
    assert r_list.status_code == 200
    assert [q["question_id"] for q in r_list.json()] == ["q1", "q2", "q3", "q4", "q5"]

    r_all = client.post("/api/questions/run-all")
    assert r_all.status_code == 200
    data = r_all.json()
    assert data["total"] == 5
    by_id = {item["question_id"]: item for item in data["results"]}

    q1 = by_id["q1"]
    assert q1["structured_result"]["de_energized_transformers"] == ["Trans_B", "Trans_C"]
    assert q1["structured_result"]["total_affected_households"] == 1200
    assert any("城东人民医院" in a for a in q1["structured_result"]["critical_alerts"])
    assert len(q1["proof_trace"]) >= 6

    q2 = by_id["q2"]
    assert q2["structured_result"]["overloaded_feeders"] == ["Feeder_X"]
    assert q2["structured_result"]["heavyload_feeders"] == ["Feeder_Z"]
    assert q2["structured_result"]["post_transfer_feeders"]["Feeder_X"]["derived_load_kw"] == 2400.0
    assert q2["structured_result"]["post_transfer_feeders"]["Feeder_Y"]["derived_load_kw"] == 2700.0

    q3 = by_id["q3"]
    assert q3["structured_result"]["feasible"] is False
    assert len(q3["structured_result"]["rejection_reasons"]) == 3

    q4 = by_id["q4"]
    assert q4["structured_result"]["order_status"] == "Planned"
    assert q4["structured_result"]["is_currently_locked"] is False
    assert q4["structured_result"]["without_pre_transfer_households"] == 1200
    assert q4["structured_result"]["with_pre_transfer_households"] == 500
    assert q4["structured_result"]["reduced_outage_households"] == 700

    q5 = by_id["q5"]
    assert q5["structured_result"]["suspect_equipment"] == ["S1", "Line_X2"]
    assert q5["structured_result"]["refined_with_prot_s1"] == ["S1"]
    assert q5["structured_result"]["supply_direction_reversed"] is True
    assert q5["structured_result"]["post_outage_households"] == 0
    assert q5["structured_result"]["feeders"]["Feeder_Y"]["derived_load_kw"] == 4100.0


def test_api_chat_local_parser_and_variants(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """覆盖 5 题自然语言 + 自由变体（含 m2 的减负荷 / 可行吗 / 英文 s1 open?）。"""
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    cases = [
        ("馈线X的分段开关S1断开后，哪些配变失电？影响多少户？", "simulate_switch_outage", "1200"),
        ("当前哪些设备过载了？该怎么10kV转供缓解？", "detect_overload_and_relief", "2400"),
        ("怎么给馈线X减负荷", "detect_overload_and_relief", "2400"),
        ("能不能直接合上联络开关L2把负荷转到馈线Z？", "evaluate_transfer", "不可行"),
        ("合上联络开关L1可行吗", "evaluate_transfer", "不可行"),
        ("计划执行检修工单WO-2026-01前评估一下停电影响和预转供", "assess_maintenance", "500"),
        ("配变B和配变C同时失电，配变A正常，反推故障点并模拟断开S1合上L1", "locate_fault_and_simulate", "S1"),
        ("如果分段开关S2断开会停多少户？", "simulate_switch_outage", "700"),
        ("s1 open?", "simulate_switch_outage", "1200"),
        ("配电网本体模型里一共有哪些核心类和推理规则？", "query_ontology", "21"),
    ]
    for question, expected_intent, expected_substr in cases:
        resp = client.post("/api/chat", json={"question": question})
        assert resp.status_code == 200, f"问题「{question}」失败: {resp.text}"
        body = resp.json()
        assert body["translator_mode"] == "local_parser"
        assert body["parsed_query"]["intent"] == expected_intent
        assert expected_substr in body["answer"], f"问题「{question}」回答缺少 {expected_substr}: {body['answer']}"
        if expected_intent != "query_ontology":
            assert len(body["proof_trace"]) >= 1


def test_api_chat_unknown_entities_rejected_not_swapped(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """回归 M2：提及本体中不存在的实体时必须返回 404，绝不静默替换成 S1/WO-2026-01 或概览。"""
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    unknown_questions = [
        ("S9断开后哪些用户失电", "S9"),
        ("S3断开后哪些用户失电", "S3"),
        ("断开 S_Y2", "S_Y2"),
        ("Line_X99故障怎么办", "Line_X99"),
        ("WO-2026-99 预评估", "WO-2026-99"),
        ("L3能否转供", "L3"),
        ("馈线W现在负载多少", "Feeder_W"),
        ("配变Z的负载", "Trans_Z"),
    ]
    for q, token in unknown_questions:
        r = client.post("/api/chat", json={"question": q})
        assert r.status_code == 404, f"问题「{q}」预期 404，实际 {r.status_code}: {r.text}"
        detail = r.json()["detail"]
        assert token in detail
        assert not detail.startswith("'")  # 回归 m7：不带 Python KeyError repr 引号


def test_api_chat_blank_oversized_and_unrecognized_inputs(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """回归 m1 & m5：空白与超长文本返回 422；乱码/闲聊返回 unrecognized 提示而非全网概览。"""
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    assert client.post("/api/chat", json={"question": ""}).status_code == 422
    assert client.post("/api/chat", json={"question": "   \n\t  "}).status_code == 422
    assert client.post("/api/chat", json={"question": "a" * 2001}).status_code == 422

    for noise in ["asdf!@#$%^&*1234567", "你好", "😀🎉"]:
        r = client.post("/api/chat", json={"question": noise})
        assert r.status_code == 200
        body = r.json()
        assert body["parsed_query"]["intent"] == "unrecognized"
        assert "未能识别" in body["answer"]
        assert body["proof_trace"] == []


def test_api_simulate_type_validation_and_error_format(client: TestClient) -> None:
    """回归 m5 / m6 / m7：非一次导电设备不能注入故障/隔离，超额键数被拒，错误头含 UTF-8 且 OpenAPI 含 400/404。"""
    # m6：WO-2026-01 与 Feeder_X 不是一次导电设备 -> 400
    r_wo = client.post("/api/simulate", json={"faulted_equipment": ["WO-2026-01"]})
    assert r_wo.status_code == 400
    assert "ConductingEquipment" in r_wo.json()["detail"]
    assert "charset=utf-8" in r_wo.headers["content-type"].lower()

    r_f = client.post("/api/simulate", json={"isolated_equipment": ["Feeder_X"]})
    assert r_f.status_code == 400

    # m7：404 详情不含多余 repr 单引号
    r_404 = client.post("/api/simulate", json={"switch_overrides": {"S99": False}})
    assert r_404.status_code == 404
    assert r_404.json()["detail"] == "本体中未找到实体: S99"

    # m5：超过 100 项开关覆盖返回 422
    too_many = {f"S{i}": False for i in range(101)}
    assert client.post("/api/simulate", json={"switch_overrides": too_many}).status_code == 422

    # m7：OpenAPI 显式声明了 400/404
    spec = client.get("/openapi.json").json()
    assert "400" in spec["paths"]["/api/simulate"]["post"]["responses"]
    assert "404" in spec["paths"]["/api/chat"]["post"]["responses"]


def test_api_chat_llm_env_only_no_ssrf_and_strict_entity_validation(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """回归 M3 & M4：LLM 仅读服务端环境变量（忽略请求体 llm_config 消除 SSRF），且服务端严格校验模型输出的实体与类型。"""
    # M4：未设置环境变量时，即便请求体里塞了 llm_config，也绝不发起外部 POST 请求
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    with patch("backend.agent.translator.DualModeTranslator._post_chat_completions") as mock_post:
        r_no_env = client.post(
            "/api/chat",
            json={
                "question": "S1 断开停多少户？",
                "llm_config": {"base_url": "http://127.0.0.1:9999/v1", "api_key": "evil", "model": "x"},
            },
        )
    assert r_no_env.status_code == 200
    assert not mock_post.called
    assert r_no_env.json()["translator_mode"] == "local_parser"

    # 通过服务端环境变量启用 LLM 模式（含显式关闭思考模式）
    monkeypatch.setenv("LLM_API_KEY", "test-env-key")
    monkeypatch.setenv("LLM_BASE_URL", "https://mock.local/v1")
    monkeypatch.setenv("LLM_MODEL", "mock-translator")
    monkeypatch.setenv("LLM_ENABLE_THINKING", "false")

    # /api/health 显式暴露模型与思考模式状态
    r_health_llm = client.get("/api/health")
    assert r_health_llm.status_code == 200
    assert r_health_llm.json()["llm_configured"] is True
    assert r_health_llm.json()["llm_model"] == "mock-translator"
    assert r_health_llm.json()["llm_thinking_enabled"] is False

    # 1) 正常路径：模型只产出结构化计划，请求体显式携带 enable_thinking=False，响应注明模型与思考模式
    fake_ok = {"choices": [{"message": {"content": json.dumps({"intent": "simulate_switch_outage", "switches_to_open": ["S1"]})}}]}
    with patch("backend.agent.translator.DualModeTranslator._post_chat_completions", return_value=fake_ok) as mp:
        r_ok = client.post("/api/chat", json={"question": "把 S1 拉开会停多少户？"})
    assert r_ok.status_code == 200
    assert mp.called
    sent_payload = mp.call_args.args[2]
    assert sent_payload["enable_thinking"] is False
    body = r_ok.json()
    assert body["translator_mode"] == "llm_translator"
    assert body["llm_model"] == "mock-translator"
    assert body["llm_thinking_enabled"] is False
    assert "mock-translator" in (body["translator_note"] or "")
    assert "思考模式：已关闭" in (body["translator_note"] or "")
    assert body["structured_result"]["total_affected_households"] == 1200
    assert any(step["rule_id"] == "R2" for step in body["proof_trace"])

    # 2) M3 严校验：模型幻觉出非法实体/错类型/空必填项时，绝不静默返回误导性 200
    bad_plans = [
        ({"intent": "detect_overload_and_relief", "feeder_id": "Feeder_W"}, 404),
        ({"intent": "detect_overload_and_relief", "feeder_id": "Trans_A"}, 400),
        ({"intent": "locate_fault_and_simulate", "outage_transformers": ["S1"]}, 400),
        ({"intent": "locate_fault_and_simulate", "outage_transformers": []}, 400),
        ({"intent": "evaluate_transfer", "tie_switch_id": None}, 400),
        ({"intent": "query_topology_status", "entity_id": "Feeder_999"}, 404),
    ]
    for bad_plan, expected_status in bad_plans:
        fake_bad = {"choices": [{"message": {"content": json.dumps(bad_plan)}}]}
        with patch("backend.agent.translator.DualModeTranslator._post_chat_completions", return_value=fake_bad):
            r_bad = client.post("/api/chat", json={"question": "随便问个问题"})
        assert r_bad.status_code == expected_status, f"plan={bad_plan} 预期 {expected_status}，实际 {r_bad.status_code}: {r_bad.text}"

    # 3) 外部调用异常时自动降级到本地确定性解析器
    with patch("backend.agent.translator.DualModeTranslator._post_chat_completions", side_effect=RuntimeError("network down")):
        r_fb = client.post("/api/chat", json={"question": "把 S1 拉开会停多少户？"})
    assert r_fb.status_code == 200
    assert r_fb.json()["translator_mode"] == "local_parser"
    assert r_fb.json()["structured_result"]["total_affected_households"] == 1200


def test_load_env_file_parses_and_respects_existing_env(
    tmp_path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """校验 .env 加载器兼容 BOM/引号/注释，且不覆盖已有系统环境变量。"""
    from backend.env import load_env_file

    env_file = tmp_path / ".env"
    env_file.write_text(
        "\ufeff# comment\n"
        "LLM_BASE_URL=https://api.example.com/v1 # inline comment\n"
        'LLM_API_KEY="sk-quoted-value"\n'
        "export LLM_MODEL='demo/model-v1'\n",
        encoding="utf-8",
    )
    monkeypatch.delenv("LLM_BASE_URL", raising=False)
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    monkeypatch.setenv("LLM_MODEL", "existing-shell-model")

    loaded = load_env_file(env_file)
    assert loaded == {
        "LLM_BASE_URL": "https://api.example.com/v1",
        "LLM_API_KEY": "sk-quoted-value",
    }
    assert "LLM_MODEL" not in loaded

    monkeypatch.delenv("LLM_BASE_URL", raising=False)
    monkeypatch.delenv("LLM_API_KEY", raising=False)
