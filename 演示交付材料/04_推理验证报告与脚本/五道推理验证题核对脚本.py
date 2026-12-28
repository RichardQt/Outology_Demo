"""第一阶段 5 道推理验证题自动执行与规则链核对脚本。"""

from __future__ import annotations

import io
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.reasoner import GridOntologyReasoner  # noqa: E402


def run_verification(
    tbox_path: Path | None = None,
    abox_path: Path | None = None,
    quiet: bool = False,
) -> int:
    """运行 5 道验证题（无可行方案时安全报告 FAIL，不抛出空值异常）。"""

    def log(msg: str) -> None:
        if not quiet:
            print(msg)

    def print_header(title: str) -> None:
        log("\n" + "=" * 88)
        log(title)
        log("=" * 88)

    def print_proof_trace(steps) -> None:
        log("  [命中规则链 / Proof Trace]:")
        for idx, step in enumerate(steps, start=1):
            log(f"    {idx}. {step.format_line()}")

    tbox = tbox_path or (ROOT / "ontology" / "tbox.ttl")
    abox = abox_path or (ROOT / "ontology" / "abox_sandbox.ttl")
    reasoner = GridOntologyReasoner(tbox, abox)

    baseline = reasoner.run_state()
    print_header("本体基线与 OWL-RL 语义闭包自检")
    log(f"  TBox 核心类数量: {len(reasoner.get_tbox_classes())} 个")
    log(
        f"  基础三元组数量: {baseline.base_triple_count} -> 推理物化后: {baseline.inferred_triple_count} "
        f"(OWL-RL 新增 {baseline.owlrl_triples_added} 条)"
    )
    log(f"  当前 Active 检修闭锁设备: {baseline.maintenance_locked_equipment}")
    log(f"  当前 Planned 计划工单(未闭锁): {baseline.planned_maintenance_orders}")
    for fid, f in sorted(baseline.feeders.items()):
        log(
            f"  动态聚合馈线负荷 {fid}: {f.derived_load_kw:.0f}/{f.rated_capacity_kw:.0f} kW "
            f"({f.load_rate*100:.1f}%, {f.load_status}), 聚合自带电配变 {f.supplied_transformers}"
        )

    all_passed = True

    # ------------------------------------------------------------------
    # 验证题 1：开关 S1 断开 -> 失电传播 + 重要用户保电告警 + 恢复转供建议
    # ------------------------------------------------------------------
    print_header("验证题 1：馈线 X 分段开关 S1 断开后的失电范围、保电告警与转供建议")
    q1_state = reasoner.run_state(switch_overrides={"S1": False})
    q1_cands, q1_transfer_steps = reasoner.discover_outage_transfers(q1_state)
    q1_trace = q1_state.proof_trace + q1_transfer_steps

    q1_best = next((c for c in q1_cands if c.feasible), None)
    q1_l2 = next((c for c in q1_cands if c.tie_switch_id == "L2"), None)

    q1_ok = (
        q1_state.outage.de_energized_segments == ["Line_X2", "Line_X3"]
        and q1_state.outage.de_energized_transformers == ["Trans_B", "Trans_C"]
        and q1_state.outage.total_affected_households == 1200
        and len(q1_state.outage.critical_alerts) == 1
        and "城东人民医院" in q1_state.outage.critical_alerts[0]
        and q1_state.feeders["Feeder_X"].derived_load_kw == 1000.0
        and q1_best is not None
        and q1_best.tie_switch_id == "L1"
        and q1_best.backup_feeder_id == "Feeder_Y"
        and q1_best.backup_projected_load_kw == 4100.0
        and abs(q1_best.backup_projected_load_rate - 0.82) < 1e-4
        and q1_l2 is not None
        and not q1_l2.feasible
    )
    all_passed = all_passed and q1_ok

    q1_alert_str = q1_state.outage.critical_alerts[0] if q1_state.outage.critical_alerts else "无"
    q1_best_str = (
        f"{q1_best.tie_switch_id}->{q1_best.backup_feeder_id} ({q1_best.backup_projected_load_kw:.0f}kW="
        f"{q1_best.backup_projected_load_rate*100:.1f}%, feasible={q1_best.feasible})"
        if q1_best is not None
        else "无可行转供方案"
    )
    q1_l2_str = f"feasible={q1_l2.feasible}" if q1_l2 is not None else "无候选"

    log("  预期: Line_X2/Line_X3 与 Trans_B/Trans_C 失电，共 1200 户，触发城东人民医院一级保电告警；推荐 L1->Feeder_Y (4100/5000kW=82.0%, 可行+重载预警)，拒绝 L2->Feeder_Z")
    log(
        f"  实测: 失电线路段={q1_state.outage.de_energized_segments}, 失电配变={q1_state.outage.de_energized_transformers}, "
        f"停电户数={q1_state.outage.total_affected_households}, 保电告警={len(q1_state.outage.critical_alerts)}条({q1_alert_str}); "
        f"最优转供={q1_best_str}; 备选 L2 {q1_l2_str}"
    )
    log(f"  校验结论: {'PASS (与预期完全一致)' if q1_ok else 'FAIL'}")
    print_proof_trace(q1_trace)

    # ------------------------------------------------------------------
    # 验证题 2：过载识别（区分馈线过载 vs 单台配变本体过载）+ 10kV 转供择优 + What-if 校核
    # ------------------------------------------------------------------
    print_header("验证题 2：过载/重载设备识别与 10kV 馈线减载转供方案择优")
    q2_state = reasoner.run_state()
    overloaded_feeders = [fid for fid, f in q2_state.feeders.items() if f.load_status == "Overloaded"]
    heavyload_feeders = [fid for fid, f in q2_state.feeders.items() if f.load_status == "HeavyLoad"]
    overloaded_trs = [tid for tid, t in q2_state.transformers.items() if t.load_status == "Overloaded"]

    q2_cands, q2_transfer_steps = reasoner.discover_overload_relief_transfers(q2_state, "Feeder_X")
    q2_best = next((c for c in q2_cands if c.feasible), None)
    q2_post = None
    if q2_best is not None:
        q2_post = reasoner.simulate_what_if(
            switch_overrides={
                **{sw: False for sw in q2_best.required_open_switches},
                q2_best.tie_switch_id: True,
            }
        )
    q2_trace = q2_state.proof_trace + q2_transfer_steps + ([q2_post.proof_trace[-1]] if q2_post is not None else [])

    q2_ok = (
        overloaded_feeders == ["Feeder_X"]
        and heavyload_feeders == ["Feeder_Z"]
        and overloaded_trs == ["Trans_B"]
        and q2_state.transformers["Trans_B"].relief_note is not None
        and "无法降低该配变自身负荷" in q2_state.transformers["Trans_B"].relief_note
        and q2_best is not None
        and q2_best.tie_switch_id == "L1"
        and q2_best.required_open_switches == ["S2"]
        and q2_best.transfer_segments == ["Line_X3"]
        and q2_post is not None
        and q2_post.feeders["Feeder_X"].derived_load_kw == 2400.0
        and q2_post.feeders["Feeder_X"].load_status == "Normal"
        and q2_post.feeders["Feeder_Y"].derived_load_kw == 2700.0
        and abs(q2_post.feeders["Feeder_Y"].load_rate - 0.54) < 1e-4
        and q2_post.outage.total_affected_households == 0
        and len(q2_post.loop_warnings) == 0
    )
    all_passed = all_passed and q2_ok

    q2_best_str = (
        f"先断{q2_best.required_open_switches}+合{q2_best.tie_switch_id}, "
        f"转供后 Feeder_X={q2_post.feeders['Feeder_X'].derived_load_kw:.0f}kW({q2_post.feeders['Feeder_X'].load_rate*100:.1f}%), "
        f"Feeder_Y={q2_post.feeders['Feeder_Y'].derived_load_kw:.0f}kW({q2_post.feeders['Feeder_Y'].load_rate*100:.1f}%)"
        if q2_best is not None and q2_post is not None
        else "无可行减载转供方案"
    )

    log(
        "  预期: 过载=[Feeder_X(102.9%), Trans_B(112.0%, 明确标注10kV转供无法缓解单台配变低压侧过载)], 重载=[Feeder_Z(82.9%)]; "
        "馈线 X 推荐先断 S2、再合 L1 转出 Line_X3(1200kW) -> Feeder_X 降至 2400kW(68.6% Normal), Feeder_Y 升至 2700kW(54.0% Normal)"
    )
    log(
        f"  实测: 过载馈线={overloaded_feeders}({q2_state.feeders['Feeder_X'].derived_load_kw:.0f}/{q2_state.feeders['Feeder_X'].rated_capacity_kw:.0f}kW={q2_state.feeders['Feeder_X'].load_rate*100:.1f}%), "
        f"过载配变={overloaded_trs}({q2_state.transformers['Trans_B'].load_rate*100:.1f}%, 说明='{q2_state.transformers['Trans_B'].relief_note}'), "
        f"重载馈线={heavyload_feeders}; 推荐操作={q2_best_str}"
    )
    log(f"  校验结论: {'PASS (与预期完全一致)' if q2_ok else 'FAIL'}")
    print_proof_trace(q2_trace)

    # ------------------------------------------------------------------
    # 验证题 3：不可行转供反例（L2 -> Feeder_Z：Active 检修闭锁 + 容量越限 + 直接合环风险）
    # ------------------------------------------------------------------
    print_header("验证题 3：约束拒否反例——试图经 L2 直接向馈线 Z 转供的可行性判定")
    q3_state = reasoner.run_state()
    q3_cand, q3_steps = reasoner.evaluate_tie_switch_transfer(
        q3_state,
        tie_switch_id="L2",
        target_segments=["Line_X2"],
        pre_open_switches=[],
        check_direct_close_loop=True,
    )
    q3_trace = [s for s in q3_state.proof_trace if s.rule_id in {"R1", "R7"}] + q3_steps

    reasons_joined = " | ".join(q3_cand.rejection_reasons)
    q3_ok = (
        not q3_cand.feasible
        and len(q3_cand.rejection_reasons) == 3
        and "WO-2026-02" in reasons_joined
        and "4300kW" in reasons_joined
        and "合环" in reasons_joined
    )
    all_passed = all_passed and q3_ok

    log("  预期: 不可行 (Infeasible)，精准命中 3 项拒因：(1) L2 被 Active 工单 WO-2026-02 闭锁；(2) Feeder_Z 转供后达 4300kW(122.9%) 超 90% 安全假设线与 100% 额定上限；(3) 两侧均带电直接合闸存在双电源合环风险")
    log(f"  实测: feasible={q3_cand.feasible}, 拒因数={len(q3_cand.rejection_reasons)}")
    for idx, r in enumerate(q3_cand.rejection_reasons, start=1):
        log(f"    拒因 {idx}: {r}")
    log(f"  校验结论: {'PASS (与预期完全一致)' if q3_ok else 'FAIL'}")
    print_proof_trace(q3_trace)

    # ------------------------------------------------------------------
    # 验证题 4：计划检修工单 WO-2026-01 预评估（Planned 当前不闭锁 + 预转供缩小停电范围）
    # ------------------------------------------------------------------
    print_header("验证题 4：计划检修工单 WO-2026-01 (Line_X2) 影响预评估与预转供优化")
    q4 = reasoner.assess_maintenance_order("WO-2026-01")

    q4_ok = (
        q4.order_status == "Planned"
        and q4.is_currently_locked is False
        and q4.isolation_switches == ["S1", "S2"]
        and q4.without_pre_transfer_outage.total_affected_households == 1200
        and q4.recommended_pre_transfer is not None
        and q4.recommended_pre_transfer.tie_switch_id == "L1"
        and q4.with_pre_transfer_outage is not None
        and q4.with_pre_transfer_outage.total_affected_households == 500
        and q4.reduced_outage_households == 700
        and len(q4.with_pre_transfer_outage.critical_alerts) == 1
        and "城东人民医院" in q4.with_pre_transfer_outage.critical_alerts[0]
        and "Feeder_Y" in q4.post_transfer_feeders
        and q4.post_transfer_feeders["Feeder_Y"].derived_load_kw == 2700.0
    )
    all_passed = all_passed and q4_ok

    if q4.recommended_pre_transfer is not None and q4.with_pre_transfer_outage is not None:
        fy = q4.post_transfer_feeders["Feeder_Y"]
        q4_pre_str = (
            f"经 {q4.recommended_pre_transfer.tie_switch_id} 预转供后停电="
            f"{q4.with_pre_transfer_outage.total_affected_households}户 (减少 {q4.reduced_outage_households} 户), "
            f"Feeder_Y={fy.derived_load_kw:.0f}kW({fy.load_rate*100:.1f}%), "
            f"保电告警={q4.with_pre_transfer_outage.critical_alerts}"
        )
    else:
        q4_pre_str = "无可行预转供方案"

    log(
        "  预期: WO-2026-01 状态 Planned -> 当前态未闭锁(False)；检修窗口需拉开 [S1, S2] 隔离 Line_X2；"
        "无预转供停电 1200 户 -> 经 L1 预转 Line_X3(700 户) 至 Feeder_Y(2700kW=54.0%) 后缩减至 500 户，仍保留城东人民医院保电告警"
    )
    log(
        f"  实测: status={q4.order_status}, 当前态闭锁={q4.is_currently_locked}, 隔离边界开关={q4.isolation_switches}, "
        f"无预转供停电={q4.without_pre_transfer_outage.total_affected_households}户, {q4_pre_str}"
    )
    log(f"  校验结论: {'PASS (与预期完全一致)' if q4_ok else 'FAIL'}")
    print_proof_trace(q4.proof_trace)

    # ------------------------------------------------------------------
    # 验证题 5：多点失电反向故障溯源 + What-if (断 S1 + 合 L1) 潮流反转与全网校核
    # ------------------------------------------------------------------
    print_header("验证题 5：配变 B/C 同时失电反向溯源 + 断 S1 合 L1 后全网运行态与反转路径校核")
    q5_loc = reasoner.locate_fault_upstream(
        outage_transformers=["Trans_B", "Trans_C"],
        healthy_transformers=["Trans_A"],
    )
    q5_loc_prot = reasoner.locate_fault_upstream(
        outage_transformers=["Trans_B", "Trans_C"],
        healthy_transformers=["Trans_A"],
        tripped_protections=["Prot_S1"],
    )
    q5_sim = reasoner.simulate_what_if(switch_overrides={"S1": False, "L1": True})

    base_dir_ok = reasoner.is_downstream_of(baseline, "Line_X3", "Line_X2") and not reasoner.is_downstream_of(
        baseline, "Line_X2", "Line_X3"
    )
    reversed_dir_ok = (
        reasoner.is_downstream_of(q5_sim, "Line_X2", "Line_X3")
        and reasoner.is_downstream_of(q5_sim, "Line_X2", "L1")
        and reasoner.is_downstream_of(q5_sim, "Line_X2", "Line_Y2")
        and not reasoner.is_downstream_of(q5_sim, "Line_X3", "Line_X2")
    )

    q5_trace = q5_loc.proof_trace + q5_sim.proof_trace
    q5_ok = (
        q5_loc.suspect_equipment == ["S1", "Line_X2"]
        and q5_loc_prot.refined_root_cause == ["S1"]
        and base_dir_ok
        and reversed_dir_ok
        and q5_sim.outage.total_affected_households == 0
        and q5_sim.currently_supplied_by["Trans_A"] == "Feeder_X"
        and q5_sim.currently_supplied_by["Trans_B"] == "Feeder_Y"
        and q5_sim.currently_supplied_by["Trans_C"] == "Feeder_Y"
        and q5_sim.feeders["Feeder_X"].derived_load_kw == 1000.0
        and q5_sim.feeders["Feeder_X"].load_status == "Normal"
        and q5_sim.feeders["Feeder_Y"].derived_load_kw == 4100.0
        and abs(q5_sim.feeders["Feeder_Y"].load_rate - 0.82) < 1e-4
        and q5_sim.feeders["Feeder_Y"].load_status == "HeavyLoad"
        and len(q5_sim.loop_warnings) == 0
        and len(q5_sim.lock_violations) == 0
    )
    all_passed = all_passed and q5_ok

    log(
        "  预期: 无保护遥信时最小嫌疑集=[S1, Line_X2]（有 Prot_S1 动作时收敛至 [S1]）；"
        "执行断 S1+合 L1 后 1200 户全部复电(0户停电)，OWL-RL 证明 Line_X2 反转至 Line_X3/L1/Line_Y2 下游，"
        "Feeder_X=1000kW(28.6% Normal), Feeder_Y=4100kW(82.0% HeavyLoad 预警但<=90%安全上限)"
    )
    log(
        f"  实测: 无遥信嫌疑集={q5_loc.suspect_equipment}, 含Prot_S1收敛={q5_loc_prot.refined_root_cause}; "
        f"供电方向反转OWL-RL校验={base_dir_ok and reversed_dir_ok}; "
        f"停电户数={q5_sim.outage.total_affected_households}, "
        f"Feeder_X={q5_sim.feeders['Feeder_X'].derived_load_kw:.0f}kW({q5_sim.feeders['Feeder_X'].load_rate*100:.1f}%, {q5_sim.feeders['Feeder_X'].load_status}), "
        f"Feeder_Y={q5_sim.feeders['Feeder_Y'].derived_load_kw:.0f}kW({q5_sim.feeders['Feeder_Y'].load_rate*100:.1f}%, {q5_sim.feeders['Feeder_Y'].load_status})"
    )
    log(f"  校验结论: {'PASS (与预期完全一致)' if q5_ok else 'FAIL'}")
    print_proof_trace(q5_trace)

    print_header(f"汇总结果: {'全部 5 道验证题 PASS' if all_passed else '存在未通过项，请检查！'}")
    return 0 if all_passed else 1


def main() -> int:
    if hasattr(sys.stdout, "buffer"):
        sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
    return run_verification()


if __name__ == "__main__":
    raise SystemExit(main())
