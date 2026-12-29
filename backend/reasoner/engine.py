"""配电网 OWL 2 + 确定性规则混合推理引擎。

架构说明：
  - 进程内加载 OWL 2 Turtle (tbox.ttl + abox_sandbox.ttl)，零外部数据库/独立服务依赖。
  - 使用 rdflib 管理 RDF 图，使用 owlrl 执行 OWL 2 RL 语义闭包（对称属性、逆属性、
    传递属性 downstreamOf/upstreamOf、类层次与定义域/值域物化）。
  - 在克隆的内存图上执行确定性业务规则 R1-R9（通电传导、失电传播、动态负荷聚合与过载、
    备用路径发现、转供可行性硬约束校核、重要用户保电告警、检修态区分与预评估、
    反向故障溯源、What-if 变位校核），所有结论附带可解释 Proof Trace。

已知范围边界 (Known Limitations)：
  - 整条馈线出线失电（如 CB_X 断开）且备用馈线容量不足以全额转供时，当前引擎不自动
    搜索“切分段开关部分转供”的组合优化方案，聚焦单联络通道直转与单段减载场景。
"""

from __future__ import annotations

from collections import deque
from decimal import Decimal
from pathlib import Path

import owlrl
from rdflib import Graph, Literal, Namespace, RDF, RDFS, OWL, URIRef, XSD

from .models import (
    CustomerImpact,
    FaultLocalizationResult,
    FeederLoadInfo,
    MaintenanceAssessment,
    OutageReport,
    ProofStep,
    ReasoningPolicy,
    ReasoningState,
    TransferCandidate,
    TransformerLoadInfo,
)

PD = Namespace("http://example.org/power-distribution#")

DYNAMIC_PREDICATES: set[URIRef] = {
    PD.directDownstreamOf,
    PD.downstreamOf,
    PD.upstreamOf,
    PD.energizes,
    PD.energizedBy,
    PD.currentlySuppliedBy,
    PD.isEnergized,
    PD.derivedLoadKW,
    PD.derivedLoadRate,
    PD.loadStatus,
    PD.isMaintenanceLocked,
    PD.isAffectedByOutage,
    PD.criticalAlertLevel,
    PD.planFeasible,
}


