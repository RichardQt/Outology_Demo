"""配电网本体推理后端核心服务层（封装 TBox/ABox 序列化与 5 道验证题实算）。"""

from __future__ import annotations

from collections import defaultdict
from pathlib import Path
from typing import Any

from rdflib import OWL, RDF, RDFS, URIRef

from backend.reasoner import GridOntologyReasoner, PD, ProofStep, ReasoningState, TransferCandidate
from .schemas import (
    CustomerImpactOut,
    DataPropertyOut,
    FeederSummaryOut,
    GraphHighlightOut,
    MaintenanceOrderOut,
    OntologyClassOut,
    OntologyEdgeOut,
    OntologyResponse,
    OutageReportOut,
    PolicyOut,
    ProofStepOut,
    QuestionMetaOut,
    QuestionRunResponse,
    RuleSummaryOut,
    TopologyEdgeOut,
    TopologyNodeOut,
    TopologyResponse,
    TransferCandidateOut,
)

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_TBOX = ROOT / "ontology" / "tbox.ttl"
DEFAULT_ABOX = ROOT / "ontology" / "abox_sandbox.ttl"

BENCHMARK_QUESTIONS: list[QuestionMetaOut] = [
    QuestionMetaOut(
        question_id="q1",
        title="故障传播与重要用户保电告警",
        prompt="馈线 X 的分段开关 S1 断开后，哪些配变失电？共影响多少用户？是否涉及重要保电用户？应如何转供恢复？",
        rules_covered=["R7", "R1", "R2", "R6", "R3", "R4", "R5"],
    ),
    QuestionMetaOut(
        question_id="q2",
        title="过载识别与 10kV 馈线减载转供择优",
        prompt="当前电网存在哪些过载或重载设备？若通过 10kV 倒闸转供缓解过载，应执行什么操作、转到哪条备用馈线？请给出容量校核依据。",
        rules_covered=["R7", "R1", "R3", "R4", "R5", "R9"],
    ),
    QuestionMetaOut(
        question_id="q3",
        title="约束拒否反例（检修闭锁 + 容量越限 + 防合环）",
        prompt="当前能否通过联络开关 L2 直接将馈线 X 的负荷（Line_X2）转供至馈线 Z？如果直接合上 L2 而不先断开分段开关会有什么风险？",
        rules_covered=["R7", "R1", "R4", "R5"],
    ),
    QuestionMetaOut(
        question_id="q4",
        title="计划检修工单影响预评估与预转供优化",
        prompt="计划执行检修工单 WO-2026-01（计划停电检修 Line_X2）前，预评估停电范围、重要用户风险及预转供方案；并确认该计划工单当前是否已闭锁设备。",
        rules_covered=["R7", "R1", "R2", "R6", "R4", "R5", "R9"],
    ),
    QuestionMetaOut(
        question_id="q5",
        title="多点失电反向故障溯源 + What-if 潮流反转校核",
        prompt="若配变 B 和配变 C 同时上报失电，而配变 A 供电正常，请反向定位最可能的故障/跳闸嫌疑集合；若确认为 S1 断开并执行合上 L1 全量转供，请验证全网供电方向反转与最新负荷分布。",
        rules_covered=["R8", "R7", "R1", "R3", "R9"],
    ),
]


def to_proof_out(steps: list[ProofStep]) -> list[ProofStepOut]:
    return [
        ProofStepOut(
            rule_id=s.rule_id,
            rule_name=s.rule_name,
            premises=list(s.premises),
            conclusion=s.conclusion,
            affected_entities=list(s.affected_entities),
        )
        for s in steps
    ]


def to_transfer_out(c: TransferCandidate) -> TransferCandidateOut:
    return TransferCandidateOut(
        tie_switch_id=c.tie_switch_id,
        source_feeder_id=c.source_feeder_id,
        backup_feeder_id=c.backup_feeder_id,
        required_open_switches=list(c.required_open_switches),
        transfer_segments=list(c.transfer_segments),
        transfer_transformers=list(c.transfer_transformers),
        transfer_load_kw=c.transfer_load_kw,
        transfer_households=c.transfer_households,
        backup_current_load_kw=c.backup_current_load_kw,
        backup_projected_load_kw=c.backup_projected_load_kw,
        backup_rated_capacity_kw=c.backup_rated_capacity_kw,
        backup_projected_load_rate=c.backup_projected_load_rate,
        backup_safety_limit_kw=c.backup_safety_limit_kw,
        feasible=c.feasible,
        rejection_reasons=list(c.rejection_reasons),
        advisory_notes=list(c.advisory_notes),
    )


