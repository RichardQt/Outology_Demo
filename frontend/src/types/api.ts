/** 与 backend/api/schemas.py 严格 1:1 对齐的前端数据契约 */

export interface PolicyOut {
  heavy_load_threshold: number
  overload_threshold: number
  transfer_safety_limit: number
  note: string
}

export interface ProofStepOut {
  rule_id: string
  rule_name: string
  premises: string[]
  conclusion: string
  affected_entities: string[]
}

export interface HealthResponse {
  status: 'ok'
  ontology_classes: number
  base_triples: number
  inferred_triples: number
  policy: PolicyOut
  llm_configured: boolean
  llm_model: string | null
  llm_thinking_enabled?: boolean | null
}

export interface OntologyClassOut {
  id: string
  label: string
  parent: string | null
  root: string
  cim_mapping: string
  comment: string
}

export interface OntologyEdgeOut {
  id: string
  source: string
  target: string
  edge_type: 'subClassOf' | 'objectProperty'
  label: string
  symmetric: boolean
  transitive: boolean
  inverse: string | null
  dynamic: boolean
}

export interface DataPropertyOut {
  id: string
  label: string
  domain: string
  range: string
  comment: string
}

export interface RuleSummaryOut {
  rule_id: string
  title: string
  description: string
}

export interface OntologyResponse {
  class_count: number
  classes: OntologyClassOut[]
  inheritance_edges: OntologyEdgeOut[]
  total_object_property_count: number
  inverse_property_count: number
  merged_subproperty_count: number
  object_properties: OntologyEdgeOut[]
  data_properties: DataPropertyOut[]
  rules: RuleSummaryOut[]
}

export interface TopologyNodeOut {
  id: string
  label: string
  node_type:
    | 'Substation'
    | 'Busbar'
    | 'CircuitBreaker'
    | 'SectionSwitch'
    | 'TieSwitch'
    | 'LineSegment'
    | 'DistributionTransformer'
    | 'OrdinaryCustomer'
    | 'ImportantCustomer'
    | 'ProtectionDevice'
    | 'MaintenanceOrder'
    | string
  substation_id: string | null
  feeder_id: string | null
  currently_supplied_by: string | null
  voltage_level_kv: number | null
  is_energized: boolean | null
  normal_closed: boolean | null
  is_closed: boolean | null
  is_power_source: boolean | null
  is_maintenance_locked: boolean
  locked_by_order: string | null
  planned_order: string | null
  is_faulted: boolean
  is_isolated: boolean
  rated_capacity_kw: number | null
  current_load_kw: number | null
  derived_load_kw: number | null
  load_rate: number | null
  load_status: string | null
  household_count: number | null
  has_vip_customer: boolean
  vip_customers: string[]
  relief_note: string | null
  protects: string | null
  protection_tripped: boolean | null
  busbars: string[]
  feeders: string[]
  connects_feeders: string[]
  served_by_transformer: string | null
  served_customers: string[]
  priority_level: number | null
  customer_category: string | null
  is_important_customer: boolean
  is_affected_by_outage: boolean
  critical_alert_level: string | null
  order_status: string | null
  scheduled_window: string | null
  work_description: string | null
  affects_equipment: string | null
}

export interface TopologyEdgeOut {
  id: string
  source: string
  target: string
  edge_type:
    | 'physical'
    | 'tie_link'
    | 'energizes'
    | 'protects'
    | 'maintenance'
    | 'substation_busbar'
    | 'serves_customer'
  label: string
  is_active: boolean
  is_reversed: boolean
}

export interface FeederSummaryOut {
  feeder_id: string
  label: string
  substation_id: string
  voltage_level_kv: number | null
  rated_capacity_kw: number
  derived_load_kw: number
  load_rate: number
  load_status: string
  supplied_transformers: string[]
  household_count: number
  safety_limit_kw: number
  available_safety_margin_kw: number
}

export interface CustomerImpactOut {
  customer_id: string
  label: string
  transformer_id: string
  household_count: number
  priority_level: number
  is_important: boolean
  category: string
}

