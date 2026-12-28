"""第一阶段独立审计发现缺陷的回归测试集（不改动沙盘原文件，所有改数实验均在临时副本中进行）。"""

from __future__ import annotations

from pathlib import Path

import pytest
from rdflib import Literal, RDF, XSD

from backend.reasoner import GridOntologyReasoner, PD

ROOT = Path(__file__).resolve().parents[1]
TBOX_PATH = ROOT / "ontology" / "tbox.ttl"
ABOX_PATH = ROOT / "ontology" / "abox_sandbox.ttl"


def _copy_abox_with_replacements(tmp_path: Path, replacements: list[tuple[str, str]], append_ttl: str = "") -> Path:
    text = ABOX_PATH.read_text(encoding="utf-8")
    for old, new in replacements:
        assert old in text, f"副本替换失败，未找到片段: {old}"
        text = text.replace(old, new, 1)
    if append_ttl:
        text = text + "\n" + append_ttl + "\n"
    dst = tmp_path / "abox_copy.ttl"
    dst.write_text(text, encoding="utf-8")
    return dst


def _copy_tbox_with_append(tmp_path: Path, append_ttl: str) -> Path:
    text = TBOX_PATH.read_text(encoding="utf-8") + "\n" + append_ttl + "\n"
    dst = tmp_path / "tbox_copy.ttl"
    dst.write_text(text, encoding="utf-8")
    return dst


# ----------------------------------------------------------------------
# D1 [严重]：故障区段/隔离区段未存入 ReasoningState，导致 discover_outage_transfers 误将其划入转供范围
# ----------------------------------------------------------------------
def test_reg_d1_faulted_segment_excluded_from_outage_transfer() -> None:
    reasoner = GridOntologyReasoner(TBOX_PATH, ABOX_PATH)
    # 仅给 Line_X2 注入故障，调用方不手动额外传 blocked_ids
    state = reasoner.run_state(faulted_equipment={"Line_X2"})
    assert "Line_X2" in state.faulted_equipment

    cands, _ = reasoner.discover_outage_transfers(state)
    l1 = next(c for c in cands if c.tie_switch_id == "L1")
    l2 = next(c for c in cands if c.tie_switch_id == "L2")

    # L1 只能转供无故障的 Line_X3（700 户、1200 kW），不得把故障的 Line_X2 划入转供范围
    assert l1.feasible is True
    assert l1.transfer_segments == ["Line_X3"]
    assert l1.transfer_transformers == ["Trans_C"]
    assert l1.transfer_households == 700
    assert "Line_X2" not in l1.transfer_segments

    # L2 直连故障段 Line_X2，必须因“严禁向故障/检修隔离区段反送电”被拒否
    assert l2.feasible is False
    assert any("严禁向故障/检修隔离区段" in r for r in l2.rejection_reasons)


# ----------------------------------------------------------------------
# D2 [中等]：What-if 推演不检查被操作开关是否处于 Active 检修闭锁
# ----------------------------------------------------------------------
def test_reg_d2_what_if_reports_active_maintenance_lock_violation(tmp_path: Path) -> None:
    abox_copy = _copy_abox_with_replacements(
        tmp_path,
        [],
        append_ttl="""
pd:WO_TEST_L1 a pd:MaintenanceOrder ;
    pd:equipmentId "WO-TEST-L1" ;
    rdfs:label "测试执行中工单(L1闭锁)"@zh ;
    pd:orderStatus "Active" ;
    pd:affectsEquipment pd:L1 .
""",
    )
    reasoner = GridOntologyReasoner(TBOX_PATH, abox_copy)
    sim = reasoner.simulate_what_if(switch_overrides={"S1": False, "L1": True})

    assert len(sim.lock_violations) >= 1
    assert any("L1" in v and "WO-TEST-L1" in v for v in sim.lock_violations)
    r9_steps = [s for s in sim.proof_trace if s.rule_id == "R9"]
    assert r9_steps and "闭锁违规" in r9_steps[-1].conclusion


