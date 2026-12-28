"""推理引擎数据结构与工程策略配置。"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any
from rdflib import Graph


@dataclass(frozen=True)
class ReasoningPolicy:
    """可配置的配网工程运行策略阈值（明确标注为工程假设，非普适物理常数）。"""

    heavy_load_threshold: float = 0.80  # 重载预警阈值假设：80%
    overload_threshold: float = 1.00  # 过载判定阈值假设：100%
    transfer_safety_limit: float = 0.90  # 转供安全裕度上限假设：90%（预留 10% N-1 裕度）


@dataclass
class ProofStep:
    """可解释推理链中的单条规则命中记录（Proof Trace）。"""

    rule_id: str
    rule_name: str
    premises: list[str]
    conclusion: str
    affected_entities: list[str] = field(default_factory=list)

    def format_line(self) -> str:
        premise_str = "；".join(self.premises)
        return f"[{self.rule_id} {self.rule_name}] 前提: {premise_str} => 结论: {self.conclusion}"


@dataclass
class FeederLoadInfo:
    """馈线动态聚合负荷信息（由当前带电下游配变实时求和，非静态存储）。"""

    feeder_id: str
    label: str
    rated_capacity_kw: float
    derived_load_kw: float
    load_rate: float
    load_status: str  # Normal | HeavyLoad | Overloaded
    supplied_transformers: list[str]
    safety_limit_kw: float
    available_safety_margin_kw: float


@dataclass
class TransformerLoadInfo:
    """配变运行与负荷信息。"""

    transformer_id: str
    label: str
    rated_capacity_kw: float
    current_load_kw: float
    load_rate: float
    load_status: str  # Normal | HeavyLoad | Overloaded
    is_energized: bool
    currently_supplied_by: str | None
    static_feeder_id: str | None
    relief_note: str | None = None


@dataclass
class CustomerImpact:
    """受停电影响的用户明细。"""

    customer_id: str
    label: str
    transformer_id: str
    household_count: int
    priority_level: int
    is_important: bool
    category: str


@dataclass
class OutageReport:
    """停电影响聚合报告。"""

    de_energized_segments: list[str]
    de_energized_transformers: list[str]
    affected_customers: list[CustomerImpact]
    total_affected_households: int
    critical_alerts: list[str]


@dataclass
class TransferCandidate:
    """候选负荷转供方案与 R5 约束校核结果。"""

    tie_switch_id: str
    source_feeder_id: str
    backup_feeder_id: str
    required_open_switches: list[str]
    transfer_segments: list[str]
    transfer_transformers: list[str]
    transfer_load_kw: float
    transfer_households: int
    backup_current_load_kw: float
    backup_projected_load_kw: float
    backup_rated_capacity_kw: float
    backup_projected_load_rate: float
    backup_safety_limit_kw: float
    feasible: bool
    rejection_reasons: list[str] = field(default_factory=list)
    advisory_notes: list[str] = field(default_factory=list)


@dataclass
class MaintenanceAssessment:
    """检修工单预评估结果（R7 + R2 + R4 + R5 + R6 + R9）。"""

    order_id: str
    label: str
    target_equipment_id: str
    order_status: str
    is_currently_locked: bool
    isolation_switches: list[str]
    without_pre_transfer_outage: OutageReport
    pre_transfer_candidates: list[TransferCandidate]
    recommended_pre_transfer: TransferCandidate | None
    with_pre_transfer_outage: OutageReport | None
    reduced_outage_households: int
    post_transfer_feeders: dict[str, FeederLoadInfo] = field(default_factory=dict)
    proof_trace: list[ProofStep] = field(default_factory=list)


@dataclass
class FaultLocalizationResult:
    """多点失电反向故障溯源结果（R8）。"""

    outage_transformers: list[str]
    healthy_transformers: list[str]
    suspect_equipment: list[str]
    tripped_protections: list[str]
    refined_root_cause: list[str]
    explanation: str
    proof_trace: list[ProofStep] = field(default_factory=list)


@dataclass
class ReasoningState:
    """单次推理或 What-if 沙箱推演的完整物化状态快照。"""

    inferred_graph: Graph
    base_triple_count: int
    inferred_triple_count: int
    owlrl_triples_added: int
    energized_equipment: set[str]
    de_energized_equipment: set[str]
    currently_supplied_by: dict[str, str]
    direct_parent: dict[str, str]
    switch_states: dict[str, bool]
    faulted_equipment: set[str]
    isolated_equipment: set[str]
    maintenance_locked_equipment: dict[str, str]  # equipment_id -> active order_id
    planned_maintenance_orders: dict[str, str]  # equipment_id -> planned order_id
    lock_violations: list[str]
    feeders: dict[str, FeederLoadInfo]
    transformers: dict[str, TransformerLoadInfo]
    outage: OutageReport
    loop_warnings: list[str]
    proof_trace: list[ProofStep]
    metadata: dict[str, Any] = field(default_factory=dict)
