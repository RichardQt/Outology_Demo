"""配电网 OWL 2 本体与混合推理引擎自动化测试集（第一阶段）。"""

from __future__ import annotations

from pathlib import Path

import pytest
from rdflib import RDF

from backend.reasoner import GridOntologyReasoner, PD

ROOT = Path(__file__).resolve().parents[1]
TBOX_PATH = ROOT / "ontology" / "tbox.ttl"
ABOX_PATH = ROOT / "ontology" / "abox_sandbox.ttl"


@pytest.fixture(scope="module")
def reasoner() -> GridOntologyReasoner:
    return GridOntologyReasoner(TBOX_PATH, ABOX_PATH)


def test_ontology_invariants_and_owlrl_closure(reasoner: GridOntologyReasoner) -> None:
    """校验 21 类定义、馈线无静态负荷、OWL-RL 对称/传递/逆属性物化生效。"""
    classes = reasoner.get_tbox_classes()
    assert len(classes) == 21
    assert {"Substation", "Feeder", "SectionSwitch", "TieSwitch", "DistributionTransformer", "LineSegment", "Customer", "Fault", "MaintenanceOrder"} <= set(classes)

    # 确认 ABox 中任何 Feeder 都没有静态 currentLoadKW
    for feeder in reasoner.abox_graph.subjects(RDF.type, PD.Feeder):
        assert (feeder, PD.currentLoadKW, None) not in reasoner.abox_graph

    state = reasoner.run_state()
    assert state.owlrl_triples_added > 0
    # 对称属性测试：ABox 中仅写了 CB_X physicallyConnectedTo Line_X1，OWL-RL 应自动补全反向
    assert (PD.Line_X1, PD.physicallyConnectedTo, PD.CB_X) in state.inferred_graph
    # 传递闭包测试：Trans_C 多跳下游于 S1、CB_X、Bus_East
    assert reasoner.is_downstream_of(state, "Trans_C", "S1")
    assert reasoner.is_downstream_of(state, "Trans_C", "CB_X")
    assert (PD.S1, PD.upstreamOf, PD.Trans_C) in state.inferred_graph


def test_planned_vs_active_maintenance_locking(reasoner: GridOntologyReasoner) -> None:
    """严格区分 Active 检修闭锁与 Planned 计划工单不闭锁。"""
    state = reasoner.run_state()
    assert state.maintenance_locked_equipment == {"L2": "WO-2026-02"}
    assert state.planned_maintenance_orders == {"Line_X2": "WO-2026-01"}
    assert "Line_X2" not in state.maintenance_locked_equipment


def test_what_if_isolation_does_not_mutate_base_graph(reasoner: GridOntologyReasoner) -> None:
    """What-if 推演在克隆图上运行，不得污染 Base Graph。"""
    before_triples = len(reasoner.base_graph)
    sim = reasoner.simulate_what_if(switch_overrides={"S1": False, "L1": True})
    assert reasoner.is_downstream_of(sim, "Line_X2", "Line_X3")
    assert len(reasoner.base_graph) == before_triples

    # 重跑基线态应恢复正向供电关系与原始负荷
    fresh_base = reasoner.run_state()
    assert reasoner.is_downstream_of(fresh_base, "Line_X3", "Line_X2")
    assert not reasoner.is_downstream_of(fresh_base, "Line_X2", "Line_X3")
    assert fresh_base.feeders["Feeder_X"].derived_load_kw == 3600.0
    assert fresh_base.feeders["Feeder_Y"].derived_load_kw == 1500.0


def test_q1_s1_open_outage_and_vip_alert(reasoner: GridOntologyReasoner) -> None:
    """验证题 1：S1 断开 -> 配变 B/C 失电 1200 户 + 城东医院一级保电告警 + L1 转供建议。"""
    state = reasoner.run_state(switch_overrides={"S1": False})
    assert state.outage.de_energized_segments == ["Line_X2", "Line_X3"]
    assert state.outage.de_energized_transformers == ["Trans_B", "Trans_C"]
    assert state.outage.total_affected_households == 1200
    assert len(state.outage.critical_alerts) == 1
    assert "城东人民医院" in state.outage.critical_alerts[0]
    assert state.feeders["Feeder_X"].derived_load_kw == 1000.0

    cands, _ = reasoner.discover_outage_transfers(state)
    best = next(c for c in cands if c.tie_switch_id == "L1")
    rej = next(c for c in cands if c.tie_switch_id == "L2")
    assert best.feasible is True
    assert best.backup_projected_load_kw == 4100.0
    assert abs(best.backup_projected_load_rate - 0.82) < 1e-4
    assert rej.feasible is False