# ----------------------------------------------------------------------
# D3 [中等]：中段联络开关（L2）减载断 S1+S2 会把下游末段 Line_X3（700 户）甩停电，不应判可行
# ----------------------------------------------------------------------
def test_reg_d3_mid_feeder_relief_rejects_new_downstream_outage(tmp_path: Path) -> None:
    abox_copy = _copy_abox_with_replacements(
        tmp_path,
        [
            # 扩容 Feeder_Z 到 5000 kW，使其容量足够承接 Line_X2
            ('pd:Feeder_Z a pd:Feeder ;\n    pd:equipmentId "Feeder_Z" ;\n    rdfs:label "10kV 城西 Z 线"@zh ;\n    pd:voltageLevelKV "10.0"^^xsd:decimal ;\n    pd:ratedCapacityKW "3500.0"^^xsd:decimal .',
             'pd:Feeder_Z a pd:Feeder ;\n    pd:equipmentId "Feeder_Z" ;\n    rdfs:label "10kV 城西 Z 线"@zh ;\n    pd:voltageLevelKV "10.0"^^xsd:decimal ;\n    pd:ratedCapacityKW "5000.0"^^xsd:decimal .'),
            # 解锁 L2（把 WO-2026-02 改为 Completed）
            ('pd:orderStatus "Active" ;\n    pd:scheduledWindow "2026-12-21 09:00-15:00"',
             'pd:orderStatus "Completed" ;\n    pd:scheduledWindow "2026-12-21 09:00-15:00"'),
        ],
        append_ttl="""
pd:WO_LOCK_L1 a pd:MaintenanceOrder ;
    pd:equipmentId "WO-LOCK-L1" ;
    pd:orderStatus "Active" ;
    pd:affectsEquipment pd:L1 .
""",
    )
    reasoner = GridOntologyReasoner(TBOX_PATH, abox_copy)
    state = reasoner.run_state()
    cands, _ = reasoner.discover_overload_relief_transfers(state, "Feeder_X")
    l2 = next(c for c in cands if c.tie_switch_id == "L2")

    assert l2.feasible is False
    assert any("新增停电" in r and "700" in r for r in l2.rejection_reasons)


# ----------------------------------------------------------------------
# D4 [中等]：本体物化（OutageEvent/TransferPlan）、自动读图 protectionTripped、校验 connectsFeeder
# ----------------------------------------------------------------------
def test_reg_d4_ontology_materialization_and_protection_tripped_reading(tmp_path: Path) -> None:
    # 1) 验证 OutageEvent 与 TransferPlan 在推理图中真实物化
    reasoner = GridOntologyReasoner(TBOX_PATH, ABOX_PATH)
    s1_open = reasoner.run_state(switch_overrides={"S1": False})
    outage_events = list(s1_open.inferred_graph.subjects(RDF.type, PD.OutageEvent))
    assert len(outage_events) >= 1

    reasoner.discover_outage_transfers(s1_open)
    transfer_plans = list(s1_open.inferred_graph.subjects(RDF.type, PD.TransferPlan))
    assert len(transfer_plans) >= 1

    # 2) 验证图中 pd:protectionTripped=true 会被 R8 自动读取，无需调用方显式传参
    abox_tripped = _copy_abox_with_replacements(
        tmp_path,
        [
            ('pd:Prot_S1 a pd:ProtectionDevice ;\n    pd:equipmentId "Prot_S1" ;\n    rdfs:label "S1 分段过流保护"@zh ;\n    pd:protects pd:S1 ;\n    pd:protectionTripped false .',
             'pd:Prot_S1 a pd:ProtectionDevice ;\n    pd:equipmentId "Prot_S1" ;\n    rdfs:label "S1 分段过流保护"@zh ;\n    pd:protects pd:S1 ;\n    pd:protectionTripped true .'),
        ],
    )
    reasoner_tripped = GridOntologyReasoner(TBOX_PATH, abox_tripped)
    loc = reasoner_tripped.locate_fault_upstream(["Trans_B", "Trans_C"], ["Trans_A"])
    assert "Prot_S1" in loc.tripped_protections
    assert loc.refined_root_cause == ["S1"]

    # 3) 验证 connectsFeeder 与相邻物理线路段归属不一致时启动校验报错
    abox_bad_tie = _copy_abox_with_replacements(
        tmp_path,
        [
            ("pd:connectsFeeder pd:Feeder_X , pd:Feeder_Y ;", "pd:connectsFeeder pd:Feeder_X , pd:Feeder_Z ;"),
        ],
    )
    with pytest.raises(ValueError, match="connectsFeeder"):
        GridOntologyReasoner(TBOX_PATH, abox_bad_tie)