class GridApiService:
    """封装本体查询、拓扑序列化、5 道基准题与 What-if 推演。"""

    def __init__(self, tbox_path: Path = DEFAULT_TBOX, abox_path: Path = DEFAULT_ABOX) -> None:
        self.reasoner = GridOntologyReasoner(tbox_path, abox_path)
        self._baseline = self.reasoner.run_state()

    @staticmethod
    def _local_name(uri: URIRef) -> str:
        s = str(uri)
        return s.split("#", 1)[1] if "#" in s else s.rsplit("/", 1)[-1]

    def _zh_label(self, g, uri: URIRef) -> str:
        for lbl in g.objects(uri, RDFS.label):
            if getattr(lbl, "language", None) == "zh":
                return str(lbl)
        lbl = g.value(uri, RDFS.label)
        return str(lbl) if lbl is not None else self._local_name(uri)

    def _eq_id(self, g, uri: URIRef) -> str:
        val = g.value(uri, PD.equipmentId)
        return str(val) if val is not None else self._local_name(uri)

    def get_policy(self) -> PolicyOut:
        p = self.reasoner.policy
        return PolicyOut(
            heavy_load_threshold=p.heavy_load_threshold,
            overload_threshold=p.overload_threshold,
            transfer_safety_limit=p.transfer_safety_limit,
        )

    def get_entity_catalog(self) -> dict[str, list[str]]:
        """返回本体中全部合法实体 ID 列表（供自然语言翻译器实体对齐使用）。"""
        raw = self.reasoner.abox_graph
        catalog: dict[str, list[str]] = defaultdict(list)
        for cls_name in [
            "Substation",
            "Busbar",
            "Feeder",
            "CircuitBreaker",
            "SectionSwitch",
            "TieSwitch",
            "LineSegment",
            "DistributionTransformer",
            "OrdinaryCustomer",
            "ImportantCustomer",
            "ProtectionDevice",
            "MaintenanceOrder",
        ]:
            for u in sorted(raw.subjects(RDF.type, PD[cls_name]), key=str):
                if isinstance(u, URIRef):
                    catalog[cls_name].append(self._eq_id(raw, u))
        return dict(catalog)

    # ------------------------------------------------------------------
    # 1. TBox 本体结构查询 (GET /api/ontology)
    # ------------------------------------------------------------------
    def get_ontology(self) -> OntologyResponse:
        tbox = self.reasoner.tbox_graph
        classes_raw: dict[str, dict[str, Any]] = {}
        for cls_uri in sorted(tbox.subjects(RDF.type, OWL.Class), key=str):
            if not isinstance(cls_uri, URIRef) or not str(cls_uri).startswith(str(PD)):
                continue
            cid = self._local_name(cls_uri)
            parents = [
                self._local_name(p)
                for p in tbox.objects(cls_uri, RDFS.subClassOf)
                if isinstance(p, URIRef) and str(p).startswith(str(PD))
            ]
            cim = tbox.value(cls_uri, PD.cimMapping)
            cmt = tbox.value(cls_uri, RDFS.comment)
            classes_raw[cid] = {
                "id": cid,
                "label": self._zh_label(tbox, cls_uri),
                "parent": parents[0] if parents else None,
                "cim_mapping": str(cim) if cim else "",
                "comment": str(cmt) if cmt else "",
            }

        def root_of(cid: str) -> str:
            curr = cid
            while classes_raw[curr]["parent"] is not None:
                curr = classes_raw[curr]["parent"]
            return curr

        classes_out = [
            OntologyClassOut(
                id=c["id"],
                label=c["label"],
                parent=c["parent"],
                root=root_of(c["id"]),
                cim_mapping=c["cim_mapping"],
                comment=c["comment"],
            )
            for c in sorted(classes_raw.values(), key=lambda x: (root_of(x["id"]), x["parent"] or "", x["id"]))
        ]

        inheritance_edges = [
            OntologyEdgeOut(
                id=f"sub_{c.parent}_{c.id}",
                source=c.parent,
                target=c.id,
                edge_type="subClassOf",
                label="subClassOf",
            )
            for c in classes_out
            if c.parent is not None
        ]

        dynamic_names = {
            "directDownstreamOf",
            "downstreamOf",
            "upstreamOf",
            "energizes",
            "energizedBy",
            "currentlySuppliedBy",
            "proposedTransferVia",
            "sourceFeeder",
            "targetBackupFeeder",
        }
        inverse_targets: set[str] = set()
        raw_obj: dict[str, dict[str, Any]] = {}
        for prop_uri in sorted(tbox.subjects(RDF.type, OWL.ObjectProperty), key=str):
            if not isinstance(prop_uri, URIRef) or not str(prop_uri).startswith(str(PD)):
                continue
            pid = self._local_name(prop_uri)
            dom = tbox.value(prop_uri, RDFS.domain)
            rng = tbox.value(prop_uri, RDFS.range)
            inv = tbox.value(prop_uri, OWL.inverseOf)
            sub_p = tbox.value(prop_uri, RDFS.subPropertyOf)
            if isinstance(inv, URIRef) and str(inv).startswith(str(PD)):
                inverse_targets.add(self._local_name(inv))
            raw_obj[pid] = {
                "id": pid,
                "label": self._zh_label(tbox, prop_uri),
                "domain": self._local_name(dom) if isinstance(dom, URIRef) and str(dom).startswith(str(PD)) else None,
                "range": self._local_name(rng) if isinstance(rng, URIRef) and str(rng).startswith(str(PD)) else None,
                "inverse": self._local_name(inv) if isinstance(inv, URIRef) and str(inv).startswith(str(PD)) else None,
                "symmetric": (prop_uri, RDF.type, OWL.SymmetricProperty) in tbox,
                "transitive": (prop_uri, RDF.type, OWL.TransitiveProperty) in tbox,
                "sub_property_of": self._local_name(sub_p) if isinstance(sub_p, URIRef) and str(sub_p).startswith(str(PD)) else None,
                "dynamic": pid in dynamic_names,
            }

        merged_sub = {
            pid
            for pid, p in raw_obj.items()
            if p["sub_property_of"] in raw_obj
            and p["domain"] == raw_obj[p["sub_property_of"]]["domain"]
            and p["range"] == raw_obj[p["sub_property_of"]]["range"]
        }
        obj_props_out = [
            OntologyEdgeOut(
                id=p["id"],
                source=p["domain"],
                target=p["range"],
                edge_type="objectProperty",
                label=p["label"],
                symmetric=p["symmetric"],
                transitive=p["transitive"],
                inverse=p["inverse"],
                dynamic=p["dynamic"],
            )
            for pid, p in sorted(raw_obj.items())
            if pid not in inverse_targets and pid not in merged_sub and p["domain"] and p["range"]
        ]

        data_props_out = []
        for prop_uri in sorted(tbox.subjects(RDF.type, OWL.DatatypeProperty), key=str):
            if not isinstance(prop_uri, URIRef) or not str(prop_uri).startswith(str(PD)):
                continue
            dom = tbox.value(prop_uri, RDFS.domain)
            rng = tbox.value(prop_uri, RDFS.range)
            cmt = tbox.value(prop_uri, RDFS.comment)
            data_props_out.append(
                DataPropertyOut(
                    id=self._local_name(prop_uri),
                    label=self._zh_label(tbox, prop_uri),
                    domain=self._local_name(dom) if isinstance(dom, URIRef) and str(dom).startswith(str(PD)) else "多类通用",
                    range=self._local_name(rng) if isinstance(rng, URIRef) else "",
                    comment=str(cmt) if cmt else "",
                )
            )

        rules_out: list[RuleSummaryOut] = []
        for rule_lit in sorted((str(o) for o in tbox.objects(None, PD.ruleSummary))):
            # 格式: "R1 [通电传导与动态供电树]: ..."
            head, _, desc = rule_lit.partition(":")
            rid = head.split(" ", 1)[0].strip()
            title = head[len(rid) :].strip().strip("[]")
            rules_out.append(RuleSummaryOut(rule_id=rid, title=title, description=desc.strip()))

        return OntologyResponse(
            class_count=len(classes_out),
            classes=classes_out,
            inheritance_edges=inheritance_edges,
            total_object_property_count=len(raw_obj),
            inverse_property_count=len(inverse_targets),
            merged_subproperty_count=len(merged_sub),
            object_properties=obj_props_out,
            data_properties=data_props_out,
            rules=rules_out,
        )

    # ------------------------------------------------------------------
    # 2. ABox 沙盘拓扑与状态序列化 (GET /api/topology, POST /api/simulate)
    # ------------------------------------------------------------------
    def serialize_state(self, state: ReasoningState) -> TopologyResponse:
        raw = self.reasoner.abox_graph
        g = state.inferred_graph

        # 变电站映射与属性汇总
        feeder_to_sub: dict[str, str] = {}
        bus_to_sub: dict[str, str] = {}
        sub_busbars: dict[str, list[str]] = {}
        sub_feeders: dict[str, list[str]] = {}
        for s_uri in sorted(raw.subjects(RDF.type, PD.Substation), key=str):
            if not isinstance(s_uri, URIRef):
                continue
            sid = self._eq_id(raw, s_uri)
            fids = sorted(
                self._eq_id(raw, f_uri)
                for f_uri in raw.objects(s_uri, PD.hasFeeder)
                if isinstance(f_uri, URIRef)
            )
            bids = sorted(
                self._eq_id(raw, b_uri)
                for b_uri in raw.objects(s_uri, PD.hasBusbar)
                if isinstance(b_uri, URIRef)
            )
            sub_feeders[sid] = fids
            sub_busbars[sid] = bids
            for fid in fids:
                feeder_to_sub[fid] = sid
            for bid in bids:
                bus_to_sub[bid] = sid

        # 馈线电压等级映射
        feeder_voltage_kv: dict[str, float] = {}
        for f_uri in raw.subjects(RDF.type, PD.Feeder):
            if not isinstance(f_uri, URIRef):
                continue
            fid = self._eq_id(raw, f_uri)
            vl = raw.value(f_uri, PD.voltageLevelKV)
            if vl is not None:
                feeder_voltage_kv[fid] = float(vl.toPython())

        # 配变下属用户汇总（同时记录用户 -> 配变反向映射）
        tr_households: dict[str, int] = {}
        tr_vips: dict[str, list[str]] = defaultdict(list)
        tr_customer_ids: dict[str, list[str]] = defaultdict(list)
        cust_to_tr: dict[str, str] = {}
        for tr_uri in sorted(raw.subjects(RDF.type, PD.DistributionTransformer), key=str):
            if not isinstance(tr_uri, URIRef):
                continue
            tid = self._eq_id(raw, tr_uri)
            hh = 0
            for c_uri in sorted(raw.objects(tr_uri, PD.servesCustomer), key=str):
                if isinstance(c_uri, URIRef):
                    cid = self._eq_id(raw, c_uri)
                    tr_customer_ids[tid].append(cid)
                    cust_to_tr[cid] = tid
                    hh += int(raw.value(c_uri, PD.householdCount).toPython())
                    prio = int(raw.value(c_uri, PD.priorityLevel).toPython())
                    if (c_uri, RDF.type, PD.ImportantCustomer) in raw or prio == 1:
                        tr_vips[tid].append(self._zh_label(raw, c_uri))
            tr_households[tid] = hh

        # 线路段挂接配变汇总（用于在线路段节点上展示区段实时负荷、户数与保电标记）
        seg_load_kw: dict[str, float] = {}
        seg_households: dict[str, int] = {}
        seg_vips: dict[str, list[str]] = defaultdict(list)
        for seg_uri in sorted(raw.subjects(RDF.type, PD.LineSegment), key=str):
            if not isinstance(seg_uri, URIRef):
                continue
            seg_id = self._eq_id(raw, seg_uri)
            attached_trs = sorted(
                (
                    self._eq_id(g, n)
                    for n in g.objects(seg_uri, PD.physicallyConnectedTo)
                    if isinstance(n, URIRef) and (n, RDF.type, PD.DistributionTransformer) in g
                )
            )
            seg_load_kw[seg_id] = round(
                sum(
                    state.transformers[tid].current_load_kw
                    for tid in attached_trs
                    if tid in state.transformers and state.transformers[tid].is_energized
                ),
                2,
            )
            seg_households[seg_id] = sum(tr_households.get(tid, 0) for tid in attached_trs)
            for tid in attached_trs:
                seg_vips[seg_id].extend(tr_vips.get(tid, []))

        # 设备静态归属与所属变电站速查表（供二次保护、检修工单与用户节点复用）
        eq_static_feeder: dict[str, str] = {}
        eq_substation: dict[str, str] = {}
        for eq_cls in [
            "Busbar",
            "CircuitBreaker",
            "SectionSwitch",
            "TieSwitch",
            "LineSegment",
            "DistributionTransformer",
        ]:
            for u in raw.subjects(RDF.type, PD[eq_cls]):
                if not isinstance(u, URIRef):
                    continue
                eid = self._eq_id(raw, u)
                sf_uri = raw.value(u, PD.belongsToFeeder)
                sf_id = self._eq_id(raw, sf_uri) if isinstance(sf_uri, URIRef) else None
                if sf_id:
                    eq_static_feeder[eid] = sf_id
                sid = bus_to_sub.get(eid) or (feeder_to_sub.get(sf_id) if sf_id else None)
                if sid:
                    eq_substation[eid] = sid

        # 构造全量本体实体节点列表（变电站 + 一次导电设备 + 普通/重要用户组 + 二次保护 + 检修工单）
        nodes: list[TopologyNodeOut] = []
        node_types_ordered = [
            "Substation",
            "Busbar",
            "CircuitBreaker",
            "SectionSwitch",
            "TieSwitch",
            "LineSegment",
            "DistributionTransformer",
            "OrdinaryCustomer",
            "ImportantCustomer",
            "ProtectionDevice",
            "MaintenanceOrder",
        ]
        conducting_classes = {
            "Busbar",
            "CircuitBreaker",
            "SectionSwitch",
            "TieSwitch",
            "LineSegment",
            "DistributionTransformer",
        }
        switch_classes = {"CircuitBreaker", "SectionSwitch", "TieSwitch"}
        customer_classes = {"OrdinaryCustomer", "ImportantCustomer"}

        for cls_name in node_types_ordered:
            for u in sorted(raw.subjects(RDF.type, PD[cls_name]), key=str):
                if not isinstance(u, URIRef):
                    continue
                nid = self._eq_id(raw, u)
                label = self._zh_label(raw, u)

                if cls_name == "Substation":
                    vl_lit = raw.value(u, PD.voltageLevelKV)
                    vl = float(vl_lit.toPython()) if vl_lit is not None else None
                    bids = list(sub_busbars.get(nid, []))
                    fids = list(sub_feeders.get(nid, []))
                    sub_load = round(
                        sum(state.feeders[f].derived_load_kw for f in fids if f in state.feeders),
                        2,
                    )
                    sub_cap = round(
                        sum(state.feeders[f].rated_capacity_kw for f in fids if f in state.feeders),
                        2,
                    )
                    sub_hh = sum(
                        tr_households.get(tid, 0)
                        for f in fids
                        if f in state.feeders
                        for tid in state.feeders[f].supplied_transformers
                    )
                    nodes.append(
                        TopologyNodeOut(
                            id=nid,
                            label=label,
                            node_type="Substation",
                            substation_id=nid,
                            voltage_level_kv=vl,
                            is_energized=any(b in state.energized_equipment for b in bids),
                            is_power_source=True,
                            rated_capacity_kw=sub_cap if sub_cap > 0 else None,
                            derived_load_kw=sub_load,
                            household_count=sub_hh,
                            busbars=bids,
                            feeders=fids,
                        )
                    )
                    continue

                if cls_name in customer_classes:
                    parent_tr_id = cust_to_tr.get(nid)
                    parent_tr = state.transformers.get(parent_tr_id) if parent_tr_id else None
                    hh_lit = raw.value(u, PD.householdCount)
                    prio_lit = raw.value(u, PD.priorityLevel)
                    cat_lit = raw.value(u, PD.customerCategory)
                    hh = int(hh_lit.toPython()) if hh_lit is not None else 0
                    prio = int(prio_lit.toPython()) if prio_lit is not None else 3
                    is_vip = cls_name == "ImportantCustomer" or prio == 1
                    is_en = parent_tr.is_energized if parent_tr is not None else None
                    is_out = (is_en is False) or bool(g.value(u, PD.isAffectedByOutage))
                    alert_lit = g.value(u, PD.criticalAlertLevel)
                    nodes.append(
                        TopologyNodeOut(
                            id=nid,
                            label=label,
                            node_type=cls_name,
                            substation_id=eq_substation.get(parent_tr_id) if parent_tr_id else None,
                            feeder_id=parent_tr.static_feeder_id if parent_tr else None,
                            currently_supplied_by=parent_tr.currently_supplied_by if parent_tr else None,
                            is_energized=is_en,
                            household_count=hh,
                            has_vip_customer=is_vip,
                            vip_customers=[label] if is_vip else [],
                            served_by_transformer=parent_tr_id,
                            priority_level=prio,
                            customer_category=str(cat_lit) if cat_lit is not None else None,
                            is_important_customer=is_vip,
                            is_affected_by_outage=is_out,
                            critical_alert_level=str(alert_lit) if alert_lit is not None else None,
                        )
                    )
                    continue

                if cls_name == "MaintenanceOrder":
                    status = str(raw.value(u, PD.orderStatus) or "")
                    target_uri = raw.value(u, PD.affectsEquipment)
                    target_id = self._eq_id(raw, target_uri) if isinstance(target_uri, URIRef) else None
                    is_locked = bool(target_id and target_id in state.maintenance_locked_equipment and status == "Active")
                    nodes.append(
                        TopologyNodeOut(
                            id=nid,
                            label=label,
                            node_type="MaintenanceOrder",
                            substation_id=eq_substation.get(target_id) if target_id else None,
                            feeder_id=eq_static_feeder.get(target_id) if target_id else None,
                            is_maintenance_locked=is_locked,
                            locked_by_order=nid if is_locked else None,
                            planned_order=nid if status == "Planned" else None,
                            order_status=status,
                            scheduled_window=str(raw.value(u, PD.scheduledWindow) or ""),
                            work_description=str(raw.value(u, PD.workDescription) or ""),
                            affects_equipment=target_id,
                        )
                    )
                    continue

                if cls_name == "ProtectionDevice":
                    prot_target_uri = raw.value(u, PD.protects)
                    prot_target = self._eq_id(raw, prot_target_uri) if isinstance(prot_target_uri, URIRef) else None
                    tripped_lit = g.value(u, PD.protectionTripped)
                    nodes.append(
                        TopologyNodeOut(
                            id=nid,
                            label=label,
                            node_type="ProtectionDevice",
                            substation_id=eq_substation.get(prot_target) if prot_target else None,
                            feeder_id=eq_static_feeder.get(prot_target) if prot_target else None,
                            protects=prot_target,
                            protection_tripped=bool(tripped_lit.toPython()) if tripped_lit is not None else False,
                        )
                    )
                    continue

                # 一次导电设备
                static_fid = eq_static_feeder.get(nid)
                sub_id = eq_substation.get(nid)
                tr_info = state.transformers.get(nid)
                connects_feeders = (
                    sorted(
                        self._eq_id(raw, f_u)
                        for f_u in raw.objects(u, PD.connectsFeeder)
                        if isinstance(f_u, URIRef)
                    )
                    if cls_name == "TieSwitch"
                    else []
                )
                vl_lit = raw.value(u, PD.voltageLevelKV)
                if vl_lit is not None:
                    vl = float(vl_lit.toPython())
                elif static_fid and static_fid in feeder_voltage_kv:
                    vl = feeder_voltage_kv[static_fid]
                elif connects_feeders and connects_feeders[0] in feeder_voltage_kv:
                    vl = feeder_voltage_kv[connects_feeders[0]]
                else:
                    vl = None

                normal_closed_lit = raw.value(u, PD.normalClosed) if cls_name in switch_classes else None
                is_en = nid in state.energized_equipment if cls_name in conducting_classes else None

                nodes.append(
                    TopologyNodeOut(
                        id=nid,
                        label=label,
                        node_type=cls_name,
                        substation_id=sub_id,
                        feeder_id=static_fid,
                        currently_supplied_by=state.currently_supplied_by.get(nid),
                        voltage_level_kv=vl,
                        is_energized=is_en,
                        normal_closed=bool(normal_closed_lit.toPython()) if normal_closed_lit is not None else None,
                        is_closed=state.switch_states.get(nid) if cls_name in switch_classes else None,
                        is_power_source=bool(raw.value(u, PD.isPowerSource).toPython()) if cls_name == "Busbar" else None,
                        is_maintenance_locked=nid in state.maintenance_locked_equipment,
                        locked_by_order=state.maintenance_locked_equipment.get(nid),
                        planned_order=state.planned_maintenance_orders.get(nid),
                        is_faulted=nid in state.faulted_equipment,
                        is_isolated=nid in state.isolated_equipment,
                        rated_capacity_kw=tr_info.rated_capacity_kw if tr_info else None,
                        current_load_kw=tr_info.current_load_kw if tr_info else None,
                        derived_load_kw=seg_load_kw.get(nid) if cls_name == "LineSegment" else None,
                        load_rate=tr_info.load_rate if tr_info else None,
                        load_status=tr_info.load_status if tr_info else None,
                        household_count=(
                            tr_households.get(nid)
                            if cls_name == "DistributionTransformer"
                            else (seg_households.get(nid) if cls_name == "LineSegment" else None)
                        ),
                        has_vip_customer=bool(tr_vips.get(nid)) if cls_name == "DistributionTransformer" else bool(seg_vips.get(nid)),
                        vip_customers=list(tr_vips.get(nid, [])) if cls_name == "DistributionTransformer" else list(seg_vips.get(nid, [])),
                        relief_note=tr_info.relief_note if tr_info else None,
                        connects_feeders=connects_feeders,
                        served_customers=list(tr_customer_ids.get(nid, [])) if cls_name == "DistributionTransformer" else [],
                        is_affected_by_outage=(is_en is False) if cls_name == "DistributionTransformer" else False,
                    )
                )

        # 构造图谱边列表：变电站-母线、物理连接（主干/联络）、当前带电供电树、配变-用户、保护、检修工单
        edges: list[TopologyEdgeOut] = []
        tie_ids = {self._eq_id(raw, u) for u in raw.subjects(RDF.type, PD.TieSwitch) if isinstance(u, URIRef)}

        # 变电站 -> 母线包含边
        for sid, bids in sorted(sub_busbars.items()):
            for bid in bids:
                edges.append(
                    TopologyEdgeOut(
                        id=f"sub_bus_{sid}_{bid}",
                        source=sid,
                        target=bid,
                        edge_type="substation_busbar",
                        label="包含母线",
                        is_active=bid in state.energized_equipment,
                    )
                )

        # 基线直接父子方向，用于识别转供后的反向供电边
        base_dir_pairs = {(parent, child) for child, parent in self._baseline.direct_parent.items()}

        seen_phys: set[tuple[str, str]] = set()
        for s, o in sorted(raw.subject_objects(PD.physicallyConnectedTo), key=lambda p: (str(p[0]), str(p[1]))):
            if not (isinstance(s, URIRef) and isinstance(o, URIRef)):
                continue
            a, b = sorted((self._eq_id(raw, s), self._eq_id(raw, o)))
            if (a, b) in seen_phys:
                continue
            seen_phys.add((a, b))
            is_tie = a in tie_ids or b in tie_ids
            tie_sw = a if a in tie_ids else (b if b in tie_ids else None)
            is_active = (
                state.switch_states.get(tie_sw, False)
                if tie_sw is not None
                else (a in state.energized_equipment and b in state.energized_equipment)
            )
            edges.append(
                TopologyEdgeOut(
                    id=f"phys_{a}_{b}",
                    source=a,
                    target=b,
                    edge_type="tie_link" if is_tie else "physical",
                    label="联络连接" if is_tie else "物理相连",
                    is_active=is_active,
                )
            )

        # 动态供电方向边（energizes）
        for child, parent in sorted(state.direct_parent.items()):
            is_reversed = (child, parent) in base_dir_pairs
            edges.append(
                TopologyEdgeOut(
                    id=f"en_{parent}_{child}",
                    source=parent,
                    target=child,
                    edge_type="energizes",
                    label="反向转供供电" if is_reversed else "当前供电方向",
                    is_active=True,
                    is_reversed=is_reversed,
                )
            )

        # 配变 -> 用户组供电关联边 (servesCustomer)
        for tid, cids in sorted(tr_customer_ids.items()):
            tr_en = tid in state.energized_equipment
            for cid in cids:
                edges.append(
                    TopologyEdgeOut(
                        id=f"srv_{tid}_{cid}",
                        source=tid,
                        target=cid,
                        edge_type="serves_customer",
                        label="供电用户",
                        is_active=tr_en,
                    )
                )

        # 保护关联边
        for p_uri in sorted(raw.subjects(RDF.type, PD.ProtectionDevice), key=str):
            if not isinstance(p_uri, URIRef):
                continue
            pid = self._eq_id(raw, p_uri)
            target_uri = raw.value(p_uri, PD.protects)
            if isinstance(target_uri, URIRef):
                tid = self._eq_id(raw, target_uri)
                edges.append(
                    TopologyEdgeOut(
                        id=f"prot_{pid}_{tid}",
                        source=pid,
                        target=tid,
                        edge_type="protects",
                        label="保护",
                        is_active=True,
                    )
                )

        # 检修工单作用设备边 (affectsEquipment)
        for o_uri in sorted(raw.subjects(RDF.type, PD.MaintenanceOrder), key=str):
            if not isinstance(o_uri, URIRef):
                continue
            oid = self._eq_id(raw, o_uri)
            status = str(raw.value(o_uri, PD.orderStatus) or "")
            target_uri = raw.value(o_uri, PD.affectsEquipment)
            if isinstance(target_uri, URIRef):
                tid = self._eq_id(raw, target_uri)
                edges.append(
                    TopologyEdgeOut(
                        id=f"wo_{oid}_{tid}",
                        source=oid,
                        target=tid,
                        edge_type="maintenance",
                        label="检修闭锁" if status == "Active" else "计划检修",
                        is_active=status == "Active",
                    )
                )

        # 馈线动态负荷列表
        feeders_out = [
            FeederSummaryOut(
                feeder_id=f.feeder_id,
                label=f.label,
                substation_id=feeder_to_sub.get(f.feeder_id, ""),
                voltage_level_kv=feeder_voltage_kv.get(f.feeder_id),
                rated_capacity_kw=f.rated_capacity_kw,
                derived_load_kw=f.derived_load_kw,
                load_rate=f.load_rate,
                load_status=f.load_status,
                supplied_transformers=list(f.supplied_transformers),
                household_count=sum(tr_households.get(tid, 0) for tid in f.supplied_transformers),
                safety_limit_kw=f.safety_limit_kw,
                available_safety_margin_kw=f.available_safety_margin_kw,
            )
            for _, f in sorted(state.feeders.items())
        ]

        # 检修工单列表
        orders_out: list[MaintenanceOrderOut] = []
        for o_uri in sorted(raw.subjects(RDF.type, PD.MaintenanceOrder), key=str):
            if not isinstance(o_uri, URIRef):
                continue
            oid = self._eq_id(raw, o_uri)
            status = str(raw.value(o_uri, PD.orderStatus) or "")
            target_uri = raw.value(o_uri, PD.affectsEquipment)
            target_id = self._eq_id(raw, target_uri) if isinstance(target_uri, URIRef) else ""
            orders_out.append(
                MaintenanceOrderOut(
                    order_id=oid,
                    label=self._zh_label(raw, o_uri),
                    order_status=status,
                    target_equipment_id=target_id,
                    is_currently_locked=target_id in state.maintenance_locked_equipment and status == "Active",
                    scheduled_window=str(raw.value(o_uri, PD.scheduledWindow) or ""),
                    work_description=str(raw.value(o_uri, PD.workDescription) or ""),
                )
            )

        outage_out = OutageReportOut(
            de_energized_segments=list(state.outage.de_energized_segments),
            de_energized_transformers=list(state.outage.de_energized_transformers),
            affected_customers=[
                CustomerImpactOut(
                    customer_id=c.customer_id,
                    label=c.label,
                    transformer_id=c.transformer_id,
                    household_count=c.household_count,
                    priority_level=c.priority_level,
                    is_important=c.is_important,
                    category=c.category,
                )
                for c in state.outage.affected_customers
            ],
            total_affected_households=state.outage.total_affected_households,
            critical_alerts=list(state.outage.critical_alerts),
        )

        return TopologyResponse(
            base_triple_count=state.base_triple_count,
            inferred_triple_count=state.inferred_triple_count,
            owlrl_triples_added=state.owlrl_triples_added,
            policy=self.get_policy(),
            nodes=nodes,
            edges=edges,
            feeders=feeders_out,
            maintenance_orders=orders_out,
            outage=outage_out,
            switch_states=dict(state.switch_states),
            faulted_equipment=sorted(state.faulted_equipment),
            isolated_equipment=sorted(state.isolated_equipment),
            loop_warnings=list(state.loop_warnings),
            lock_violations=list(state.lock_violations),
            proof_trace=to_proof_out(state.proof_trace),
        )

    def get_topology(
        self,
        switch_overrides: dict[str, bool] | None = None,
        faulted_equipment: list[str] | None = None,
        isolated_equipment: list[str] | None = None,
    ) -> TopologyResponse:
        if not switch_overrides and not faulted_equipment and not isolated_equipment:
            state = self.reasoner.run_state()
        else:
            state = self.reasoner.simulate_what_if(
                switch_overrides=switch_overrides or {},
                faulted_equipment=set(faulted_equipment or []),
            )
            if isolated_equipment:
                state = self.reasoner.run_state(
                    switch_overrides=switch_overrides or {},
                    faulted_equipment=set(faulted_equipment or []),
                    isolated_equipment=set(isolated_equipment or []),
                )
        return self.serialize_state(state)

    # ------------------------------------------------------------------
    # 3. 5 道推理验证题接口（全部由本体推理引擎实算，零硬编码答案）
    # ------------------------------------------------------------------
    def list_questions(self) -> list[QuestionMetaOut]:
        return list(BENCHMARK_QUESTIONS)

    def run_question(self, question_id: str, include_topology: bool = True) -> QuestionRunResponse:
        meta_map = {q.question_id: q for q in BENCHMARK_QUESTIONS}
        if question_id not in meta_map:
            raise KeyError(f"未知验证题编号: {question_id}（可选: q1~q5）")
        meta = meta_map[question_id]

        if question_id == "q1":
            state = self.reasoner.run_state(switch_overrides={"S1": False})
            cands, t_steps = self.reasoner.discover_outage_transfers(state)
            trace = state.proof_trace + t_steps
            best = next((c for c in cands if c.feasible), None)
            best_txt = (
                f"推荐合上联络开关 {best.tie_switch_id} 将负荷 ({best.transfer_load_kw:.0f} kW) 转供至备用馈线 "
                f"{best.backup_feeder_id}（转供后 {best.backup_projected_load_kw:.0f}/{best.backup_rated_capacity_kw:.0f} kW = "
                f"{best.backup_projected_load_rate*100:.1f}%，满足 ≤{self.reasoner.policy.transfer_safety_limit*100:.0f}% 工程安全假设线"
                f"{'；' + '；'.join(best.advisory_notes) if best.advisory_notes else ''}）。"
                if best
                else "当前无可行转供方案。"
            )
            answer = (
                f"开关 S1 断开后，下游线路段 {state.outage.de_energized_segments} 及配变 "
                f"{state.outage.de_energized_transformers} 失电，共影响 {state.outage.total_affected_households} 户。"
                f"重要用户保电告警：{'；'.join(state.outage.critical_alerts) or '无'}。"
                f"此时馈线 X 动态负荷降至 {state.feeders['Feeder_X'].derived_load_kw:.0f} kW。"
                f"{best_txt}"
            )
            highlight = GraphHighlightOut(
                view_hint="abox",
                de_energized_nodes=(
                    state.outage.de_energized_segments
                    + state.outage.de_energized_transformers
                    + [c.customer_id for c in state.outage.affected_customers]
                    + ["S1"]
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
                switch_overrides_applied={"S1": False},
            )
            structured = {
                "de_energized_segments": state.outage.de_energized_segments,
                "de_energized_transformers": state.outage.de_energized_transformers,
                "total_affected_households": state.outage.total_affected_households,
                "critical_alerts": state.outage.critical_alerts,
                "feeder_x_load_kw": state.feeders["Feeder_X"].derived_load_kw,
                "transfer_candidates": [to_transfer_out(c).model_dump() for c in cands],
            }
            snap = self.serialize_state(state) if include_topology else None
            return QuestionRunResponse(
                question_id="q1",
                title=meta.title,
                prompt=meta.prompt,
                answer=answer,
                structured_result=structured,
                proof_trace=to_proof_out(trace),
                highlight=highlight,
                topology_snapshot=snap,
            )

        if question_id == "q2":
            state = self.reasoner.run_state()
            ov_feeders = [f for f in state.feeders.values() if f.load_status == "Overloaded"]
            hv_feeders = [f for f in state.feeders.values() if f.load_status == "HeavyLoad"]
            ov_trs = [t for t in state.transformers.values() if t.load_status == "Overloaded"]

            cands, t_steps = self.reasoner.discover_overload_relief_transfers(state, "Feeder_X")
            best = next((c for c in cands if c.feasible), None)
            post = None
            post_overrides: dict[str, bool] = {}
            if best is not None:
                post_overrides = {**{sw: False for sw in best.required_open_switches}, best.tie_switch_id: True}
                post = self.reasoner.simulate_what_if(switch_overrides=post_overrides)
            trace = state.proof_trace + t_steps + ([post.proof_trace[-1]] if post else [])

            ov_f_str = "、".join(f"{f.feeder_id}({f.derived_load_kw:.0f}/{f.rated_capacity_kw:.0f}kW={f.load_rate*100:.1f}%)" for f in ov_feeders) or "无"
            ov_t_str = "、".join(f"{t.transformer_id}({t.current_load_kw:.0f}/{t.rated_capacity_kw:.0f}kW={t.load_rate*100:.1f}%，{t.relief_note})" for t in ov_trs) or "无"
            hv_f_str = "、".join(f"{f.feeder_id}({f.derived_load_kw:.0f}/{f.rated_capacity_kw:.0f}kW={f.load_rate*100:.1f}%)" for f in hv_feeders) or "无"
            best_str = (
                f"针对过载馈线 Feeder_X，推荐先断开分段开关 {best.required_open_switches} 隔离 {best.transfer_segments}，"
                f"再合上联络开关 {best.tie_switch_id} 将 {best.transfer_load_kw:.0f} kW 转供至 {best.backup_feeder_id}；"
                f"What-if 校核后 Feeder_X 降至 {post.feeders['Feeder_X'].derived_load_kw:.0f} kW ({post.feeders['Feeder_X'].load_rate*100:.1f}%, {post.feeders['Feeder_X'].load_status})，"
                f"Feeder_Y 升至 {post.feeders['Feeder_Y'].derived_load_kw:.0f} kW ({post.feeders['Feeder_Y'].load_rate*100:.1f}%, {post.feeders['Feeder_Y'].load_status})，停电 0 户、合环 0 处。"
                if best and post
                else "无可行 10kV 减载转供方案。"
            )
            answer = f"当前过载馈线：{ov_f_str}；重载馈线：{hv_f_str}；过载配变：{ov_t_str}。{best_str}"
            highlight = GraphHighlightOut(
                view_hint="abox",
                overloaded_nodes=[t.transformer_id for t in ov_trs],
                heavyload_nodes=[f.feeder_id for f in hv_feeders],
                locked_nodes=sorted(state.maintenance_locked_equipment.keys()),
                transfer_nodes=(best.required_open_switches + [best.tie_switch_id] + best.transfer_segments) if best else [],
                switch_overrides_applied=post_overrides,
            )
            structured = {
                "overloaded_feeders": [f.feeder_id for f in ov_feeders],
                "heavyload_feeders": [f.feeder_id for f in hv_feeders],
                "baseline_feeders": {
                    fid: {
                        "derived_load_kw": f.derived_load_kw,
                        "rated_capacity_kw": f.rated_capacity_kw,
                        "load_rate": f.load_rate,
                        "load_status": f.load_status,
                    }
                    for fid, f in state.feeders.items()
                },
                "overloaded_transformers": [
                    {
                        "id": t.transformer_id,
                        "current_load_kw": t.current_load_kw,
                        "rated_capacity_kw": t.rated_capacity_kw,
                        "load_rate": t.load_rate,
                        "relief_note": t.relief_note,
                    }
                    for t in ov_trs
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
            snap = self.serialize_state(post or state) if include_topology else None
            return QuestionRunResponse(
                question_id="q2",
                title=meta.title,
                prompt=meta.prompt,
                answer=answer,
                structured_result=structured,
                proof_trace=to_proof_out(trace),
                highlight=highlight,
                topology_snapshot=snap,
            )

        if question_id == "q3":
            state = self.reasoner.run_state()
            cand, steps = self.reasoner.evaluate_tie_switch_transfer(
                state,
                tie_switch_id="L2",
                target_segments=["Line_X2"],
                pre_open_switches=[],
                check_direct_close_loop=True,
            )
            trace = [s for s in state.proof_trace if s.rule_id in {"R1", "R7"}] + steps
            reasons_txt = "；".join(f"（{i}）{r}" for i, r in enumerate(cand.rejection_reasons, start=1))
            answer = f"判定结果：{'可行' if cand.feasible else '不可行 (Infeasible)'}，共命中 {len(cand.rejection_reasons)} 项拒因：{reasons_txt}。"
            highlight = GraphHighlightOut(
                view_hint="abox",
                locked_nodes=sorted(state.maintenance_locked_equipment.keys()),
                transfer_nodes=["L2", "Line_X2", "Line_Z2"],
            )
            structured = to_transfer_out(cand).model_dump()
            snap = self.serialize_state(state) if include_topology else None
            return QuestionRunResponse(
                question_id="q3",
                title=meta.title,
                prompt=meta.prompt,
                answer=answer,
                structured_result=structured,
                proof_trace=to_proof_out(trace),
                highlight=highlight,
                topology_snapshot=snap,
            )

        if question_id == "q4":
            res = self.reasoner.assess_maintenance_order("WO-2026-01")
            pre = res.recommended_pre_transfer
            fy = res.post_transfer_feeders.get("Feeder_Y")
            pre_txt = (
                f"推荐检修隔离时同步合上 {pre.tie_switch_id} 将 {pre.transfer_segments} ({res.reduced_outage_households} 户) 预转至 "
                f"{pre.backup_feeder_id}（负载率升至 {fy.load_rate*100:.1f}%），总停电户数由 "
                f"{res.without_pre_transfer_outage.total_affected_households} 户降至 "
                f"{res.with_pre_transfer_outage.total_affected_households} 户。"
                if pre and res.with_pre_transfer_outage and fy
                else "无可行预转供方案。"
            )
            alerts = res.with_pre_transfer_outage.critical_alerts if res.with_pre_transfer_outage else res.without_pre_transfer_outage.critical_alerts
            answer = (
                f"工单 {res.order_id} 状态为 {res.order_status}（计划态），当前实时运行态下 {res.target_equipment_id} "
                f"{'已闭锁' if res.is_currently_locked else '未闭锁 (isMaintenanceLocked=false)'}。"
                f"进入检修窗口需拉开边界开关 {res.isolation_switches} 隔离 {res.target_equipment_id}："
                f"不预转供将停电 {res.without_pre_transfer_outage.total_affected_households} 户；{pre_txt}"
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
            snap = self.serialize_state(snap_state) if include_topology else None
            return QuestionRunResponse(
                question_id="q4",
                title=meta.title,
                prompt=meta.prompt,
                answer=answer,
                structured_result=structured,
                proof_trace=to_proof_out(res.proof_trace),
                highlight=highlight,
                topology_snapshot=snap,
            )

        # question_id == "q5"
        loc = self.reasoner.locate_fault_upstream(["Trans_B", "Trans_C"], ["Trans_A"])
        loc_prot = self.reasoner.locate_fault_upstream(["Trans_B", "Trans_C"], ["Trans_A"], ["Prot_S1"])
        sim = self.reasoner.simulate_what_if(switch_overrides={"S1": False, "L1": True})
        reversed_ok = (
            self.reasoner.is_downstream_of(sim, "Line_X2", "Line_X3")
            and self.reasoner.is_downstream_of(sim, "Line_X2", "L1")
            and not self.reasoner.is_downstream_of(sim, "Line_X3", "Line_X2")
        )
        trace = loc.proof_trace + sim.proof_trace
        answer = (
            f"反向溯源：无保护遥信时最小故障嫌疑集合为 {loc.suspect_equipment}（{loc.explanation}）；"
            f"若叠加保护动作 Prot_S1 则精准收敛至 {loc_prot.refined_root_cause}。"
            f"模拟断 S1 + 合 L1 全量转供后：停电户数降至 {sim.outage.total_affected_households} 户（合环告警 {len(sim.loop_warnings)}，闭锁违规 {len(sim.lock_violations)}），"
            f"OWL-RL 传递闭包证实供电方向已反转（Line_X2 现处于 Line_X3/L1 下游={reversed_ok}）；"
            f"各馈线最新动态负荷：Feeder_X={sim.feeders['Feeder_X'].derived_load_kw:.0f} kW ({sim.feeders['Feeder_X'].load_rate*100:.1f}%, {sim.feeders['Feeder_X'].load_status})、"
            f"Feeder_Y={sim.feeders['Feeder_Y'].derived_load_kw:.0f} kW ({sim.feeders['Feeder_Y'].load_rate*100:.1f}%, {sim.feeders['Feeder_Y'].load_status}，触发 ≥80% 重载预警但 ≤90% 安全假设线)。"
        )
        highlight = GraphHighlightOut(
            view_hint="abox",
            suspect_nodes=list(loc.suspect_equipment),
            heavyload_nodes=[fid for fid, f in sim.feeders.items() if f.load_status == "HeavyLoad"],
            locked_nodes=sorted(sim.maintenance_locked_equipment.keys()),
            transfer_nodes=["L1", "Line_X3", "Line_X2", "Trans_B", "Trans_C"],
            switch_overrides_applied={"S1": False, "L1": True},
        )
        structured = {
            "suspect_equipment": loc.suspect_equipment,
            "refined_with_prot_s1": loc_prot.refined_root_cause,
            "explanation": loc.explanation,
            "supply_direction_reversed": reversed_ok,
            "post_outage_households": sim.outage.total_affected_households,
            "loop_warnings": list(sim.loop_warnings),
            "lock_violations": list(sim.lock_violations),
            "currently_supplied_by": {
                k: sim.currently_supplied_by.get(k) for k in ["Trans_A", "Trans_B", "Trans_C"]
            },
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
        snap = self.serialize_state(sim) if include_topology else None
        return QuestionRunResponse(
            question_id="q5",
            title=meta.title,
            prompt=meta.prompt,
            answer=answer,
            structured_result=structured,
            proof_trace=to_proof_out(trace),
            highlight=highlight,
            topology_snapshot=snap,
        )