class GridOntologyReasoner:
    """配电网混合本体推理引擎。"""

    def __init__(
        self,
        tbox_path: str | Path,
        abox_path: str | Path,
        policy: ReasoningPolicy | None = None,
    ) -> None:
        self.tbox_path = Path(tbox_path)
        self.abox_path = Path(abox_path)
        self.policy = policy or ReasoningPolicy()

        self.tbox_graph = Graph()
        self.tbox_graph.parse(self.tbox_path, format="turtle")

        self.abox_graph = Graph()
        self.abox_graph.parse(self.abox_path, format="turtle")

        self.base_graph = Graph()
        for prefix, ns in self.tbox_graph.namespaces():
            self.base_graph.bind(prefix, ns)
        for triple in self.tbox_graph:
            self.base_graph.add(triple)
        for triple in self.abox_graph:
            self.base_graph.add(triple)

        # 先扩展静态 OWL-RL 闭包（对称属性/静态类属/逆属性），同时保持 self.base_graph 原始不可变
        self._static_expanded_graph = self._clone_graph(self.base_graph)
        self._static_owlrl_added = self._run_owlrl(self._static_expanded_graph)

        self._validate_ontology_invariants()

    # ------------------------------------------------------------------
    # 本体完整性与单一事实源校验
    # ------------------------------------------------------------------
    def _validate_ontology_invariants(self) -> None:
        """启动时校验 TBox/ABox 建模不变式。"""
        # 1. 校验核心类数量 >= 15（允许向后扩展新增类）
        named_classes = self.get_tbox_classes()
        if len(named_classes) < 15:
            raise ValueError(f"TBox 至少需要定义 15 个核心类，实际仅 {len(named_classes)}: {sorted(named_classes)}")

        # 2. 校验单一事实源：Feeder 上绝不静态存储 currentLoadKW
        for feeder in self.abox_graph.subjects(RDF.type, PD.Feeder):
            if (feeder, PD.currentLoadKW, None) in self.abox_graph:
                raise ValueError(f"违反单一事实源约束：Feeder {feeder} 不得在 ABox 中静态存储 pd:currentLoadKW")

        # 3. 校验 ABox 中不得预填动态推演属性
        for pred in DYNAMIC_PREDICATES:
            if (None, pred, None) in self.abox_graph:
                raise ValueError(f"ABox 中不得硬编码动态推演属性 {pred}")

        # 4. 校验联络开关 pd:connectsFeeder 与相邻物理线路段的 belongsToFeeder 一致
        g = self._static_expanded_graph
        for tie_uri in g.subjects(RDF.type, PD.TieSwitch):
            if not isinstance(tie_uri, URIRef):
                continue
            declared = {u for u in g.objects(tie_uri, PD.connectsFeeder) if isinstance(u, URIRef)}
            if not declared:
                continue
            adj_segs = [
                n
                for n in g.objects(tie_uri, PD.physicallyConnectedTo)
                if isinstance(n, URIRef) and (n, RDF.type, PD.LineSegment) in g
            ]
            actual = {
                f
                for s in adj_segs
                for f in g.objects(s, PD.belongsToFeeder)
                if isinstance(f, URIRef)
            }
            if declared != actual:
                raise ValueError(
                    f"联络开关 {self._id_of(g, tie_uri)} 的 pd:connectsFeeder 声明 "
                    f"{sorted(self._id_of(g, u) for u in declared)} 与相邻线路段实际归属馈线 "
                    f"{sorted(self._id_of(g, u) for u in actual)} 不一致"
                )

    def get_tbox_classes(self) -> list[str]:
        """返回 TBox 中定义的全部 pd:* 核心类本地名。"""
        classes = []
        for cls in self.tbox_graph.subjects(RDF.type, OWL.Class):
            if isinstance(cls, URIRef) and str(cls).startswith(str(PD)):
                classes.append(self._local_name(cls))
        return sorted(set(classes))

    @staticmethod
    def _local_name(uri: URIRef) -> str:
        s = str(uri)
        if "#" in s:
            return s.split("#", 1)[1]
        return s.rsplit("/", 1)[-1]

    def _uri(self, entity_id: str) -> URIRef:
        direct = PD[entity_id]
        if (direct, None, None) in self.base_graph or (None, None, direct) in self.base_graph:
            return direct
        for subj in self.base_graph.subjects(PD.equipmentId, Literal(entity_id)):
            if isinstance(subj, URIRef):
                return subj
        raise KeyError(f"本体中未找到实体: {entity_id}")

    def _id_of(self, g: Graph, uri: URIRef) -> str:
        val = g.value(uri, PD.equipmentId)
        return str(val) if val is not None else self._local_name(uri)

    def _label_of(self, g: Graph, uri: URIRef) -> str:
        for lbl in g.objects(uri, RDFS.label):
            if getattr(lbl, "language", None) == "zh":
                return str(lbl)
        lbl = g.value(uri, RDFS.label)
        return str(lbl) if lbl is not None else self._id_of(g, uri)

    @staticmethod
    def _clone_graph(src: Graph) -> Graph:
        g = Graph()
        for prefix, ns in src.namespaces():
            g.bind(prefix, ns)
        for triple in src:
            g.add(triple)
        return g

    def _clone_base_graph(self) -> Graph:
        return self._clone_graph(self.base_graph)

    def _run_owlrl(self, g: Graph) -> int:
        before = len(g)
        owlrl.DeductiveClosure(
            owlrl.OWLRL_Semantics,
            axiomatic_triples=False,
            datatype_axioms=False,
        ).expand(g)
        inconsistent = list(g.subjects(RDF.type, OWL.Nothing))
        if inconsistent:
            raise RuntimeError(f"OWL-RL 推理检测到本体逻辑不一致 (owl:Nothing): {inconsistent}")
        return len(g) - before

    # ------------------------------------------------------------------
    # 核心状态推演：R7(闭锁/违规) + R1 + OWL-RL + R2(OutageEvent) + R6 + R3
    # ------------------------------------------------------------------
    def run_state(
        self,
        switch_overrides: dict[str, bool] | None = None,
        faulted_equipment: set[str] | None = None,
        isolated_equipment: set[str] | None = None,
        extra_locked_equipment: dict[str, str] | None = None,
    ) -> ReasoningState:
        """在 Base Graph 克隆副本上运行完整混合推理（不污染原图）。"""
        switch_overrides = dict(switch_overrides or {})
        faulted_ids = set(faulted_equipment or set())
        isolated_ids = set(isolated_equipment or set())
        extra_locked = dict(extra_locked_equipment or {})

        g = self._clone_graph(self._static_expanded_graph)
        base_triple_count = len(self.base_graph)
        proof_trace: list[ProofStep] = []

        # 记录原始开关状态（用于识别 What-if 是否试图操作 Active 闭锁开关）
        orig_switch_states: dict[str, bool] = {}
        for sw_uri in g.subjects(RDF.type, PD.Switch):
            if isinstance(sw_uri, URIRef):
                val = g.value(sw_uri, PD.isClosed)
                orig_switch_states[self._id_of(g, sw_uri)] = bool(val.toPython()) if val is not None else False

        # 施加 What-if 开关变位覆盖
        for sw_id, closed in switch_overrides.items():
            sw_uri = self._uri(sw_id)
            if (sw_uri, RDF.type, PD.Switch) not in g:
                raise ValueError(f"实体 {sw_id} 不是开关 (pd:Switch)，无法施加开关变位")
            g.remove((sw_uri, PD.isClosed, None))
            g.add((sw_uri, PD.isClosed, Literal(bool(closed), datatype=XSD.boolean)))

        # 施加模拟故障实例（校验目标必须为一次导电设备 pd:ConductingEquipment）
        for idx, eq_id in enumerate(sorted(faulted_ids), start=1):
            eq_uri = self._uri(eq_id)
            if (eq_uri, RDF.type, PD.ConductingEquipment) not in g:
                raise ValueError(f"实体 {eq_id} 不是一次导电设备 (pd:ConductingEquipment)，无法注入故障")
            fault_uri = PD[f"SimFault_{idx}_{eq_id}"]
            g.add((fault_uri, RDF.type, PD.Fault))
            g.add((fault_uri, PD.affectsEquipment, eq_uri))
            g.add((fault_uri, PD.faultType, Literal("模拟短路/故障", lang="zh")))

        # 校验模拟隔离设备必须为一次导电设备
        for eq_id in sorted(isolated_ids):
            eq_uri = self._uri(eq_id)
            if (eq_uri, RDF.type, PD.ConductingEquipment) not in g:
                raise ValueError(f"实体 {eq_id} 不是一次导电设备 (pd:ConductingEquipment)，无法设置隔离")

        owlrl_added = self._static_owlrl_added

        # --------------------------------------------------------------
        # R7 (当前态检修闭锁判定 + What-if 闭锁违规检查)
        # --------------------------------------------------------------
        maintenance_locked: dict[str, str] = dict(extra_locked)
        planned_orders: dict[str, str] = {}
        lock_violations: list[str] = []

        for order_uri in sorted(g.subjects(RDF.type, PD.MaintenanceOrder), key=str):
            order_id = self._id_of(g, order_uri)
            status = str(g.value(order_uri, PD.orderStatus) or "")
            for target_uri in g.objects(order_uri, PD.affectsEquipment):
                if not isinstance(target_uri, URIRef):
                    continue
                target_id = self._id_of(g, target_uri)
                if status == "Active":
                    maintenance_locked[target_id] = order_id
                    g.add((target_uri, PD.isMaintenanceLocked, Literal(True, datatype=XSD.boolean)))
                    proof_trace.append(
                        ProofStep(
                            rule_id="R7",
                            rule_name="检修工单态区分与闭锁",
                            premises=[f"工单 {order_id} 状态为 Active", f"作用设备为 {target_id}"],
                            conclusion=f"{target_id} 当前处于检修闭锁态 (isMaintenanceLocked=true)，禁止倒闸操作",
                            affected_entities=[target_id, order_id],
                        )
                    )
                elif status == "Planned":
                    planned_orders[target_id] = order_id
                    g.add((target_uri, PD.isMaintenanceLocked, Literal(False, datatype=XSD.boolean)))
                    proof_trace.append(
                        ProofStep(
                            rule_id="R7",
                            rule_name="检修工单态区分与闭锁",
                            premises=[f"工单 {order_id} 状态为 Planned（计划检修）", f"作用设备为 {target_id}"],
                            conclusion=f"{target_id} 当前态未闭锁 (isMaintenanceLocked=false)，仅在预评估推演时隔离",
                            affected_entities=[target_id, order_id],
                        )
                    )

        # 检查 switch_overrides 是否试图变位处于 Active 检修闭锁的开关
        for sw_id, desired_closed in sorted(switch_overrides.items()):
            if sw_id in maintenance_locked and desired_closed != orig_switch_states.get(sw_id):
                lock_order = maintenance_locked[sw_id]
                action_str = "合闸" if desired_closed else "分闸"
                msg = f"检修闭锁违规：开关 {sw_id} 被执行中工单 {lock_order} (Active) 闭锁，禁止执行{action_str}操作"
                lock_violations.append(msg)
                proof_trace.append(
                    ProofStep(
                        rule_id="R7",
                        rule_name="检修闭锁操作校验",
                        premises=[
                            f"What-if 尝试对 {sw_id} 执行{action_str}操作",
                            f"{sw_id} 被 Active 检修工单 {lock_order} 闭锁",
                        ],
                        conclusion=msg,
                        affected_entities=[sw_id, lock_order],
                    )
                )

        # 收集所有活跃故障与隔离设备
        active_fault_uris: set[URIRef] = set()
        for fault_uri in g.subjects(RDF.type, PD.Fault):
            for eq_uri in g.objects(fault_uri, PD.affectsEquipment):
                if isinstance(eq_uri, URIRef):
                    active_fault_uris.add(eq_uri)

        isolated_uris = {self._uri(eid) for eid in isolated_ids}
        blocked_uris = active_fault_uris | isolated_uris
        faulted_eq_ids = {self._id_of(g, u) for u in active_fault_uris}
        isolated_eq_ids = {self._id_of(g, u) for u in isolated_uris}

        # 收集开关当前闭合态
        switch_uris = set(g.subjects(RDF.type, PD.Switch))
        switch_states: dict[str, bool] = {}
        for sw_uri in sorted(switch_uris, key=str):
            sw_id = self._id_of(g, sw_uri)
            val = g.value(sw_uri, PD.isClosed)
            switch_states[sw_id] = bool(val.toPython()) if val is not None else False

        transformer_uris = set(g.subjects(RDF.type, PD.DistributionTransformer))
        conducting_uris = set(g.subjects(RDF.type, PD.ConductingEquipment))

        # --------------------------------------------------------------
        # R1 (通电传导与动态供电树)：从正常电源母线 BFS 扩散
        # --------------------------------------------------------------
        energized_uris: set[URIRef] = set()
        supplied_by_uri: dict[URIRef, URIRef] = {}
        direct_parent_uri: dict[URIRef, URIRef] = {}
        loop_warnings: list[str] = []
        active_power_busbars: list[str] = []

        queue: deque[tuple[URIRef, URIRef | None]] = deque()
        for bus_uri in sorted(g.subjects(RDF.type, PD.Busbar), key=str):
            is_src = g.value(bus_uri, PD.isPowerSource)
            if is_src is not None and bool(is_src.toPython()) and bus_uri not in blocked_uris:
                energized_uris.add(bus_uri)
                active_power_busbars.append(self._id_of(g, bus_uri))
                queue.append((bus_uri, None))

        while queue:
            curr, curr_feeder = queue.popleft()
            if curr in transformer_uris:
                continue

            neighbors = sorted(
                (n for n in g.objects(curr, PD.physicallyConnectedTo) if isinstance(n, URIRef)),
                key=str,
            )
            for nxt in neighbors:
                if nxt in blocked_uris:
                    continue
                if nxt in switch_uris and not switch_states.get(self._id_of(g, nxt), False):
                    continue

                nxt_feeder = curr_feeder
                if nxt_feeder is None:
                    static_f = g.value(nxt, PD.belongsToFeeder)
                    if isinstance(static_f, URIRef):
                        nxt_feeder = static_f

                if nxt in energized_uris:
                    prev_feeder = supplied_by_uri.get(nxt)
                    if prev_feeder is not None and nxt_feeder is not None and prev_feeder != nxt_feeder:
                        warn = (
                            f"检测到合环运行风险：{self._id_of(g, nxt)} 同时受 "
                            f"{self._id_of(g, prev_feeder)} 与 {self._id_of(g, nxt_feeder)} 双电源供电"
                        )
                        if warn not in loop_warnings:
                            loop_warnings.append(warn)
                    continue

                energized_uris.add(nxt)
                direct_parent_uri[nxt] = curr
                if nxt_feeder is not None:
                    supplied_by_uri[nxt] = nxt_feeder

                g.add((nxt, PD.directDownstreamOf, curr))
                g.add((curr, PD.energizes, nxt))
                if nxt_feeder is not None:
                    g.add((nxt, PD.currentlySuppliedBy, nxt_feeder))

                queue.append((nxt, nxt_feeder))

        for eq_uri in conducting_uris:
            g.add((eq_uri, PD.isEnergized, Literal(eq_uri in energized_uris, datatype=XSD.boolean)))

        open_switches = sorted(sw_id for sw_id, closed in switch_states.items() if not closed)
        proof_trace.append(
            ProofStep(
                rule_id="R1",
                rule_name="通电传导与动态供电树",
                premises=[
                    f"正常带电电源母线: {active_power_busbars or ['无']} (isPowerSource=true)",
                    f"当前断开开关: {open_switches or ['无']}",
                    f"故障/隔离阻断设备: {sorted(self._id_of(g, u) for u in blocked_uris) or ['无']}",
                ],
                conclusion=(
                    f"完成全网动态供电树推导：{len(energized_uris)} 个一次设备带电，"
                    f"{len(conducting_uris - energized_uris)} 个一次设备失电/断开"
                ),
                affected_entities=sorted(self._id_of(g, u) for u in energized_uris),
            )
        )

        # --------------------------------------------------------------
        # R2 (故障/分闸失电传播 + 物化 OutageEvent) + R6 (重要用户保电告警)
        # --------------------------------------------------------------
        de_energized_segments: list[str] = []
        de_energized_transformers: list[str] = []
        de_energized_uris_for_event: list[URIRef] = []
        affected_customers: list[CustomerImpact] = []
        critical_alerts: list[str] = []

        for seg_uri in sorted(g.subjects(RDF.type, PD.LineSegment), key=str):
            if seg_uri not in energized_uris:
                de_energized_segments.append(self._id_of(g, seg_uri))
                de_energized_uris_for_event.append(seg_uri)

        for tr_uri in sorted(transformer_uris, key=str):
            if tr_uri not in energized_uris:
                tr_id = self._id_of(g, tr_uri)
                de_energized_transformers.append(tr_id)
                de_energized_uris_for_event.append(tr_uri)
                g.add((tr_uri, PD.isAffectedByOutage, Literal(True, datatype=XSD.boolean)))

                for cust_uri in sorted(g.objects(tr_uri, PD.servesCustomer), key=str):
                    if not isinstance(cust_uri, URIRef):
                        continue
                    g.add((cust_uri, PD.isAffectedByOutage, Literal(True, datatype=XSD.boolean)))
                    c_id = self._id_of(g, cust_uri)
                    c_label = self._label_of(g, cust_uri)
                    hh = int(g.value(cust_uri, PD.householdCount).toPython())
                    prio = int(g.value(cust_uri, PD.priorityLevel).toPython())
                    cat = str(g.value(cust_uri, PD.customerCategory) or "")
                    is_vip = (cust_uri, RDF.type, PD.ImportantCustomer) in g or prio == 1

                    affected_customers.append(
                        CustomerImpact(
                            customer_id=c_id,
                            label=c_label,
                            transformer_id=tr_id,
                            household_count=hh,
                            priority_level=prio,
                            is_important=is_vip,
                            category=cat,
                        )
                    )
                    if is_vip:
                        g.add((cust_uri, PD.criticalAlertLevel, Literal("一级保电告警", lang="zh")))
                        alert_msg = (
                            f"一级保电告警：{c_label} ({c_id}, {cat}) 因配变 {tr_id} 失电受影响，"
                            f"需优先安排负荷转供或接入应急发电车"
                        )
                        critical_alerts.append(alert_msg)

        total_households = sum(c.household_count for c in affected_customers)
        if de_energized_segments or de_energized_transformers:
            # 在推理图中物化 pd:OutageEvent 实例（随后由 OWL-RL 补全其 OperationalEvent 父类归属）
            outage_uri = PD["InferredOutageEvent"]
            g.add((outage_uri, RDF.type, PD.OutageEvent))
            g.add((outage_uri, PD.equipmentId, Literal("InferredOutageEvent")))
            g.add(
                (
                    outage_uri,
                    RDFS.label,
                    Literal(f"推演停电事件(影响{total_households}户)", lang="zh"),
                )
            )
            for eq_u in de_energized_uris_for_event:
                g.add((outage_uri, PD.affectsEquipment, eq_u))

            proof_trace.append(
                ProofStep(
                    rule_id="R2",
                    rule_name="故障/分闸失电传播",
                    premises=[
                        f"断开开关 {open_switches} / 阻断设备 {sorted(self._id_of(g, u) for u in blocked_uris) or ['无']} 切断电源可达路径",
                        f"失电线路段: {de_energized_segments}",
                    ],
                    conclusion=(
                        f"下游配变 {de_energized_transformers} 失电，关联 {len(affected_customers)} 组用户共 {total_households} 户停电"
                    ),
                    affected_entities=de_energized_segments + de_energized_transformers,
                )
            )
        if critical_alerts:
            vip_ids = [c.customer_id for c in affected_customers if c.is_important]
            proof_trace.append(
                ProofStep(
                    rule_id="R6",
                    rule_name="重要用户保电升级告警",
                    premises=[
                        f"停电影响用户包含 ImportantCustomer / 一级负荷: {vip_ids}",
                    ],
                    conclusion="；".join(critical_alerts),
                    affected_entities=vip_ids,
                )
            )

        # OWL-RL 动态闭包：自动物化 downstreamOf/upstreamOf 传递闭包、energizedBy 与 OutageEvent 父类
        owlrl_added += self._run_owlrl(g)

        # --------------------------------------------------------------
        # R3 (动态负荷聚合与重载/过载触发)
        # --------------------------------------------------------------
        transformers_info: dict[str, TransformerLoadInfo] = {}
        feeder_tr_map: dict[str, list[TransformerLoadInfo]] = {}

        for tr_uri in sorted(transformer_uris, key=str):
            tr_id = self._id_of(g, tr_uri)
            tr_label = self._label_of(g, tr_uri)
            rated = float(g.value(tr_uri, PD.ratedCapacityKW).toPython())
            load = float(g.value(tr_uri, PD.currentLoadKW).toPython())
            is_en = tr_uri in energized_uris
            eff_load = load if is_en else 0.0
            rate = round(eff_load / rated, 4) if rated > 0 else 0.0
            status = self._classify_load_status(rate)

            curr_f_uri = supplied_by_uri.get(tr_uri)
            curr_f_id = self._id_of(g, curr_f_uri) if curr_f_uri is not None else None
            stat_f_uri = g.value(tr_uri, PD.belongsToFeeder)
            stat_f_id = self._id_of(g, stat_f_uri) if isinstance(stat_f_uri, URIRef) else None

            relief_note = None
            if status == "Overloaded":
                relief_note = (
                    "单台配变低压侧本体过载：10kV 主干联络开关倒闸无法降低该配变自身负荷，"
                    "需采取低压台区联络转供、切除部分非重要负荷或配变增容措施"
                )

            g.add((tr_uri, PD.derivedLoadRate, Literal(Decimal(f"{rate:.4f}"), datatype=XSD.decimal)))
            g.add((tr_uri, PD.loadStatus, Literal(status)))

            info = TransformerLoadInfo(
                transformer_id=tr_id,
                label=tr_label,
                rated_capacity_kw=rated,
                current_load_kw=load,
                load_rate=rate,
                load_status=status,
                is_energized=is_en,
                currently_supplied_by=curr_f_id,
                static_feeder_id=stat_f_id,
                relief_note=relief_note,
            )
            transformers_info[tr_id] = info
            if is_en and curr_f_id is not None:
                feeder_tr_map.setdefault(curr_f_id, []).append(info)

        feeders_info: dict[str, FeederLoadInfo] = {}
        overloaded_summary: list[str] = []
        heavyload_summary: list[str] = []

        for f_uri in sorted(g.subjects(RDF.type, PD.Feeder), key=str):
            f_id = self._id_of(g, f_uri)
            f_label = self._label_of(g, f_uri)
            rated = float(g.value(f_uri, PD.ratedCapacityKW).toPython())
            supplied_trs = feeder_tr_map.get(f_id, [])
            derived_load = round(sum(t.current_load_kw for t in supplied_trs), 2)
            rate = round(derived_load / rated, 4) if rated > 0 else 0.0
            status = self._classify_load_status(rate)
            safety_cap = round(rated * self.policy.transfer_safety_limit, 2)
            safety_margin = round(safety_cap - derived_load, 2)

            g.add((f_uri, PD.derivedLoadKW, Literal(Decimal(f"{derived_load:.2f}"), datatype=XSD.decimal)))
            g.add((f_uri, PD.derivedLoadRate, Literal(Decimal(f"{rate:.4f}"), datatype=XSD.decimal)))
            g.add((f_uri, PD.loadStatus, Literal(status)))

            f_info = FeederLoadInfo(
                feeder_id=f_id,
                label=f_label,
                rated_capacity_kw=rated,
                derived_load_kw=derived_load,
                load_rate=rate,
                load_status=status,
                supplied_transformers=[t.transformer_id for t in supplied_trs],
                safety_limit_kw=safety_cap,
                available_safety_margin_kw=safety_margin,
            )
            feeders_info[f_id] = f_info
            if status == "Overloaded":
                overloaded_summary.append(
                    f"{f_id}({derived_load:.0f}/{rated:.0f}kW={rate*100:.1f}%, 聚合自{f_info.supplied_transformers})"
                )
            elif status == "HeavyLoad":
                heavyload_summary.append(
                    f"{f_id}({derived_load:.0f}/{rated:.0f}kW={rate*100:.1f}%)"
                )

        for t in transformers_info.values():
            if t.load_status == "Overloaded":
                overloaded_summary.append(
                    f"{t.transformer_id}({t.current_load_kw:.0f}/{t.rated_capacity_kw:.0f}kW={t.load_rate*100:.1f}%, 单台配变本体过载)"
                )
            elif t.load_status == "HeavyLoad":
                heavyload_summary.append(
                    f"{t.transformer_id}({t.current_load_kw:.0f}/{t.rated_capacity_kw:.0f}kW={t.load_rate*100:.1f}%)"
                )

        proof_trace.append(
            ProofStep(
                rule_id="R3",
                rule_name="动态负荷聚合与重载/过载触发",
                premises=[
                    "各馈线负荷由当前带电下游配变 currentLoadKW 实时求和",
                    f"工程策略假设阈值: 重载>={self.policy.heavy_load_threshold*100:.0f}%, 过载>{self.policy.overload_threshold*100:.0f}%",
                ],
                conclusion=(
                    f"过载设备: {overloaded_summary or ['无']}；重载设备: {heavyload_summary or ['无']}"
                ),
                affected_entities=[
                    fid for fid, f in feeders_info.items() if f.load_status != "Normal"
                ] + [
                    tid for tid, t in transformers_info.items() if t.load_status != "Normal"
                ],
            )
        )

        return ReasoningState(
            inferred_graph=g,
            base_triple_count=base_triple_count,
            inferred_triple_count=len(g),
            owlrl_triples_added=owlrl_added,
            energized_equipment={self._id_of(g, u) for u in energized_uris},
            de_energized_equipment={self._id_of(g, u) for u in (conducting_uris - energized_uris)},
            currently_supplied_by={self._id_of(g, k): self._id_of(g, v) for k, v in supplied_by_uri.items()},
            direct_parent={self._id_of(g, k): self._id_of(g, v) for k, v in direct_parent_uri.items()},
            switch_states=switch_states,
            faulted_equipment=faulted_eq_ids,
            isolated_equipment=isolated_eq_ids,
            maintenance_locked_equipment=maintenance_locked,
            planned_maintenance_orders=planned_orders,
            lock_violations=lock_violations,
            feeders=feeders_info,
            transformers=transformers_info,
            outage=OutageReport(
                de_energized_segments=de_energized_segments,
                de_energized_transformers=de_energized_transformers,
                affected_customers=affected_customers,
                total_affected_households=total_households,
                critical_alerts=critical_alerts,
            ),
            loop_warnings=loop_warnings,
            proof_trace=proof_trace,
        )

    def _classify_load_status(self, rate: float) -> str:
        if rate > self.policy.overload_threshold:
            return "Overloaded"
        if rate >= self.policy.heavy_load_threshold:
            return "HeavyLoad"
        return "Normal"

    # ------------------------------------------------------------------
    # R4 + R5：备用转供路径发现与硬约束可行性判定
    # ------------------------------------------------------------------
    def _segment_transformers(self, g: Graph, seg_uri: URIRef) -> list[URIRef]:
        return sorted(
            (
                n
                for n in g.objects(seg_uri, PD.physicallyConnectedTo)
                if isinstance(n, URIRef) and (n, RDF.type, PD.DistributionTransformer) in g
            ),
            key=str,
        )

    def _segment_load_and_households(self, g: Graph, seg_uris: list[URIRef]) -> tuple[list[str], float, int]:
        tr_ids: list[str] = []
        total_kw = 0.0
        total_hh = 0
        for seg_uri in seg_uris:
            for tr_uri in self._segment_transformers(g, seg_uri):
                tr_ids.append(self._id_of(g, tr_uri))
                total_kw += float(g.value(tr_uri, PD.currentLoadKW).toPython())
                for cust_uri in g.objects(tr_uri, PD.servesCustomer):
                    if isinstance(cust_uri, URIRef):
                        total_hh += int(g.value(cust_uri, PD.householdCount).toPython())
        return tr_ids, round(total_kw, 2), total_hh

    def _collect_de_energized_island(
        self,
        state: ReasoningState,
        start_seg_uri: URIRef,
        blocked_ids: set[str] | None = None,
    ) -> tuple[list[URIRef], list[str]]:
        """从与联络开关相邻的失电线路段出发，收集经由闭合开关连通的全部非故障失电线路段。

        同时返回需要在合联络开关前先行断开、以隔离紧邻故障/检修区段的闭合开关列表。
        """
        g = state.inferred_graph
        effective_blocked = state.faulted_equipment | state.isolated_equipment | set(blocked_ids or set())
        start_id = self._id_of(g, start_seg_uri)
        if start_id in effective_blocked:
            # 起点自身即处于故障/检修隔离状态，返回自身以便 R5 显式拦截反送电
            return [start_seg_uri], []

        switch_uris = set(g.subjects(RDF.type, PD.Switch))
        seg_uris = set(g.subjects(RDF.type, PD.LineSegment))
        visited: set[URIRef] = {start_seg_uri}
        found_segments: list[URIRef] = []
        boundary_fault_switches: set[str] = set()
        q: deque[URIRef] = deque([start_seg_uri])

        while q:
            curr = q.popleft()
            if curr in seg_uris:
                found_segments.append(curr)
            for nxt in sorted(g.objects(curr, PD.physicallyConnectedTo), key=str):
                if not isinstance(nxt, URIRef) or nxt in visited:
                    continue
                nxt_id = self._id_of(g, nxt)
                if nxt_id in effective_blocked:
                    # 如果当前节点是闭合开关且另一侧紧邻故障/隔离区段，则需先断开该开关隔离故障区段
                    if curr in switch_uris and state.switch_states.get(self._id_of(g, curr), False):
                        boundary_fault_switches.add(self._id_of(g, curr))
                    continue
                if nxt_id in state.energized_equipment:
                    continue
                if nxt in switch_uris and not state.switch_states.get(nxt_id, False):
                    continue
                if (nxt, RDF.type, PD.DistributionTransformer) in g:
                    continue
                visited.add(nxt)
                q.append(nxt)
        return sorted(found_segments, key=str), sorted(boundary_fault_switches)

    def _validate_target_segments_connected(
        self,
        g: Graph,
        tie_uri: URIRef,
        source_seg: URIRef,
        backup_seg: URIRef,
        target_seg_uris: list[URIRef],
    ) -> None:
        """校验显式传入的 target_segments 全部为 LineSegment 且在转出侧与联络开关连通。"""
        for u in target_seg_uris:
            if (u, RDF.type, PD.LineSegment) not in g:
                raise ValueError(f"转供目标 {self._id_of(g, u)} 不是线路段 (pd:LineSegment)")
        target_set = set(target_seg_uris)
        if backup_seg in target_set:
            raise ValueError(
                f"target_segments 不得同时跨越联络开关 {self._id_of(g, tie_uri)} 两侧线路段"
            )
        # 在不经过联络开关的前提下，沿物理拓扑检查所有 target_seg_uris 是否在转出侧连通
        reached_targets: set[URIRef] = {source_seg}
        visited: set[URIRef] = {source_seg, tie_uri}
        q: deque[URIRef] = deque([source_seg])
        while q:
            curr = q.popleft()
            for nxt in g.objects(curr, PD.physicallyConnectedTo):
                if not isinstance(nxt, URIRef) or nxt in visited:
                    continue
                if (nxt, RDF.type, PD.DistributionTransformer) in g:
                    continue
                if (nxt, RDF.type, PD.LineSegment) in g and nxt not in target_set:
                    continue
                visited.add(nxt)
                if nxt in target_set:
                    reached_targets.add(nxt)
                q.append(nxt)

        unreached = sorted(self._id_of(g, u) for u in (target_set - reached_targets))
        if unreached:
            raise ValueError(
                f"指定的转供目标线路段 {unreached} 与联络开关 {self._id_of(g, tie_uri)} 的转出侧 "
                f"{self._id_of(g, source_seg)} 不相连或不连通"
            )

    def evaluate_tie_switch_transfer(
        self,
        state: ReasoningState,
        tie_switch_id: str,
        target_segments: list[str] | None = None,
        pre_open_switches: list[str] | None = None,
        check_direct_close_loop: bool = False,
        blocked_ids: set[str] | None = None,
    ) -> tuple[TransferCandidate, list[ProofStep]]:
        """执行 R4 + R5：针对指定联络开关评估负荷转供可行性并物化 TransferPlan 实例。"""
        g = state.inferred_graph
        tie_uri = self._uri(tie_switch_id)
        if (tie_uri, RDF.type, PD.TieSwitch) not in g:
            raise ValueError(f"实体 {tie_switch_id} 不是联络开关 (pd:TieSwitch)")

        steps: list[ProofStep] = []
        pre_open_switches = list(pre_open_switches or [])
        for sw_id in pre_open_switches:
            sw_uri = self._uri(sw_id)
            if (sw_uri, RDF.type, PD.Switch) not in g:
                raise ValueError(f"预断隔离开关 {sw_id} 不是有效开关 (pd:Switch)")

        # 自动合并 ReasoningState 中已记录的故障设备与检修隔离设备（修复 D1）
        effective_blocked = state.faulted_equipment | state.isolated_equipment | set(blocked_ids or set())

        adj_segments = sorted(
            (
                n
                for n in g.objects(tie_uri, PD.physicallyConnectedTo)
                if isinstance(n, URIRef) and (n, RDF.type, PD.LineSegment) in g
            ),
            key=str,
        )
        if len(adj_segments) != 2:
            raise ValueError(f"联络开关 {tie_switch_id} 应连接恰好 2 个线路段，实际连接 {len(adj_segments)} 个")

        seg_a, seg_b = adj_segments
        feeder_a = self._id_of(g, g.value(seg_a, PD.belongsToFeeder))
        feeder_b = self._id_of(g, g.value(seg_b, PD.belongsToFeeder))
        id_a, id_b = self._id_of(g, seg_a), self._id_of(g, seg_b)

        auto_fault_iso_switches: list[str] = []
        if target_segments:
            if id_a in target_segments and id_b not in target_segments:
                source_seg, backup_seg = seg_a, seg_b
                source_feeder, backup_feeder = feeder_a, feeder_b
            elif id_b in target_segments and id_a not in target_segments:
                source_seg, backup_seg = seg_b, seg_a
                source_feeder, backup_feeder = feeder_b, feeder_a
            else:
                raise ValueError(
                    f"target_segments={target_segments} 与联络开关 {tie_switch_id} 的相邻线路段 "
                    f"[{id_a}, {id_b}] 不相连或同时跨接两侧"
                )
            transfer_seg_uris = [self._uri(s) for s in target_segments]
            self._validate_target_segments_connected(g, tie_uri, source_seg, backup_seg, transfer_seg_uris)
        else:
            a_en = id_a in state.energized_equipment
            b_en = id_b in state.energized_equipment
            if (not a_en) and b_en:
                source_seg, backup_seg = seg_a, seg_b
                source_feeder, backup_feeder = feeder_a, feeder_b
                transfer_seg_uris, auto_fault_iso_switches = self._collect_de_energized_island(
                    state, source_seg, blocked_ids=effective_blocked
                )
            elif (not b_en) and a_en:
                source_seg, backup_seg = seg_b, seg_a
                source_feeder, backup_feeder = feeder_b, feeder_a
                transfer_seg_uris, auto_fault_iso_switches = self._collect_de_energized_island(
                    state, source_seg, blocked_ids=effective_blocked
                )
            else:
                if state.feeders[feeder_a].load_rate >= state.feeders[feeder_b].load_rate:
                    source_seg, backup_seg = seg_a, seg_b
                    source_feeder, backup_feeder = feeder_a, feeder_b
                else:
                    source_seg, backup_seg = seg_b, seg_a
                    source_feeder, backup_feeder = feeder_b, feeder_a
                transfer_seg_uris = [source_seg]

        # 合并自动识别的紧邻故障区段隔离开关
        for sw_id in auto_fault_iso_switches:
            if sw_id not in pre_open_switches:
                pre_open_switches.append(sw_id)

        transfer_seg_ids = [self._id_of(g, u) for u in transfer_seg_uris]
        tr_ids, transfer_load_kw, transfer_hh = self._segment_load_and_households(g, transfer_seg_uris)
        backup_info = state.feeders[backup_feeder]
        backup_en = self._id_of(g, backup_seg) in state.energized_equipment

        steps.append(
            ProofStep(
                rule_id="R4",
                rule_name="备用转供路径发现",
                premises=[
                    f"联络开关 {tie_switch_id} 跨接 {source_feeder}({self._id_of(g, source_seg)}) 与 {backup_feeder}({self._id_of(g, backup_seg)})",
                    f"备用侧线路段 {self._id_of(g, backup_seg)} 带电态={backup_en}",
                ],
                conclusion=(
                    f"生成候选转供方案：拟经 {tie_switch_id} 将 {transfer_seg_ids} "
                    f"(配变 {tr_ids}, 负荷 {transfer_load_kw:.0f}kW, {transfer_hh}户) 转供至备用馈线 {backup_feeder}"
                ),
                affected_entities=[tie_switch_id, backup_feeder] + transfer_seg_ids,
            )
        )

        # R5 硬约束逐项校核
        rejection_reasons: list[str] = []
        advisory_notes: list[str] = []

        # 约束 0：严禁向故障/检修隔离区段反送电
        blocked_targets = sorted(set(transfer_seg_ids) & effective_blocked)
        if blocked_targets:
            rejection_reasons.append(
                f"严禁向故障/检修隔离区段 {blocked_targets} 反送电（该区段正在检修或故障隔离中）"
            )

        # 约束 1：联络开关无故障/未隔离、备用侧带电且未被 Active 检修工单闭锁
        if tie_switch_id in effective_blocked:
            rejection_reasons.append(
                f"联络开关 {tie_switch_id} 当前处于故障或检修隔离状态，无法参与转供操作"
            )
        if not backup_en:
            rejection_reasons.append(f"备用侧馈线 {backup_feeder} ({self._id_of(g, backup_seg)}) 当前未带电，无法提供电源")
        if tie_switch_id in state.maintenance_locked_equipment:
            lock_order = state.maintenance_locked_equipment[tie_switch_id]
            rejection_reasons.append(
                f"联络开关 {tie_switch_id} 当前被执行中检修工单 {lock_order} (orderStatus='Active') 闭锁，禁止合闸操作"
            )

        # 约束 2：容量裕度校核（采用 90% 工程安全裕度假设 + 100% 额定硬上限）
        projected_load = round(backup_info.derived_load_kw + transfer_load_kw, 2)
        projected_rate = round(projected_load / backup_info.rated_capacity_kw, 4)
        safety_limit_kw = backup_info.safety_limit_kw

        if projected_load > backup_info.rated_capacity_kw:
            rejection_reasons.append(
                f"备用馈线 {backup_feeder} 容量严重越限：当前动态负荷 {backup_info.derived_load_kw:.0f}kW + "
                f"待转负荷 {transfer_load_kw:.0f}kW = {projected_load:.0f}kW > 额定容量 {backup_info.rated_capacity_kw:.0f}kW "
                f"(转供后负载率 {projected_rate*100:.1f}%，远超 {self.policy.transfer_safety_limit*100:.0f}% 工程假设安全上限 {safety_limit_kw:.0f}kW)"
            )
        elif projected_load > safety_limit_kw:
            rejection_reasons.append(
                f"备用馈线 {backup_feeder} 超出 {self.policy.transfer_safety_limit*100:.0f}% 安全裕度假设线："
                f"转供后负荷 {projected_load:.0f}kW ({projected_rate*100:.1f}%) > 安全上限 {safety_limit_kw:.0f}kW"
            )
        elif projected_rate >= self.policy.heavy_load_threshold:
            advisory_notes.append(
                f"重载预警提示：转供后备用馈线 {backup_feeder} 负载率将达 {projected_rate*100:.1f}% "
                f"(介于 {self.policy.heavy_load_threshold*100:.0f}%~{self.policy.transfer_safety_limit*100:.0f}% 之间，满足安全裕度但需加强运行监视)"
            )

        # 约束 3：防误合环与防扩大停电校核（修复 D3 + D6）
        source_currently_energized = self._id_of(g, source_seg) in state.energized_equipment
        if source_currently_energized and backup_en:
            if check_direct_close_loop or not pre_open_switches:
                rejection_reasons.append(
                    f"违反防误合环约束：{tie_switch_id} 两侧 ({self._id_of(g, source_seg)} 属 {source_feeder}、"
                    f"{self._id_of(g, backup_seg)} 属 {backup_feeder}) 当前均处于带电态，直接合闸将导致双电源非同步合环，"
                    f"必须先断开转出区段上游分段开关实现开环隔离"
                )
            else:
                # 在克隆图上真实推演“先断 pre_open_switches + 再合 tie_switch_id”，校验是否消除合环且无新增停电
                sim_overrides = dict(state.switch_states)
                for sw_id in pre_open_switches:
                    sim_overrides[sw_id] = False
                sim_overrides[tie_switch_id] = True
                verify_state = self.run_state(
                    switch_overrides=sim_overrides,
                    faulted_equipment=state.faulted_equipment,
                    isolated_equipment=state.isolated_equipment,
                )
                if verify_state.loop_warnings:
                    rejection_reasons.append(
                        f"违反防误合环约束：预断开关 {pre_open_switches} 未能有效隔离双电源，"
                        f"合上 {tie_switch_id} 后仍产生合环风险（{'；'.join(verify_state.loop_warnings)}）"
                    )
                new_de_trs = sorted(
                    set(verify_state.outage.de_energized_transformers) - set(state.outage.de_energized_transformers)
                )
                new_de_segs = sorted(
                    set(verify_state.outage.de_energized_segments) - set(state.outage.de_energized_segments)
                )
                new_outage_hh = (
                    verify_state.outage.total_affected_households - state.outage.total_affected_households
                )
                if new_outage_hh > 0 or new_de_trs:
                    rejection_reasons.append(
                        f"违反不扩大停电约束：断开 {pre_open_switches} 并合上 {tie_switch_id} 后，"
                        f"将导致非目标区段 {new_de_segs} (配变 {new_de_trs}) 新增停电 {new_outage_hh} 户"
                    )
                if not verify_state.loop_warnings and new_outage_hh <= 0:
                    advisory_notes.append(
                        f"开环倒闸操作顺序约束：必须先断开分段开关 {pre_open_switches} 隔离 {transfer_seg_ids}，确认无压后再合上 {tie_switch_id}"
                    )
        elif auto_fault_iso_switches:
            advisory_notes.append(
                f"故障区段隔离约束：合上 {tie_switch_id} 前须先断开 {auto_fault_iso_switches} 隔离紧邻故障/检修区段"
            )

        feasible = len(rejection_reasons) == 0

        # 物化 pd:TransferPlan 实例到推理图（修复 D4）
        plan_uri = PD[f"TransferPlan_{tie_switch_id}_to_{backup_feeder}"]
        g.add((plan_uri, RDF.type, PD.TransferPlan))
        g.add((plan_uri, PD.equipmentId, Literal(f"TransferPlan_{tie_switch_id}_to_{backup_feeder}")))
        g.add((plan_uri, PD.proposedTransferVia, tie_uri))
        g.add((plan_uri, PD.sourceFeeder, self._uri(source_feeder)))
        g.add((plan_uri, PD.targetBackupFeeder, self._uri(backup_feeder)))
        g.add((plan_uri, PD.planFeasible, Literal(feasible, datatype=XSD.boolean)))
        g.add(
            (
                plan_uri,
                RDFS.label,
                Literal(
                    f"转供方案({tie_switch_id}: {source_feeder}->{backup_feeder}, {'可行' if feasible else '不可行'})",
                    lang="zh",
                ),
            )
        )

        verdict_str = "可行 (Feasible)" if feasible else f"不可行 (Infeasible)，共 {len(rejection_reasons)} 项约束未通过"
        conclusion_tail = ""
        if rejection_reasons:
            conclusion_tail += f"；拒因: {' | '.join(rejection_reasons)}"
        if advisory_notes:
            conclusion_tail += f"；提示: {' | '.join(advisory_notes)}"
        steps.append(
            ProofStep(
                rule_id="R5",
                rule_name="负荷转供可行性判定",
                premises=[
                    f"闭锁与设备状态检查: {tie_switch_id} Active闭锁={tie_switch_id in state.maintenance_locked_equipment}，联络开关故障/隔离={tie_switch_id in effective_blocked}，隔离区段冲突={blocked_targets or ['无']}",
                    f"容量校核: {backup_feeder} 转供后={projected_load:.0f}/{backup_info.rated_capacity_kw:.0f}kW ({projected_rate*100:.1f}%) vs {self.policy.transfer_safety_limit*100:.0f}%安全假设线({safety_limit_kw:.0f}kW)",
                    f"合环校核: 源侧带电={source_currently_energized}, 预断分段开关={pre_open_switches or ['无']}",
                ],
                conclusion=f"{tie_switch_id} -> {backup_feeder} 判定结果：{verdict_str}{conclusion_tail}",
                affected_entities=[tie_switch_id, backup_feeder] + pre_open_switches + transfer_seg_ids,
            )
        )

        cand = TransferCandidate(
            tie_switch_id=tie_switch_id,
            source_feeder_id=source_feeder,
            backup_feeder_id=backup_feeder,
            required_open_switches=pre_open_switches,
            transfer_segments=transfer_seg_ids,
            transfer_transformers=tr_ids,
            transfer_load_kw=transfer_load_kw,
            transfer_households=transfer_hh,
            backup_current_load_kw=backup_info.derived_load_kw,
            backup_projected_load_kw=projected_load,
            backup_rated_capacity_kw=backup_info.rated_capacity_kw,
            backup_projected_load_rate=projected_rate,
            backup_safety_limit_kw=safety_limit_kw,
            feasible=feasible,
            rejection_reasons=rejection_reasons,
            advisory_notes=advisory_notes,
        )
        return cand, steps

    def discover_outage_transfers(
        self,
        state: ReasoningState,
        blocked_ids: set[str] | None = None,
    ) -> tuple[list[TransferCandidate], list[ProofStep]]:
        """针对当前失电区段，自动发现并校核所有相邻联络开关的转供方案（R4 + R5）。"""
        g = state.inferred_graph
        effective_blocked = state.faulted_equipment | state.isolated_equipment | set(blocked_ids or set())
        candidates: list[TransferCandidate] = []
        all_steps: list[ProofStep] = []

        for tie_uri in sorted(g.subjects(RDF.type, PD.TieSwitch), key=str):
            tie_id = self._id_of(g, tie_uri)
            adj_segs = [
                n
                for n in g.objects(tie_uri, PD.physicallyConnectedTo)
                if isinstance(n, URIRef) and (n, RDF.type, PD.LineSegment) in g
            ]
            if len(adj_segs) != 2:
                continue
            seg_ids = [self._id_of(g, s) for s in adj_segs]
            en_flags = [sid in state.energized_equipment for sid in seg_ids]
            if en_flags.count(False) == 1 and en_flags.count(True) == 1:
                cand, steps = self.evaluate_tie_switch_transfer(
                    state, tie_id, blocked_ids=effective_blocked
                )
                candidates.append(cand)
                all_steps.extend(steps)

        candidates.sort(key=lambda c: (not c.feasible, c.backup_projected_load_rate))
        return candidates, all_steps

    def discover_overload_relief_transfers(
        self,
        state: ReasoningState,
        overloaded_feeder_id: str,
    ) -> tuple[list[TransferCandidate], list[ProofStep]]:
        """针对过载馈线，搜索相邻联络开关并自动推导前置需断开的分段开关（R4 + R5）。"""
        g = state.inferred_graph
        candidates: list[TransferCandidate] = []
        all_steps: list[ProofStep] = []

        for tie_uri in sorted(g.subjects(RDF.type, PD.TieSwitch), key=str):
            tie_id = self._id_of(g, tie_uri)
            adj_segs = sorted(
                (
                    n
                    for n in g.objects(tie_uri, PD.physicallyConnectedTo)
                    if isinstance(n, URIRef) and (n, RDF.type, PD.LineSegment) in g
                ),
                key=str,
            )
            source_seg_uri = None
            for s in adj_segs:
                f_uri = g.value(s, PD.belongsToFeeder)
                if f_uri is not None and self._id_of(g, f_uri) == overloaded_feeder_id:
                    source_seg_uri = s
                    break
            if source_seg_uri is None:
                continue

            source_seg_id = self._id_of(g, source_seg_uri)
            parent_id = state.direct_parent.get(source_seg_id)
            pre_open: list[str] = []
            if parent_id is not None:
                parent_uri = self._uri(parent_id)
                if (parent_uri, RDF.type, PD.SectionSwitch) in g:
                    pre_open.append(parent_id)

            for n in sorted(g.objects(source_seg_uri, PD.physicallyConnectedTo), key=str):
                if isinstance(n, URIRef) and (n, RDF.type, PD.SectionSwitch) in g:
                    n_id = self._id_of(g, n)
                    if n_id != parent_id and state.switch_states.get(n_id, False):
                        pre_open.append(n_id)

            cand, steps = self.evaluate_tie_switch_transfer(
                state,
                tie_id,
                target_segments=[source_seg_id],
                pre_open_switches=pre_open,
            )
            candidates.append(cand)
            all_steps.extend(steps)

        candidates.sort(key=lambda c: (not c.feasible, c.backup_projected_load_rate))
        return candidates, all_steps

    # ------------------------------------------------------------------
    # R7：计划检修工单影响预评估（不污染当前态，严格区分 Planned vs Active）
    # ------------------------------------------------------------------
    def assess_maintenance_order(self, order_id: str) -> MaintenanceAssessment:
        """对指定检修工单执行影响预评估与预转供优化（R1 + R7 + R2 + R6 + R4 + R5 + R9）。"""
        baseline = self.run_state()
        g = baseline.inferred_graph
        order_uri = self._uri(order_id)
        canonical_id = self._id_of(g, order_uri)
        order_label = self._label_of(g, order_uri)
        status = str(g.value(order_uri, PD.orderStatus) or "")
        target_uri = g.value(order_uri, PD.affectsEquipment)
        if not isinstance(target_uri, URIRef):
            raise ValueError(f"检修工单 {order_id} 未关联作用设备")
        target_id = self._id_of(g, target_uri)
        is_currently_locked = target_id in baseline.maintenance_locked_equipment

        steps: list[ProofStep] = [
            ProofStep(
                rule_id="R7",
                rule_name="检修工单态区分与影响预评估",
                premises=[
                    f"工单 {canonical_id} ({order_label}) 状态为 {status}",
                    f"目标作业设备: {target_id}",
                ],
                conclusion=(
                    f"当前实时运行态下 {target_id} 是否闭锁={is_currently_locked}；"
                    f"下面在 What-if 检修窗口沙箱中模拟隔离 {target_id} 进行预评估"
                ),
                affected_entities=[canonical_id, target_id],
            )
        ]

        isolation_switches: list[str] = []
        for n in sorted(g.objects(target_uri, PD.physicallyConnectedTo), key=str):
            if isinstance(n, URIRef) and (n, RDF.type, PD.Switch) in g:
                sw_id = self._id_of(g, n)
                if baseline.switch_states.get(sw_id, False):
                    isolation_switches.append(sw_id)

        iso_overrides = {sw_id: False for sw_id in isolation_switches}
        sim_no_transfer = self.run_state(
            switch_overrides=iso_overrides,
            isolated_equipment={target_id},
            extra_locked_equipment={target_id: canonical_id},
        )
        steps.extend(
            [s for s in sim_no_transfer.proof_trace if s.rule_id in {"R1", "R2", "R6"}]
        )

        candidates, transfer_steps = self.discover_outage_transfers(sim_no_transfer)
        steps.extend(transfer_steps)

        recommended = next((c for c in candidates if c.feasible), None)
        with_transfer_outage: OutageReport | None = None
        post_feeders: dict[str, FeederLoadInfo] = {}
        reduced_hh = 0

        if recommended is not None:
            pre_transfer_overrides = dict(iso_overrides)
            pre_transfer_overrides[recommended.tie_switch_id] = True
            sim_with_transfer = self.run_state(
                switch_overrides=pre_transfer_overrides,
                isolated_equipment={target_id},
                extra_locked_equipment={target_id: canonical_id},
            )
            with_transfer_outage = sim_with_transfer.outage
            post_feeders = sim_with_transfer.feeders
            reduced_hh = (
                sim_no_transfer.outage.total_affected_households
                - sim_with_transfer.outage.total_affected_households
            )
            bf = sim_with_transfer.feeders[recommended.backup_feeder_id]
            steps.append(
                ProofStep(
                    rule_id="R9",
                    rule_name="What-if 转供后全网校核",
                    premises=[
                        f"模拟检修隔离操作: 拉开 {isolation_switches}，隔离 {target_id}",
                        f"同步合上联络开关 {recommended.tie_switch_id} 预转 {recommended.transfer_segments} 至 {recommended.backup_feeder_id}",
                    ],
                    conclusion=(
                        f"预转供生效：{recommended.transfer_transformers} ({reduced_hh} 户) 实现零停电，"
                        f"总停电户数由 {sim_no_transfer.outage.total_affected_households} 户降至 {sim_with_transfer.outage.total_affected_households} 户；"
                        f"备用馈线 {bf.feeder_id} 负荷升至 {bf.derived_load_kw:.0f}/{bf.rated_capacity_kw:.0f}kW ({bf.load_rate*100:.1f}%)，"
                        f"合环告警数={len(sim_with_transfer.loop_warnings)}，闭锁违规数={len(sim_with_transfer.lock_violations)}"
                    ),
                    affected_entities=isolation_switches + [recommended.tie_switch_id, bf.feeder_id],
                )
            )

        return MaintenanceAssessment(
            order_id=canonical_id,
            label=order_label,
            target_equipment_id=target_id,
            order_status=status,
            is_currently_locked=is_currently_locked,
            isolation_switches=isolation_switches,
            without_pre_transfer_outage=sim_no_transfer.outage,
            pre_transfer_candidates=candidates,
            recommended_pre_transfer=recommended,
            with_pre_transfer_outage=with_transfer_outage,
            reduced_outage_households=reduced_hh,
            post_transfer_feeders=post_feeders,
            proof_trace=steps,
        )

    # ------------------------------------------------------------------
    # R8：多点失电反向故障溯源（基于 OWL-RL 物化的 upstreamOf 传递闭包）
    # ------------------------------------------------------------------
    def locate_fault_upstream(
        self,
        outage_transformers: list[str],
        healthy_transformers: list[str] | None = None,
        tripped_protections: list[str] | None = None,
    ) -> FaultLocalizationResult:
        """基于基线供电树 OWL-RL 物化的 pd:upstreamOf 集合求交与差集，定位最小故障嫌疑集合（R8）。"""
        baseline = self.run_state()
        g = baseline.inferred_graph
        healthy_transformers = list(healthy_transformers or [])

        # 自动读取本体图中 pd:protectionTripped=true 的保护装置，并与显式传参合并（修复 D4）
        graph_tripped: set[str] = set()
        for p_uri in g.subjects(RDF.type, PD.ProtectionDevice):
            if isinstance(p_uri, URIRef):
                val = g.value(p_uri, PD.protectionTripped)
                if val is not None and bool(val.toPython()):
                    graph_tripped.add(self._id_of(g, p_uri))
        merged_tripped = sorted(graph_tripped | set(tripped_protections or []))

        def upstream_set(tr_id: str) -> set[str]:
            tr_uri = self._uri(tr_id)
            return {
                self._id_of(g, u)
                for u in g.subjects(PD.upstreamOf, tr_uri)
                if isinstance(u, URIRef)
            }

        outage_upstreams = [upstream_set(t) for t in outage_transformers]
        common_upstream = set.intersection(*outage_upstreams) if outage_upstreams else set()

        healthy_exclude: set[str] = set()
        for ht in healthy_transformers:
            healthy_exclude.add(ht)
            healthy_exclude |= upstream_set(ht)

        suspects_unordered = common_upstream - healthy_exclude

        def depth(eq_id: str) -> int:
            eq_uri = self._uri(eq_id)
            return sum(1 for _ in g.objects(eq_uri, PD.downstreamOf))

        suspects = sorted(suspects_unordered, key=depth)

        refined: list[str] = []
        for p_id in merged_tripped:
            p_uri = self._uri(p_id)
            for eq_uri in g.objects(p_uri, PD.protects):
                if isinstance(eq_uri, URIRef):
                    eq_id = self._id_of(g, eq_uri)
                    if eq_id in suspects and eq_id not in refined:
                        refined.append(eq_id)

        # 修复 D9：区分 4 种清晰准确的说明文案（通俗化表述，避免晦涩术语）
        if not suspects:
            explanation = (
                "未能找到符合条件的故障位置：停电变压器与正常变压器的供电路径存在矛盾，没有共同的独有上游设备。"
            )
        elif refined:
            explanation = (
                f"根据停电范围倒推，问题只可能出在 {' 或 '.join(suspects)}；"
                f"结合保护装置 {'、'.join(merged_tripped)} 的跳闸记录，可进一步锁定故障就在 {'、'.join(refined)}。"
            )
        elif merged_tripped:
            explanation = (
                f"根据停电范围倒推，问题只可能出在 {' 或 '.join(suspects)}；"
                f"虽然收到了保护装置 {'、'.join(merged_tripped)} 的动作记录，但它不在这一片停电范围内，暂时无法进一步缩小范围。"
            )
        else:
            if len(suspects) >= 2:
                explanation = (
                    f"在没有收到保护跳闸信号时，仅靠停电范围无法区分是开关 {suspects[0]} 自身断开，"
                    f"还是紧挨着它的线路 {suspects[1]} 发生故障引起跳闸——这两种情况造成的停电范围完全一样，"
                    f"所以先把 {' 和 '.join(suspects)} 都列为最可能的故障点，避免草率猜测。"
                )
            else:
                explanation = (
                    f"在没有收到保护跳闸信号时，根据停电和正常供电的边界倒推，最可能的故障位置为 {'、'.join(suspects)}。"
                )

        steps = [
            ProofStep(
                rule_id="R8",
                rule_name="多点失电反向故障溯源",
                premises=[
                    f"基于 OWL-RL 传递闭包 pd:upstreamOf 查询失电配变 {outage_transformers} 的公共上游: {sorted(common_upstream, key=depth)}",
                    f"剔除正常配变 {healthy_transformers} 的带电上游路径: {sorted(healthy_exclude & common_upstream, key=depth)}",
                    f"已上报/图内读取保护动作信号: {merged_tripped or ['无']}",
                ],
                conclusion=f"定位最小嫌疑故障设备集合: {suspects}" + (f"；保护信号收敛为: {refined}" if refined else ""),
                affected_entities=suspects + outage_transformers,
            )
        ]

        return FaultLocalizationResult(
            outage_transformers=list(outage_transformers),
            healthy_transformers=healthy_transformers,
            suspect_equipment=suspects,
            tripped_protections=merged_tripped,
            refined_root_cause=refined or suspects,
            explanation=explanation,
            proof_trace=steps,
        )

    # ------------------------------------------------------------------
    # R9：What-if 克隆沙箱推演与反转供电方向校核
    # ------------------------------------------------------------------
    def simulate_what_if(
        self,
        switch_overrides: dict[str, bool],
        faulted_equipment: set[str] | None = None,
    ) -> ReasoningState:
        """在独立内存克隆图上模拟开关变位并附带 R9 校核结论（含 Active 闭锁违规告警）。"""
        state = self.run_state(
            switch_overrides=switch_overrides,
            faulted_equipment=faulted_equipment,
        )
        feeder_brief = [
            f"{fid}:{f.derived_load_kw:.0f}/{f.rated_capacity_kw:.0f}kW({f.load_rate*100:.1f}%, {f.load_status})"
            for fid, f in sorted(state.feeders.items())
        ]
        lock_note = (
            f"，闭锁违规数={len(state.lock_violations)}({' | '.join(state.lock_violations)})"
            if state.lock_violations
            else "，闭锁违规数=0"
        )
        state.proof_trace.append(
            ProofStep(
                rule_id="R9",
                rule_name="What-if 转供后全网校核",
                premises=[
                    f"在 Base Graph 内存克隆副本上执行开关变位 {switch_overrides}",
                    f"故障注入: {sorted(faulted_equipment) if faulted_equipment else ['无']}",
                ],
                conclusion=(
                    f"全网重推演完成：失电户数={state.outage.total_affected_households}，"
                    f"合环告警数={len(state.loop_warnings)}{lock_note}，"
                    f"各馈线动态负荷=[{'; '.join(feeder_brief)}]"
                ),
                affected_entities=list(switch_overrides.keys()) + list(state.feeders.keys()),
            )
        )
        return state

    def is_downstream_of(self, state: ReasoningState, downstream_id: str, upstream_id: str) -> bool:
        """查询 OWL-RL 传递闭包物化结果：downstream_id 是否处于 upstream_id 下游。"""
        return (self._uri(downstream_id), PD.downstreamOf, self._uri(upstream_id)) in state.inferred_graph