# ----------------------------------------------------------------------
# D5 [轻微]：R1 证明链前提动态列出实际带电母线名（不再写死 Bus_East/Bus_West）
# ----------------------------------------------------------------------
def test_reg_d5_r1_premise_lists_actual_energized_busbars(tmp_path: Path) -> None:
    abox_no_east = _copy_abox_with_replacements(
        tmp_path,
        [
            ('pd:Bus_East a pd:Busbar ;\n    pd:equipmentId "Bus_East" ;\n    rdfs:label "城东变 10kV I段母线"@zh ;\n    pd:voltageLevelKV "10.0"^^xsd:decimal ;\n    pd:isPowerSource true .',
             'pd:Bus_East a pd:Busbar ;\n    pd:equipmentId "Bus_East" ;\n    rdfs:label "城东变 10kV I段母线"@zh ;\n    pd:voltageLevelKV "10.0"^^xsd:decimal ;\n    pd:isPowerSource false .'),
        ],
    )
    reasoner = GridOntologyReasoner(TBOX_PATH, abox_no_east)
    state = reasoner.run_state()
    r1 = next(s for s in state.proof_trace if s.rule_id == "R1")
    premise_text = " ".join(r1.premises)
    assert "Bus_West" in premise_text
    assert "Bus_East" not in premise_text


# ----------------------------------------------------------------------
# D6 [轻微]：evaluate_tie_switch_transfer 输入参数校验（不相连线路段报错、无关隔离开关拒否）
# ----------------------------------------------------------------------
def test_reg_d6_transfer_input_validation_and_irrelevant_switch_rejection() -> None:
    reasoner = GridOntologyReasoner(TBOX_PATH, ABOX_PATH)
    state = reasoner.run_state()

    # 1) 传入与 L1 不相连的线路段应报错
    with pytest.raises(ValueError, match="不相连|连通"):
        reasoner.evaluate_tie_switch_transfer(state, tie_switch_id="L1", target_segments=["Line_Z1"])

    # 2) 传入无关的隔离开关 S_Z1 时，克隆校核应检出合环 + 新增停电并判为不可行
    cand, _ = reasoner.evaluate_tie_switch_transfer(
        state,
        tie_switch_id="L1",
        target_segments=["Line_X3"],
        pre_open_switches=["S_Z1"],
    )
    assert cand.feasible is False
    joined = " | ".join(cand.rejection_reasons)
    assert "合环" in joined or "新增停电" in joined


# ----------------------------------------------------------------------
# D7 [轻微]：启动校验允许 TBox 扩展超过 21 个类（仅强制 >= 15）
# ----------------------------------------------------------------------
def test_reg_d7_engine_accepts_extended_tbox_above_15_classes(tmp_path: Path) -> None:
    tbox_ext = _copy_tbox_with_append(
        tmp_path,
        """
pd:DistributedGenerator a owl:Class ;
    rdfs:subClassOf pd:ConductingEquipment ;
    rdfs:label "分布式电源"@zh .
""",
    )
    reasoner = GridOntologyReasoner(tbox_ext, ABOX_PATH)
    assert len(reasoner.get_tbox_classes()) == 22


# ----------------------------------------------------------------------
# D8 [轻微]：verify_5_questions.py 在无可行方案时不崩溃而是报告 FAIL
# ----------------------------------------------------------------------
def test_reg_d8_verify_script_handles_no_feasible_plan_without_crashing(tmp_path: Path) -> None:
    from verification.verify_5_questions import run_verification

    # 把 Feeder_Y 容量缩小到 1600kW，使所有经 L1 转供都不可行
    abox_small_y = _copy_abox_with_replacements(
        tmp_path,
        [
            ('pd:Feeder_Y a pd:Feeder ;\n    pd:equipmentId "Feeder_Y" ;\n    rdfs:label "10kV 城西 Y 线"@zh ;\n    pd:voltageLevelKV "10.0"^^xsd:decimal ;\n    pd:ratedCapacityKW "5000.0"^^xsd:decimal .',
             'pd:Feeder_Y a pd:Feeder ;\n    pd:equipmentId "Feeder_Y" ;\n    rdfs:label "10kV 城西 Y 线"@zh ;\n    pd:voltageLevelKV "10.0"^^xsd:decimal ;\n    pd:ratedCapacityKW "1600.0"^^xsd:decimal .'),
        ],
    )
    exit_code = run_verification(TBOX_PATH, abox_small_y, quiet=True)
    assert exit_code == 1


# ----------------------------------------------------------------------
# D9 [轻微]：R8 反向故障溯源空嫌疑集与“传入未命中保护信号”的文案准确性
# ----------------------------------------------------------------------
def test_reg_d9_fault_localization_explanation_edge_cases() -> None:
    reasoner = GridOntologyReasoner(TBOX_PATH, ABOX_PATH)

    # 1) 嫌疑集为空时（Trans_A 既是失电又是正常），不应说 "[] 在纯拓扑上等价"
    empty_res = reasoner.locate_fault_upstream(["Trans_A"], ["Trans_A"])
    assert empty_res.suspect_equipment == []
    assert "[] 在纯拓扑上等价" not in empty_res.explanation

    # 2) 传入了保护动作信号但不在嫌疑集中时，不应说 "在无保护动作遥信时"
    miss_res = reasoner.locate_fault_upstream(
        ["Trans_B", "Trans_C"],
        ["Trans_A"],
        tripped_protections=["Prot_CB_Y"],
    )
    assert miss_res.suspect_equipment == ["S1", "Line_X2"]
    assert "无保护动作遥信" not in miss_res.explanation
    assert "Prot_CB_Y" in miss_res.explanation