export interface OutageReportOut {
  de_energized_segments: string[]
  de_energized_transformers: string[]
  affected_customers: CustomerImpactOut[]
  total_affected_households: number
  critical_alerts: string[]
}

export interface MaintenanceOrderOut {
  order_id: string
  label: string
  order_status: string
  target_equipment_id: string
  is_currently_locked: boolean
  scheduled_window: string
  work_description: string
}

export interface TopologyResponse {
  base_triple_count: number
  inferred_triple_count: number
  owlrl_triples_added: number
  policy: PolicyOut
  nodes: TopologyNodeOut[]
  edges: TopologyEdgeOut[]
  feeders: FeederSummaryOut[]
  maintenance_orders: MaintenanceOrderOut[]
  outage: OutageReportOut
  switch_states: Record<string, boolean>
  faulted_equipment: string[]
  isolated_equipment: string[]
  loop_warnings: string[]
  lock_violations: string[]
  proof_trace: ProofStepOut[]
}

export interface SimulateRequest {
  switch_overrides: Record<string, boolean>
  faulted_equipment: string[]
  isolated_equipment: string[]
}

export interface GraphHighlightOut {
  view_hint: 'abox' | 'tbox'
  de_energized_nodes: string[]
  overloaded_nodes: string[]
  heavyload_nodes: string[]
  suspect_nodes: string[]
  locked_nodes: string[]
  transfer_nodes: string[]
  transfer_edges: string[][]
  vip_alert_nodes: string[]
  switch_overrides_applied: Record<string, boolean>
}

export interface TransferCandidateOut {
  tie_switch_id: string
  source_feeder_id: string
  backup_feeder_id: string
  required_open_switches: string[]
  transfer_segments: string[]
  transfer_transformers: string[]
  transfer_load_kw: number
  transfer_households: number
  backup_current_load_kw: number
  backup_projected_load_kw: number
  backup_rated_capacity_kw: number
  backup_projected_load_rate: number
  backup_safety_limit_kw: number
  feasible: boolean
  rejection_reasons: string[]
  advisory_notes: string[]
}

export type QuestionId = 'q1' | 'q2' | 'q3' | 'q4' | 'q5'

export interface QuestionMetaOut {
  question_id: QuestionId
  title: string
  prompt: string
  rules_covered: string[]
}

export interface QuestionRunResponse {
  question_id: QuestionId
  title: string
  prompt: string
  answer: string
  structured_result: Record<string, unknown>
  proof_trace: ProofStepOut[]
  highlight: GraphHighlightOut
  topology_snapshot: TopologyResponse | null
}

export interface RunAllQuestionsResponse {
  total: number
  results: QuestionRunResponse[]
}

export interface AgentQueryPlan {
  intent:
    | 'simulate_switch_outage'
    | 'detect_overload_and_relief'
    | 'evaluate_transfer'
    | 'assess_maintenance'
    | 'locate_fault_and_simulate'
    | 'simulate_what_if'
    | 'query_ontology'
    | 'query_topology_status'
    | 'unrecognized'
  switches_to_open: string[]
  switch_overrides: Record<string, boolean>
  faulted_equipment: string[]
  feeder_id: string | null
  tie_switch_id: string | null
  target_segments: string[] | null
  pre_open_switches: string[] | null
  check_direct_close_loop: boolean
  order_id: string | null
  outage_transformers: string[]
  healthy_transformers: string[]
  tripped_protections: string[]
  follow_up_switches: Record<string, boolean>
  entity_id: string | null
  keyword: string | null
}

export interface ChatRequest {
  question: string
  include_topology?: boolean
}

export interface ChatResponse {
  question: string
  translator_mode: 'llm_translator' | 'local_parser'
  translator_note: string | null
  llm_model?: string | null
  llm_thinking_enabled?: boolean | null
  parsed_query: AgentQueryPlan
  answer: string
  proof_trace: ProofStepOut[]
  structured_result: Record<string, unknown>
  highlight: GraphHighlightOut
  topology_snapshot: TopologyResponse | null
}
