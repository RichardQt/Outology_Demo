"""FastAPI 冻结版请求与响应数据契约（供前端直接对接）。"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator


# ==============================================================================
# 通用模型
# ==============================================================================
class PolicyOut(BaseModel):
    heavy_load_threshold: float = Field(description="重载预警阈值（工程假设，默认 0.80）")
    overload_threshold: float = Field(description="过载判定阈值（工程假设，默认 1.00）")
    transfer_safety_limit: float = Field(description="转供安全裕度上限（工程假设，默认 0.90，预留 10% N-1 裕度）")
    note: str = "以上阈值均为可配置工程策略假设，并非普适物理常数"


class ProofStepOut(BaseModel):
    rule_id: str
    rule_name: str
    premises: list[str]
    conclusion: str
    affected_entities: list[str] = Field(default_factory=list)


class HealthResponse(BaseModel):
    status: Literal["ok"] = "ok"
    ontology_classes: int
    base_triples: int
    inferred_triples: int
    policy: PolicyOut
    llm_configured: bool
    llm_model: str | None = None
    llm_thinking_enabled: bool | None = None


# ==============================================================================
# 1. 本体模型契约 (GET /api/ontology)
# ==============================================================================
class OntologyClassOut(BaseModel):
    id: str
    label: str
    parent: str | None = None
    root: str
    cim_mapping: str = ""
    comment: str = ""


class OntologyEdgeOut(BaseModel):
    id: str
    source: str
    target: str
    edge_type: Literal["subClassOf", "objectProperty"]
    label: str
    symmetric: bool = False
    transitive: bool = False
    inverse: str | None = None
    dynamic: bool = False


class DataPropertyOut(BaseModel):
    id: str
    label: str
    domain: str
    range: str
    comment: str = ""


class RuleSummaryOut(BaseModel):
    rule_id: str
    title: str
    description: str


class OntologyResponse(BaseModel):
    class_count: int
    classes: list[OntologyClassOut]
    inheritance_edges: list[OntologyEdgeOut]
    total_object_property_count: int
    inverse_property_count: int
    merged_subproperty_count: int
    object_properties: list[OntologyEdgeOut]
    data_properties: list[DataPropertyOut]
    rules: list[RuleSummaryOut]


# ==============================================================================
# 2. 沙盘拓扑与实时推演契约 (GET /api/topology, POST /api/simulate)
# ==============================================================================
class TopologyNodeOut(BaseModel):
    id: str
    label: str
    node_type: str
    substation_id: str | None = None
    feeder_id: str | None = None
    currently_supplied_by: str | None = None
    voltage_level_kv: float | None = None
    is_energized: bool | None = None
    normal_closed: bool | None = None
    is_closed: bool | None = None
    is_power_source: bool | None = None
    is_maintenance_locked: bool = False
    locked_by_order: str | None = None
    planned_order: str | None = None
    is_faulted: bool = False
    is_isolated: bool = False
    rated_capacity_kw: float | None = None
    current_load_kw: float | None = None
    derived_load_kw: float | None = None
    load_rate: float | None = None
    load_status: str | None = None
    household_count: int | None = None
    has_vip_customer: bool = False
    vip_customers: list[str] = Field(default_factory=list)
    relief_note: str | None = None
    protects: str | None = None
    protection_tripped: bool | None = None
    busbars: list[str] = Field(default_factory=list)
    feeders: list[str] = Field(default_factory=list)
    connects_feeders: list[str] = Field(default_factory=list)
    served_by_transformer: str | None = None
    served_customers: list[str] = Field(default_factory=list)
    priority_level: int | None = None
    customer_category: str | None = None
    is_important_customer: bool = False
    is_affected_by_outage: bool = False
    critical_alert_level: str | None = None
    order_status: str | None = None
    scheduled_window: str | None = None
    work_description: str | None = None
    affects_equipment: str | None = None


class TopologyEdgeOut(BaseModel):
    id: str
    source: str
    target: str
    edge_type: Literal[
        "physical",
        "tie_link",
        "energizes",
        "protects",
        "maintenance",
        "substation_busbar",
        "serves_customer",
    ]
    label: str = ""
    is_active: bool = True
    is_reversed: bool = False


class FeederSummaryOut(BaseModel):
    feeder_id: str
    label: str
    substation_id: str
    voltage_level_kv: float | None = None
    rated_capacity_kw: float
    derived_load_kw: float
    load_rate: float
    load_status: str
    supplied_transformers: list[str]
    household_count: int = 0
    safety_limit_kw: float
    available_safety_margin_kw: float


class CustomerImpactOut(BaseModel):
    customer_id: str
    label: str
    transformer_id: str
    household_count: int
    priority_level: int
    is_important: bool
    category: str


class OutageReportOut(BaseModel):
    de_energized_segments: list[str]
    de_energized_transformers: list[str]
    affected_customers: list[CustomerImpactOut]
    total_affected_households: int
    critical_alerts: list[str]


class MaintenanceOrderOut(BaseModel):
    order_id: str
    label: str
    order_status: str
    target_equipment_id: str
    is_currently_locked: bool
    scheduled_window: str = ""
    work_description: str = ""


class TopologyResponse(BaseModel):
    base_triple_count: int
    inferred_triple_count: int
    owlrl_triples_added: int
    policy: PolicyOut
    nodes: list[TopologyNodeOut]
    edges: list[TopologyEdgeOut]
    feeders: list[FeederSummaryOut]
    maintenance_orders: list[MaintenanceOrderOut]
    outage: OutageReportOut
    switch_states: dict[str, bool]
    faulted_equipment: list[str]
    isolated_equipment: list[str]
    loop_warnings: list[str]
    lock_violations: list[str]
    proof_trace: list[ProofStepOut]


class SimulateRequest(BaseModel):
    switch_overrides: dict[str, bool] = Field(default_factory=dict, description="如 {'S1': false, 'L1': true}")
    faulted_equipment: list[str] = Field(default_factory=list, max_length=100, description="模拟故障的一次导电设备 ID 列表")
    isolated_equipment: list[str] = Field(default_factory=list, max_length=100, description="模拟检修隔离的一次导电设备 ID 列表")

    @field_validator("switch_overrides")
    @classmethod
    def check_overrides_size(cls, v: dict[str, bool]) -> dict[str, bool]:
        if len(v) > 100:
            raise ValueError("单次推演最多允许传入 100 个开关变位项")
        return v


# ==============================================================================
# 3. 5 道推理验证题与画布高亮契约
# ==============================================================================
class GraphHighlightOut(BaseModel):
    view_hint: Literal["abox", "tbox"] = "abox"
    de_energized_nodes: list[str] = Field(default_factory=list)
    overloaded_nodes: list[str] = Field(default_factory=list)
    heavyload_nodes: list[str] = Field(default_factory=list)
    suspect_nodes: list[str] = Field(default_factory=list)
    locked_nodes: list[str] = Field(default_factory=list)
    transfer_nodes: list[str] = Field(default_factory=list)
    transfer_edges: list[list[str]] = Field(default_factory=list)
    vip_alert_nodes: list[str] = Field(default_factory=list)
    switch_overrides_applied: dict[str, bool] = Field(default_factory=dict)


class TransferCandidateOut(BaseModel):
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
    rejection_reasons: list[str] = Field(default_factory=list)
    advisory_notes: list[str] = Field(default_factory=list)


class QuestionMetaOut(BaseModel):
    question_id: Literal["q1", "q2", "q3", "q4", "q5"]
    title: str
    prompt: str
    rules_covered: list[str]


class QuestionRunResponse(BaseModel):
    question_id: Literal["q1", "q2", "q3", "q4", "q5"]
    title: str
    prompt: str
    answer: str
    structured_result: dict[str, Any]
    proof_trace: list[ProofStepOut]
    highlight: GraphHighlightOut
    topology_snapshot: TopologyResponse | None = None


class RunAllQuestionsResponse(BaseModel):
    total: int
    results: list[QuestionRunResponse]


# ==============================================================================
# 4. 自然语言 Agent 对话推理契约 (POST /api/chat)
# ------------------------------------------------------------------------------
# 安全约定：LLM 端点与 API Key 仅通过服务端环境变量 (LLM_BASE_URL/LLM_API_KEY/LLM_MODEL) 配置，
# 不允许通过 HTTP 请求体传入任意 URL，彻底消除 SSRF 风险。
# ==============================================================================
class AgentQueryPlan(BaseModel):
    """自然语言翻译后的严格结构化推理指令（所有实际推理均据此由本体引擎执行）。"""

    intent: Literal[
        "simulate_switch_outage",
        "detect_overload_and_relief",
        "evaluate_transfer",
        "assess_maintenance",
        "locate_fault_and_simulate",
        "simulate_what_if",
        "query_ontology",
        "query_topology_status",
        "unrecognized",
    ]
    switches_to_open: list[str] = Field(default_factory=list)
    switch_overrides: dict[str, bool] = Field(default_factory=dict)
    faulted_equipment: list[str] = Field(default_factory=list)
    feeder_id: str | None = None
    tie_switch_id: str | None = None
    target_segments: list[str] | None = None
    pre_open_switches: list[str] | None = None
    check_direct_close_loop: bool = False
    order_id: str | None = None
    outage_transformers: list[str] = Field(default_factory=list)
    healthy_transformers: list[str] = Field(default_factory=list)
    tripped_protections: list[str] = Field(default_factory=list)
    follow_up_switches: dict[str, bool] = Field(default_factory=dict)
    entity_id: str | None = None
    keyword: str | None = None


class ChatRequest(BaseModel):
    question: str = Field(min_length=1, max_length=2000, description="用户自然语言提问（非空，最多 2000 字符）")
    include_topology: bool = Field(default=False, description="是否附带推演后的完整拓扑快照")

    @field_validator("question")
    @classmethod
    def strip_and_require_non_blank(cls, v: str) -> str:
        stripped = v.strip()
        if not stripped:
            raise ValueError("问题不能为空或仅包含空白字符")
        return stripped


class ChatResponse(BaseModel):
    question: str
    translator_mode: Literal["llm_translator", "local_parser"]
    translator_note: str | None = None
    llm_model: str | None = None
    llm_thinking_enabled: bool | None = None
    parsed_query: AgentQueryPlan
    answer: str
    proof_trace: list[ProofStepOut]
    structured_result: dict[str, Any]
    highlight: GraphHighlightOut
    topology_snapshot: TopologyResponse | None = None