# ----------------------------------------------------------------------
# D10 [严重-#4]：联络开关自身故障或处于检修隔离时，R5 必须判为不可行
# ----------------------------------------------------------------------
def test_reg_d10_faulted_or_isolated_tie_switch_rejected() -> None:
    reasoner = GridOntologyReasoner(TBOX_PATH, ABOX_PATH)

    # 1) L1 自身故障
    s_fault = reasoner.run_state(switch_overrides={"S1": False}, faulted_equipment={"L1"})
    cands_f, _ = reasoner.discover_outage_transfers(s_fault)
    l1_f = next(c for c in cands_f if c.tie_switch_id == "L1")
    assert l1_f.feasible is False
    assert any("故障或检修隔离" in r and "L1" in r for r in l1_f.rejection_reasons)

    # 2) L1 处于隔离态
    s_iso = reasoner.run_state(switch_overrides={"S1": False}, isolated_equipment={"L1"})
    l1_i, _ = reasoner.evaluate_tie_switch_transfer(s_iso, "L1")
    assert l1_i.feasible is False
    assert any("故障或检修隔离" in r and "L1" in r for r in l1_i.rejection_reasons)


# ----------------------------------------------------------------------
# D11 [中等-#5]：可视化脚本完全动态化（副本改名母线/馈线、新增顶层类、单段多配变均不崩且零重叠）
# ----------------------------------------------------------------------
def test_reg_d11_visualization_script_fully_dynamic_on_renamed_and_extended_copies(tmp_path: Path) -> None:
    from scripts.generate_visualizations import generate_all

    # 场景 1：改名 Bus_East -> Bus_East_New、Feeder_X -> Feeder_Alpha，并在 Line_Y2 下新增第 8 台配变 Trans_H
    abox_mod = _copy_abox_with_replacements(
        tmp_path,
        [
            ('pd:equipmentId "Bus_East"', 'pd:equipmentId "Bus_East_New"'),
            ('pd:equipmentId "Feeder_X"', 'pd:equipmentId "Feeder_Alpha"'),
        ],
        append_ttl="""
pd:Line_Y2 pd:physicallyConnectedTo pd:Trans_H .
pd:Trans_H a pd:DistributionTransformer ;
    pd:equipmentId "Trans_H" ;
    rdfs:label "配变 H (扩展测试台区)"@zh ;
    pd:belongsToFeeder pd:Feeder_Y ;
    pd:ratedCapacityKW "1000.0"^^xsd:decimal ;
    pd:currentLoadKW "400.0"^^xsd:decimal ;
    pd:servesCustomer pd:Cust_Test_H .

pd:Cust_Test_H a pd:OrdinaryCustomer ;
    pd:equipmentId "Cust_Test_H" ;
    rdfs:label "扩展测试用户"@zh ;
    pd:householdCount 120 ;
    pd:priorityLevel 3 ;
    pd:customerCategory "居民用电"@zh .
""",
    )
    # 场景 2：在 TBox 新增第 22 个类（且为第 6 个独立顶层类）
    tbox_mod = _copy_tbox_with_append(
        tmp_path,
        """
pd:WeatherAlert a owl:Class ;
    rdfs:label "气象预警"@zh .
""",
    )

    out_dir = tmp_path / "docs_out"
    checks = generate_all(tbox_path=tbox_mod, abox_path=abox_mod, docs_dir=out_dir, quiet=True)
    assert len(checks) == 3

    md_text = (out_dir / "ontology_visualization.md").read_text(encoding="utf-8")
    tbox_svg = (out_dir / "diagrams" / "tbox_ontology.svg").read_text(encoding="utf-8")
    abox_svg = (out_dir / "diagrams" / "abox_topology.svg").read_text(encoding="utf-8")

    # 确认动态类数（22）与新顶层类、改名后的母线/馈线、新增配变 Trans_H 全部体现在输出里
    assert "22 个核心类" in md_text
    assert 'data-class="WeatherAlert"' in tbox_svg
    assert "Bus_East_New" in abox_svg and "Feeder_Alpha" in abox_svg and "Trans_H" in abox_svg
    assert "8 台配变" in md_text