def test_q2_overload_detection_and_feeder_relief(reasoner: GridOntologyReasoner) -> None:
    """验证题 2：区分馈线 X 过载与配变 B 低压侧本体过载，并给出先断 S2 合 L1 转供方案。"""
    state = reasoner.run_state()
    assert state.feeders["Feeder_X"].derived_load_kw == 3600.0
    assert state.feeders["Feeder_X"].load_status == "Overloaded"
    assert state.feeders["Feeder_Z"].derived_load_kw == 2900.0
    assert state.feeders["Feeder_Z"].load_status == "HeavyLoad"
    assert state.transformers["Trans_B"].load_status == "Overloaded"
    assert state.transformers["Trans_B"].relief_note is not None

    cands, _ = reasoner.discover_overload_relief_transfers(state, "Feeder_X")
    best = next(c for c in cands if c.feasible)
    assert best.tie_switch_id == "L1"
    assert best.required_open_switches == ["S2"]
    assert best.transfer_segments == ["Line_X3"]

    post = reasoner.simulate_what_if(switch_overrides={"S2": False, "L1": True})
    assert post.feeders["Feeder_X"].derived_load_kw == 2400.0
    assert post.feeders["Feeder_X"].load_status == "Normal"
    assert post.feeders["Feeder_Y"].derived_load_kw == 2700.0
    assert post.feeders["Feeder_Y"].load_status == "Normal"
    assert post.outage.total_affected_households == 0
    assert post.loop_warnings == []


def test_q3_infeasible_l2_transfer_all_three_constraints(reasoner: GridOntologyReasoner) -> None:
    """验证题 3：经 L2 直接向馈线 Z 转供同时命中 Active 闭锁 + 容量越限 + 合环三项拒因。"""
    state = reasoner.run_state()
    cand, _ = reasoner.evaluate_tie_switch_transfer(
        state,
        tie_switch_id="L2",
        target_segments=["Line_X2"],
        pre_open_switches=[],
        check_direct_close_loop=True,
    )
    assert cand.feasible is False
    assert len(cand.rejection_reasons) == 3
    joined = " | ".join(cand.rejection_reasons)
    assert "WO-2026-02" in joined
    assert "4300kW" in joined
    assert "合环" in joined


def test_q4_planned_maintenance_order_pre_assessment(reasoner: GridOntologyReasoner) -> None:
    """验证题 4：WO-2026-01 (Planned) 当前未闭锁；预评估隔离 Line_X2 并通过 L1 减少 700 户停电。"""
    res = reasoner.assess_maintenance_order("WO-2026-01")
    assert res.order_status == "Planned"
    assert res.is_currently_locked is False
    assert res.isolation_switches == ["S1", "S2"]
    assert res.without_pre_transfer_outage.total_affected_households == 1200
    assert res.recommended_pre_transfer is not None
    assert res.recommended_pre_transfer.tie_switch_id == "L1"
    assert res.with_pre_transfer_outage is not None
    assert res.with_pre_transfer_outage.total_affected_households == 500
    assert res.reduced_outage_households == 700
    assert len(res.with_pre_transfer_outage.critical_alerts) == 1
    assert res.post_transfer_feeders["Feeder_Y"].derived_load_kw == 2700.0
    # 校验严禁向正在检修隔离的 Line_X2 反送电
    l2_cand = next(c for c in res.pre_transfer_candidates if c.tie_switch_id == "L2")
    assert l2_cand.feasible is False
    assert any("严禁向故障/检修隔离区段" in r for r in l2_cand.rejection_reasons)


def test_q5_reverse_fault_localization_and_reversed_supply_what_if(reasoner: GridOntologyReasoner) -> None:
    """验证题 5：B/C 失电 A 正常反推 [S1, Line_X2]；断 S1 合 L1 后全复电且供电方向反转。"""
    loc = reasoner.locate_fault_upstream(["Trans_B", "Trans_C"], ["Trans_A"])
    assert loc.suspect_equipment == ["S1", "Line_X2"]

    loc_prot = reasoner.locate_fault_upstream(["Trans_B", "Trans_C"], ["Trans_A"], ["Prot_S1"])
    assert loc_prot.refined_root_cause == ["S1"]

    sim = reasoner.simulate_what_if(switch_overrides={"S1": False, "L1": True})
    assert sim.outage.total_affected_households == 0
    assert sim.currently_supplied_by["Trans_A"] == "Feeder_X"
    assert sim.currently_supplied_by["Trans_B"] == "Feeder_Y"
    assert sim.currently_supplied_by["Trans_C"] == "Feeder_Y"
    assert reasoner.is_downstream_of(sim, "Line_X2", "Line_X3")
    assert reasoner.is_downstream_of(sim, "Line_X2", "L1")
    assert not reasoner.is_downstream_of(sim, "Line_X3", "Line_X2")
    assert sim.feeders["Feeder_X"].derived_load_kw == 1000.0
    assert sim.feeders["Feeder_Y"].derived_load_kw == 4100.0
    assert sim.feeders["Feeder_Y"].load_status == "HeavyLoad"
