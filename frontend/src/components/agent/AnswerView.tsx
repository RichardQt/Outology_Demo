import type { ReactNode } from 'react'
import {
  Activity,
  AlertTriangle,
  ArrowRight,
  ArrowRightLeft,
  CheckCircle2,
  GitBranch,
  Info,
  Lock,
  Network,
  Radar,
  ShieldAlert,
  Wrench,
  XCircle,
} from 'lucide-react'
import { Badge } from '@/components/ui/badge'
import { EntityChip, TextWithEntityChips } from '@/components/shared/EntityChip'
import type {
  AgentQueryPlan,
  QuestionId,
  TopologyResponse,
  TransferCandidateOut,
} from '@/types/api'

interface FeederMetric {
  derived_load_kw: number
  rated_capacity_kw?: number
  load_rate: number
  load_status: string
}

interface OverloadedTransformerDetail {
  id: string
  current_load_kw?: number
  rated_capacity_kw?: number
  load_rate?: number
  relief_note?: string | null
}

interface AnswerViewProps {
  kind: 'question' | 'chat' | 'simulate'
  questionId?: QuestionId
  intent?: AgentQueryPlan['intent']
  answer: string
  structuredResult?: Record<string, unknown>
  topologySnapshot?: TopologyResponse | null
  onFocusEntities: (entities: string[]) => void
}

function StatusPill({ status }: { status: string }) {
  if (status === 'Overloaded') {
    return (
      <span className="inline-flex items-center gap-1 text-[11.5px] font-semibold text-red-700">
        <span className="h-1.5 w-1.5 rounded-full bg-red-600" />
        过载
      </span>
    )
  }
  if (status === 'HeavyLoad') {
    return (
      <span className="inline-flex items-center gap-1 text-[11.5px] font-semibold text-amber-800">
        <span className="h-1.5 w-1.5 rounded-full bg-amber-500" />
        重载
      </span>
    )
  }
  return (
    <span className="inline-flex items-center gap-1 text-[11.5px] font-medium text-emerald-700">
      <span className="h-1.5 w-1.5 rounded-full bg-emerald-600" />
      正常
    </span>
  )
}

function Section({
  title,
  first = false,
  children,
}: {
  icon?: ReactNode
  title: string
  first?: boolean
  children: ReactNode
}) {
  return (
    <div className={first ? 'space-y-1.5' : 'space-y-1.5 border-t border-slate-100 pt-2.5'}>
      <div className="text-xs font-semibold text-slate-800">{title}</div>
      <div className="space-y-1.5 text-xs leading-relaxed text-slate-700">{children}</div>
    </div>
  )
}

function FeederMetricsList({
  feeders,
  onFocus,
}: {
  feeders: Record<string, FeederMetric>
  onFocus: (entities: string[]) => void
}) {
  const entries = Object.entries(feeders).sort(([a], [b]) => a.localeCompare(b))
  if (entries.length === 0) return null
  return (
    <div className="divide-y divide-slate-100 rounded-md border border-slate-200/80 bg-slate-50/50">
      {entries.map(([fid, f]) => {
        const pct = (f.load_rate * 100).toFixed(1)
        const rateCls =
          f.load_status === 'Overloaded'
            ? 'text-red-700'
            : f.load_status === 'HeavyLoad'
              ? 'text-amber-800'
              : 'text-emerald-700'
        return (
          <div key={fid} className="flex items-center justify-between gap-2 px-2.5 py-1.5 text-xs">
            <EntityChip
              id={fid}
              tone={
                f.load_status === 'Overloaded'
                  ? 'danger'
                  : f.load_status === 'HeavyLoad'
                    ? 'warn'
                    : 'ok'
              }
              onFocus={onFocus}
            />
            <div className="flex items-center gap-2.5 font-mono tabular-nums">
              <span className="text-slate-700">
                {Math.round(f.derived_load_kw)}
                {f.rated_capacity_kw ? ` / ${Math.round(f.rated_capacity_kw)}` : ''} kW
              </span>
              <span className={`w-11 text-right font-semibold ${rateCls}`}>{pct}%</span>
              <StatusPill status={f.load_status} />
            </div>
          </div>
        )
      })}
    </div>
  )
}

function ProseBreakdown({
  text,
  onFocus,
}: {
  text: string
  onFocus: (entities: string[]) => void
}) {
  const sentences = text
    .split(/(?<=[。；])\s*/)
    .map((s) => s.trim())
    .filter(Boolean)

  if (sentences.length <= 1) {
    return (
      <p className="text-xs leading-relaxed text-slate-700">
        <TextWithEntityChips text={text} onFocus={onFocus} />
      </p>
    )
  }

  return (
    <ul className="space-y-1.5 text-xs leading-relaxed text-slate-700">
      {sentences.map((line, i) => {
        const colonIdx = line.indexOf('：')
        const hasLeadLabel = colonIdx > 0 && colonIdx <= 14
        return (
          <li key={i} className="flex items-start gap-1.5">
            <span className="mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full bg-slate-400" />
            <span className="min-w-0 flex-1 break-words">
              {hasLeadLabel ? (
                <>
                  <span className="font-semibold text-slate-900">{line.slice(0, colonIdx + 1)}</span>
                  <TextWithEntityChips text={line.slice(colonIdx + 1)} onFocus={onFocus} />
                </>
              ) : (
                <TextWithEntityChips text={line} onFocus={onFocus} />
              )}
            </span>
          </li>
        )
      })}
    </ul>
  )
}

function TransferCandidateCard({
  cand,
  onFocus,
}: {
  cand: TransferCandidateOut
  onFocus: (entities: string[]) => void
}) {
  if (cand.feasible) {
    const projectedPct = (cand.backup_projected_load_rate * 100).toFixed(1)
    return (
      <div className="space-y-1.5 rounded-md border border-emerald-200/90 bg-emerald-50/45 px-3 py-2 text-xs text-emerald-950">
        <div className="flex flex-wrap items-center justify-between gap-1.5">
          <div className="flex flex-wrap items-center gap-1 font-semibold text-emerald-900">
            <CheckCircle2 className="h-3.5 w-3.5 shrink-0 text-emerald-600" />
            <span>推荐方案：经</span>
            <EntityChip id={cand.tie_switch_id} tone="transfer" onFocus={onFocus} />
            <span>转供至</span>
            <EntityChip id={cand.backup_feeder_id} tone="ok" onFocus={onFocus} />
          </div>
          <span className="font-mono text-[11.5px] font-semibold tabular-nums text-emerald-800">
            可行 · {projectedPct}%
          </span>
        </div>

        <ol className="space-y-1 pl-0.5 text-emerald-950/90">
          {cand.required_open_switches.length > 0 && (
            <li className="flex flex-wrap items-center gap-1">
              <span className="font-mono text-[11px] font-semibold text-emerald-700">1.</span>
              <span>先断开分段开关</span>
              {cand.required_open_switches.map((sw) => (
                <EntityChip key={sw} id={sw} tone="warn" onFocus={onFocus} />
              ))}
              <span>隔离区段</span>
              {cand.transfer_segments.map((seg) => (
                <EntityChip key={seg} id={seg} tone="transfer" onFocus={onFocus} />
              ))}
            </li>
          )}
          <li className="flex flex-wrap items-center gap-1">
            <span className="font-mono text-[11px] font-semibold text-emerald-700">
              {cand.required_open_switches.length > 0 ? '2.' : '1.'}
            </span>
            <span>合上联络开关</span>
            <EntityChip id={cand.tie_switch_id} tone="transfer" onFocus={onFocus} />
            <span>
              ，转供 <b className="font-mono tabular-nums">{Math.round(cand.transfer_load_kw)} kW</b>
              （{cand.transfer_households} 户）至
            </span>
            <EntityChip id={cand.backup_feeder_id} tone="ok" onFocus={onFocus} />
          </li>
        </ol>

        <div className="flex flex-wrap items-center gap-x-3 gap-y-1 border-t border-emerald-200/70 pt-1.5 font-mono text-[11.5px] tabular-nums text-emerald-900">
          <span>
            备用负荷: {Math.round(cand.backup_current_load_kw)} → <b>{Math.round(cand.backup_projected_load_kw)}</b> /{' '}
            {Math.round(cand.backup_rated_capacity_kw)} kW
          </span>
          <span>安全上限: {Math.round(cand.backup_safety_limit_kw)} kW (90%)</span>
        </div>

        {cand.advisory_notes.length > 0 && (
          <div className="space-y-1 border-t border-emerald-200/70 pt-1.5 text-[11.5px] text-amber-900">
            {cand.advisory_notes.map((note, idx) => (
              <div key={idx} className="flex items-start gap-1.5">
                <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0 text-amber-600" />
                <span>{note}</span>
              </div>
            ))}
          </div>
        )}
      </div>
    )
  }

  return (
    <div className="space-y-1 rounded-md border border-slate-200 bg-slate-50/70 px-3 py-2 text-xs text-slate-700">
      <div className="flex flex-wrap items-center justify-between gap-1">
        <div className="flex flex-wrap items-center gap-1 font-medium">
          <XCircle className="h-3.5 w-3.5 shrink-0 text-slate-500" />
          <span>备选</span>
          <EntityChip id={cand.tie_switch_id} tone="locked" onFocus={onFocus} />
          <ArrowRight className="h-3 w-3 text-slate-400" />
          <EntityChip id={cand.backup_feeder_id} onFocus={onFocus} />
        </div>
        <span className="font-mono text-[11px] font-medium text-red-700">
          不可行 ({cand.rejection_reasons.length} 项拒因)
        </span>
      </div>
      <ul className="space-y-0.5 pl-4 text-[11.5px] text-slate-600">
        {cand.rejection_reasons.map((reason, idx) => (
          <li key={idx} className="list-disc">
            {reason}
          </li>
        ))}
      </ul>
    </div>
  )
}

export function AnswerView({
  kind,
  questionId,
  intent,
  answer,
  structuredResult,
  topologySnapshot,
  onFocusEntities,
}: AnswerViewProps) {
  const sr = structuredResult ?? {}

  // ---------------- 1. 开关断开 / 失电传播与恢复 (Q1 / simulate_switch_outage) ----------------
  if (questionId === 'q1' || intent === 'simulate_switch_outage') {
    const segs = (sr.de_energized_segments as string[] | undefined) ?? []
    const trs = (sr.de_energized_transformers as string[] | undefined) ?? []
    const households = Number(sr.total_affected_households ?? 0)
    const alerts = (sr.critical_alerts as string[] | undefined) ?? []
    const feederXLoad = sr.feeder_x_load_kw as number | undefined
    const cands = (sr.transfer_candidates as TransferCandidateOut[] | undefined) ?? []
    const feasibleCands = cands.filter((c) => c.feasible)
    const infeasibleCands = cands.filter((c) => !c.feasible)

    return (
      <div className="space-y-2.5">
        {/* 关键指标摘要行：标签、数值与单位同阅读字号成组，去多徽章堆砌 */}
        <div className="flex flex-wrap items-baseline gap-x-3 gap-y-1 border-b border-slate-100 pb-2 text-xs tabular-nums">
          <span className={households > 0 ? 'font-mono font-semibold text-red-700' : 'font-mono font-semibold text-emerald-700'}>
            停电影响 {households} 户
          </span>
          {alerts.length > 0 && (
            <span className="inline-flex items-center gap-1 font-semibold text-rose-700">
              <ShieldAlert className="h-3.5 w-3.5 text-rose-600" />
              一级保电告警 {alerts.length} 处
            </span>
          )}
          {feederXLoad !== undefined && (
            <span className="font-mono text-slate-600">
              Feeder_X 降至 {Math.round(feederXLoad)} kW
            </span>
          )}
        </div>

        <Section icon={<Activity className="h-3.5 w-3.5 text-slate-600" />} title="停电影响范围" first>
          <div className="flex flex-wrap items-center gap-1.5 text-xs">
            <span className="text-slate-600">停电线路：</span>
            {segs.length > 0 ? (
              segs.map((s) => <EntityChip key={s} id={s} tone="danger" onFocus={onFocusEntities} />)
            ) : (
              <span>无</span>
            )}
          </div>
          <div className="flex flex-wrap items-center gap-1.5 text-xs">
            <span className="text-slate-600">停电变压器：</span>
            {trs.length > 0 ? (
              trs.map((t) => <EntityChip key={t} id={t} tone="danger" onFocus={onFocusEntities} />)
            ) : (
              <span>无</span>
            )}
          </div>
        </Section>

        {alerts.length > 0 && (
          <div className="space-y-1 border-l-2 border-red-500 bg-red-50/45 py-1.5 pr-2 pl-2.5 text-xs text-red-950">
            <div className="font-semibold text-red-800">重点单位停电提醒</div>
            {alerts.map((a, idx) => (
              <p key={idx} className="leading-relaxed">
                <TextWithEntityChips text={a} onFocus={onFocusEntities} />
              </p>
            ))}
          </div>
        )}

        <Section icon={<ArrowRightLeft className="h-3.5 w-3.5 text-blue-600" />} title="改道恢复供电建议">
          {feasibleCands.length > 0 ? (
            feasibleCands.map((c) => (
              <TransferCandidateCard key={c.tie_switch_id} cand={c} onFocus={onFocusEntities} />
            ))
          ) : (
            <p className="text-[11px] text-slate-600">当前没有满足全部安全条件的改道复电方案。</p>
          )}
          {infeasibleCands.map((c) => (
            <TransferCandidateCard key={c.tie_switch_id} cand={c} onFocus={onFocusEntities} />
          ))}
        </Section>
      </div>
    )
  }

  // ---------------- 2. 过载识别与 10kV 减载转供 (Q2 / detect_overload_and_relief) ----------------
  if (questionId === 'q2' || intent === 'detect_overload_and_relief') {
    const ovFeeders = (sr.overloaded_feeders as string[] | undefined) ?? []
    const hvFeeders = (sr.heavyload_feeders as string[] | undefined) ?? []
    const baseFeeders = (sr.baseline_feeders as Record<string, FeederMetric> | undefined) ?? {}
    const postFeeders = (sr.post_transfer_feeders as Record<string, FeederMetric> | undefined) ?? {}
    const cands = (sr.transfer_candidates as TransferCandidateOut[] | undefined) ?? []
    const feasibleCands = cands.filter((c) => c.feasible)
    const infeasibleCands = cands.filter((c) => !c.feasible)

    const rawOvTrs = (sr.overloaded_transformer_details ?? sr.overloaded_transformers) as
      | Array<OverloadedTransformerDetail | string>
      | undefined
    const ovTrDetails: OverloadedTransformerDetail[] = (rawOvTrs ?? []).map((item) =>
      typeof item === 'string' ? { id: item } : item,
    )

    return (
      <div className="space-y-2.5">
        <div className="flex flex-wrap items-baseline gap-x-3 gap-y-1 border-b border-slate-100 pb-2 text-xs tabular-nums">
          <span className="font-mono font-semibold text-red-700">
            过载馈线 {ovFeeders.length} · 过载配变 {ovTrDetails.length}
          </span>
          <span className="font-mono font-semibold text-amber-800">
            重载馈线 {hvFeeders.length}
          </span>
          {feasibleCands.length > 0 && (
            <span className="font-medium text-emerald-700">已找到 10kV 减载方案</span>
          )}
        </div>

        <Section icon={<Activity className="h-3.5 w-3.5 text-red-600" />} title="当前负荷偏高设备" first>
          <ul className="space-y-1.5 text-[11.5px]">
            {ovFeeders.map((fid) => {
              const m = baseFeeders[fid]
              return (
                <li key={fid} className="flex flex-wrap items-center gap-1.5">
                  <span className="font-semibold text-red-800">过载馈线</span>
                  <EntityChip id={fid} tone="danger" onFocus={onFocusEntities} />
                  {m && (
                    <span className="font-mono text-[11px] tabular-nums text-slate-700">
                      {Math.round(m.derived_load_kw)} / {Math.round(m.rated_capacity_kw ?? 0)} kW（
                      <b className="text-red-700">{(m.load_rate * 100).toFixed(1)}%</b>）
                    </span>
                  )}
                </li>
              )
            })}
            {hvFeeders.map((fid) => {
              const m = baseFeeders[fid]
              return (
                <li key={fid} className="flex flex-wrap items-center gap-1.5">
                  <span className="font-semibold text-amber-800">重载馈线</span>
                  <EntityChip id={fid} tone="warn" onFocus={onFocusEntities} />
                  {m && (
                    <span className="font-mono text-[11px] tabular-nums text-slate-700">
                      {Math.round(m.derived_load_kw)} / {Math.round(m.rated_capacity_kw ?? 0)} kW（
                      <b className="text-amber-800">{(m.load_rate * 100).toFixed(1)}%</b>）
                    </span>
                  )}
                </li>
              )
            })}
            {ovTrDetails.map((t) => (
              <li key={t.id} className="space-y-1">
                <div className="flex flex-wrap items-center gap-1.5">
                  <span className="font-semibold text-red-800">过载配变</span>
                  <EntityChip id={t.id} tone="danger" onFocus={onFocusEntities} />
                  {t.load_rate !== undefined && (
                    <span className="font-mono text-[11px] tabular-nums text-slate-700">
                      {t.current_load_kw !== undefined && t.rated_capacity_kw !== undefined
                        ? `${Math.round(t.current_load_kw)} / ${Math.round(t.rated_capacity_kw)} kW（`
                        : '负载率 '}
                      <b className="text-red-700">{(t.load_rate * 100).toFixed(1)}%</b>
                      {t.current_load_kw !== undefined ? '）' : ''}
                    </span>
                  )}
                </div>
                {t.relief_note && (
                  <div className="flex items-start gap-1.5 rounded-md border border-amber-200 bg-amber-50/70 px-2.5 py-1.5 text-[11px] text-amber-900">
                    <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0 text-amber-600" />
                    <span>{t.relief_note}</span>
                  </div>
                )}
              </li>
            ))}
          </ul>
        </Section>

        <Section icon={<ArrowRightLeft className="h-3.5 w-3.5 text-blue-600" />} title="线路减压分流方案">
          {feasibleCands.length > 0 ? (
            feasibleCands.map((c) => (
              <TransferCandidateCard key={c.tie_switch_id} cand={c} onFocus={onFocusEntities} />
            ))
          ) : (
            <p className="text-[11px] text-slate-600">当前没有满足安全条件的线路分流方案。</p>
          )}
          {infeasibleCands.map((c) => (
            <TransferCandidateCard key={c.tie_switch_id} cand={c} onFocus={onFocusEntities} />
          ))}
        </Section>

        {Object.keys(postFeeders).length > 0 && (
          <Section icon={<CheckCircle2 className="h-3.5 w-3.5 text-emerald-600" />} title="分流后验证结果（0 户停电 · 无并网冲突）">
            <FeederMetricsList feeders={postFeeders} onFocus={onFocusEntities} />
          </Section>
        )}
      </div>
    )
  }

  // ---------------- 3. 联络开关转供可行性判定 (Q3 / evaluate_transfer) ----------------
  if (questionId === 'q3' || intent === 'evaluate_transfer') {
    const feasible = Boolean(sr.feasible)
    const tieId = String(sr.tie_switch_id ?? '')
    const srcFeeder = String(sr.source_feeder_id ?? '')
    const backupFeeder = String(sr.backup_feeder_id ?? '')
    const segs = (sr.transfer_segments as string[] | undefined) ?? []
    const loadKw = Number(sr.transfer_load_kw ?? 0)
    const projKw = Number(sr.backup_projected_load_kw ?? 0)
    const ratedKw = Number(sr.backup_rated_capacity_kw ?? 0)
    const projRate = Number(sr.backup_projected_load_rate ?? 0)
    const reasons = (sr.rejection_reasons as string[] | undefined) ?? []

    return (
      <div className="space-y-2.5">
        <div className="flex flex-wrap items-baseline gap-x-3 gap-y-1 border-b border-slate-100 pb-2 text-xs tabular-nums">
          {feasible ? (
            <span className="inline-flex items-center gap-1 font-semibold text-emerald-700">
              <CheckCircle2 className="h-3.5 w-3.5 text-emerald-600" />
              可以操作
            </span>
          ) : (
            <span className="inline-flex items-center gap-1 font-semibold text-red-700">
              <XCircle className="h-3.5 w-3.5 text-red-600" />
              不可行 · 存在 {reasons.length} 项安全限制
            </span>
          )}
          <span className="font-mono text-slate-600">
            转接后预计负荷 {Math.round(projKw)}/{Math.round(ratedKw)} kW ({(projRate * 100).toFixed(1)}%)
          </span>
        </div>

        <Section icon={<ArrowRightLeft className="h-3.5 w-3.5 text-slate-600" />} title="评估的转电路径与负荷" first>
          <div className="flex flex-wrap items-center gap-1.5 text-[11px]">
            <span>路径：</span>
            {srcFeeder && <EntityChip id={srcFeeder} onFocus={onFocusEntities} />}
            {segs.map((s) => (
              <EntityChip key={s} id={s} tone="transfer" onFocus={onFocusEntities} />
            ))}
            <span>经</span>
            {tieId && <EntityChip id={tieId} tone={feasible ? 'transfer' : 'locked'} onFocus={onFocusEntities} />}
            <ArrowRight className="h-3 w-3 text-slate-400" />
            {backupFeeder && <EntityChip id={backupFeeder} tone={feasible ? 'ok' : 'warn'} onFocus={onFocusEntities} />}
            <span className="font-mono text-[10.5px] text-slate-600">（计划转接 {Math.round(loadKw)} kW）</span>
          </div>
        </Section>

        {!feasible && reasons.length > 0 && (
          <Section icon={<Lock className="h-3.5 w-3.5 text-red-600" />} title="不能直接操作的具体原因">
            <ol className="space-y-1.5">
              {reasons.map((r, idx) => (
                <li
                  key={idx}
                  className="flex items-start gap-2 rounded-md border border-red-200/80 bg-red-50/50 px-2.5 py-1.5 text-[11px] leading-relaxed text-red-950"
                >
                  <span className="mt-0.5 flex h-4 w-4 shrink-0 items-center justify-center rounded-full bg-red-100 font-mono text-[10px] font-semibold text-red-800">
                    {idx + 1}
                  </span>
                  <span className="min-w-0 flex-1 break-words">
                    <TextWithEntityChips text={r} onFocus={onFocusEntities} />
                  </span>
                </li>
              ))}
            </ol>
          </Section>
        )}
      </div>
    )
  }

  // ---------------- 4. 计划检修工单预评估 (Q4 / assess_maintenance) ----------------
  if (questionId === 'q4' || intent === 'assess_maintenance') {
    const orderId = String(sr.order_id ?? '')
    const orderStatus = String(sr.order_status ?? '')
    const isLocked = Boolean(sr.is_currently_locked)
    const targetEq = sr.target_equipment_id ? String(sr.target_equipment_id) : ''
    const isoSwitches = (sr.isolation_switches as string[] | undefined) ?? []
    const withoutHh = Number(sr.without_pre_transfer_households ?? 0)
    const withHh = sr.with_pre_transfer_households as number | null | undefined
    const reducedHh = Number(sr.reduced_outage_households ?? 0)
    const pre = sr.recommended_pre_transfer as TransferCandidateOut | null | undefined
    const alerts = (sr.critical_alerts as string[] | undefined) ?? []
    const postFeeders = (sr.post_transfer_feeders as Record<string, FeederMetric> | undefined) ?? {}

    return (
      <div className="space-y-2.5">
        <div className="flex flex-wrap items-center gap-x-3 gap-y-1 border-b border-slate-100 pb-2 text-xs tabular-nums">
          {orderId && <EntityChip id={orderId} tone={isLocked ? 'locked' : 'warn'} onFocus={onFocusEntities} />}
          <span className={isLocked ? 'font-semibold text-violet-700' : 'font-semibold text-amber-800'}>
            {orderStatus === 'Planned'
              ? '计划中'
              : orderStatus === 'Active'
                ? '施工中'
                : orderStatus === 'Completed'
                  ? '已完成'
                  : orderStatus}{' '}
            · {isLocked ? '当前已锁定' : '当前未锁定'}
          </span>
          {reducedHh > 0 && (
            <span className="font-mono font-semibold text-emerald-700">
              提前改道少停 {reducedHh} 户
            </span>
          )}
        </div>

        <Section icon={<Wrench className="h-3.5 w-3.5 text-amber-700" />} title="工单状态与停电隔离范围" first>
          <div className="flex flex-wrap items-center gap-1.5 text-[11px]">
            {targetEq && (
              <>
                <span className="text-slate-500">检修设备：</span>
                <EntityChip id={targetEq} tone="warn" onFocus={onFocusEntities} />
              </>
            )}
            <span className="text-slate-500">开工需断开开关：</span>
            {isoSwitches.map((sw) => (
              <EntityChip key={sw} id={sw} tone="warn" onFocus={onFocusEntities} />
            ))}
          </div>
          <div className="grid grid-cols-3 gap-1.5 pt-0.5 font-mono tabular-nums">
            <div className="rounded-md border border-slate-200 bg-slate-50/80 px-2 py-1">
              <div className="text-[10px] text-slate-500">不改道停电</div>
              <div className="text-xs font-semibold text-slate-800">{withoutHh} 户</div>
            </div>
            <div className="rounded-md border border-emerald-200 bg-emerald-50/70 px-2 py-1">
              <div className="text-[10px] text-emerald-800">改道后停电</div>
              <div className="text-xs font-semibold text-emerald-900">
                {withHh !== null && withHh !== undefined ? `${withHh} 户` : '-'}
              </div>
            </div>
            <div className="rounded-md border border-blue-200 bg-blue-50/70 px-2 py-1">
              <div className="text-[10px] text-blue-800">减少停电</div>
              <div className="text-xs font-semibold text-blue-900">-{reducedHh} 户</div>
            </div>
          </div>
        </Section>

        {pre && (
          <Section icon={<ArrowRightLeft className="h-3.5 w-3.5 text-blue-600" />} title="提前改道供电方案">
            <TransferCandidateCard cand={pre} onFocus={onFocusEntities} />
          </Section>
        )}

        {alerts.length > 0 && (
          <div className="space-y-1 border-l-2 border-red-500 bg-red-50/45 py-1.5 pr-2 pl-2.5 text-xs text-red-950">
            <div className="font-semibold text-red-800">重点单位停电提醒</div>
            {alerts.map((a, idx) => (
              <p key={idx} className="leading-relaxed">
                <TextWithEntityChips text={a} onFocus={onFocusEntities} />
              </p>
            ))}
          </div>
        )}

        {Object.keys(postFeeders).length > 0 && (
          <Section icon={<Activity className="h-3.5 w-3.5 text-slate-600" />} title="改道后各线路负荷">
            <FeederMetricsList feeders={postFeeders} onFocus={onFocusEntities} />
          </Section>
        )}
      </div>
    )
  }

  // ---------------- 5. 反向故障溯源 + 潮流反转 (Q5 / locate_fault_and_simulate) ----------------
  if (questionId === 'q5' || intent === 'locate_fault_and_simulate') {
    const suspects = (sr.suspect_equipment as string[] | undefined) ?? []
    const refined = (sr.refined_with_prot_s1 ?? sr.refined_root_cause) as string[] | undefined
    const explanation = sr.explanation as string | undefined
    const reversed = sr.supply_direction_reversed as boolean | undefined
    const postHh = sr.post_outage_households as number | null | undefined
    const feeders = (sr.feeders as Record<string, FeederMetric> | undefined) ?? {}
    const loopWarns = (sr.loop_warnings as string[] | undefined) ?? []
    const lockViols = (sr.lock_violations as string[] | undefined) ?? []

    return (
      <div className="space-y-2.5">
        <div className="flex flex-wrap items-baseline gap-x-3 gap-y-1 border-b border-slate-100 pb-2 text-xs tabular-nums">
          <span className="font-semibold text-amber-800">最可能故障点 {suspects.length} 处</span>
          {reversed && (
            <span className="inline-flex items-center gap-1 font-semibold text-blue-700">
              <GitBranch className="h-3.5 w-3.5 text-blue-600" />
              已改由备用线路反向送电
            </span>
          )}
          {postHh !== null && postHh !== undefined && (
            <span className="font-mono font-semibold text-emerald-700">
              改道后停电 {postHh} 户
            </span>
          )}
        </div>

        <Section icon={<Radar className="h-3.5 w-3.5 text-amber-700" />} title="第一步：根据停电范围倒推故障点" first>
          <div className="flex flex-wrap items-center gap-1.5 text-[11.5px]">
            <span className="text-slate-600">没有保护报警时，最可能出问题：</span>
            {suspects.map((id) => (
              <EntityChip key={id} id={id} tone="warn" onFocus={onFocusEntities} />
            ))}
          </div>
          {refined && refined.length > 0 && (
            <div className="flex flex-wrap items-center gap-1.5 text-[11.5px]">
              <span className="text-slate-600">
                {sr.refined_with_prot_s1 ? '结合保护装置 Prot_S1 跳闸报警后锁定：' : '结合保护跳闸报警后锁定：'}
              </span>
              {refined.map((id) => (
                <EntityChip key={id} id={id} tone="danger" onFocus={onFocusEntities} />
              ))}
            </div>
          )}
          {explanation && (
            <p className="rounded-md border border-slate-200/80 bg-slate-50 px-2.5 py-1.5 text-[11.5px] leading-relaxed text-slate-700">
              <TextWithEntityChips text={explanation} onFocus={onFocusEntities} />
            </p>
          )}
        </Section>

        {(reversed !== undefined || Object.keys(feeders).length > 0) && (
          <Section icon={<GitBranch className="h-3.5 w-3.5 text-blue-600" />} title="第二步：断开 S1、合上 L1 改道复电后的验证">
            <div className="space-y-1 text-[11.5px]">
              {reversed && (
                <div className="flex flex-wrap items-center gap-1 text-blue-900">
                  <CheckCircle2 className="h-3.5 w-3.5 shrink-0 text-blue-600" />
                  <span>供电方向已调头：原本从左侧取电的</span>
                  <EntityChip id="Line_X2" tone="transfer" onFocus={onFocusEntities} />
                  <span>现在改由右侧备用线路经</span>
                  <EntityChip id="L1" tone="transfer" onFocus={onFocusEntities} />
                  <span>→</span>
                  <EntityChip id="Line_X3" tone="transfer" onFocus={onFocusEntities} />
                  <span>反向送电过来。</span>
                </div>
              )}
              <div className="text-[11px] text-slate-600">
                安全检查：并网冲突 {loopWarns.length} 处 · 检修锁定冲突 {lockViols.length} 处
                {postHh === 0 ? ' · 停电用户已全部恢复用电' : ''}
              </div>
            </div>
            <FeederMetricsList feeders={feeders} onFocus={onFocusEntities} />
          </Section>
        )}
      </div>
    )
  }

  // ---------------- 6. What-if 交互推演 (simulate / simulate_what_if) ----------------
  if (kind === 'simulate' || intent === 'simulate_what_if') {
    const snap = topologySnapshot
    const hh = snap ? snap.outage.total_affected_households : Number(sr.outage_households ?? 0)
    const vipAlerts = snap ? snap.outage.critical_alerts : []
    const loopWarns = snap ? snap.loop_warnings : ((sr.loop_warnings as string[] | undefined) ?? [])
    const lockViols = snap ? snap.lock_violations : ((sr.lock_violations as string[] | undefined) ?? [])
    const feederMap: Record<string, FeederMetric> = snap
      ? Object.fromEntries(
          snap.feeders.map((f) => [
            f.feeder_id,
            {
              derived_load_kw: f.derived_load_kw,
              rated_capacity_kw: f.rated_capacity_kw,
              load_rate: f.load_rate,
              load_status: f.load_status,
            },
          ]),
        )
      : ((sr.feeders as Record<string, FeederMetric> | undefined) ?? {})

    return (
      <div className="space-y-2.5">
        <div className="flex flex-wrap items-baseline gap-x-3 gap-y-1 border-b border-slate-100 pb-2 font-mono text-xs tabular-nums">
          <span className={hh > 0 ? 'font-semibold text-red-700' : 'font-semibold text-emerald-700'}>
            当前停电 {hh} 户
          </span>
          <span className={loopWarns.length > 0 ? 'font-semibold text-red-700' : 'text-slate-600'}>
            合环告警 {loopWarns.length}
          </span>
          <span className={lockViols.length > 0 ? 'font-semibold text-violet-700' : 'text-slate-600'}>
            闭锁违规 {lockViols.length}
          </span>
        </div>

        {vipAlerts.length > 0 && (
          <div className="space-y-1 rounded-md border border-red-200 bg-red-50/70 px-2.5 py-1.5 text-[11px] text-red-900">
            <div className="flex items-center gap-1 font-semibold text-red-800">
              <ShieldAlert className="h-3.5 w-3.5 text-red-600" />
              <span>重要用户保电告警</span>
            </div>
            {vipAlerts.map((a, idx) => (
              <p key={idx}>
                <TextWithEntityChips text={a} onFocus={onFocusEntities} />
              </p>
            ))}
          </div>
        )}

        {loopWarns.length > 0 && (
          <div className="space-y-1 rounded-md border border-red-200 bg-red-50/70 px-2.5 py-1.5 text-[11px] text-red-900">
            <div className="flex items-center gap-1 font-semibold text-red-800">
              <AlertTriangle className="h-3.5 w-3.5 text-red-600" />
              <span>合环并列风险</span>
            </div>
            {loopWarns.map((w, idx) => (
              <p key={idx}>
                <TextWithEntityChips text={w} onFocus={onFocusEntities} />
              </p>
            ))}
          </div>
        )}

        {lockViols.length > 0 && (
          <div className="space-y-1 rounded-md border border-violet-200 bg-violet-50/70 px-2.5 py-1.5 text-[11px] text-violet-900">
            <div className="flex items-center gap-1 font-semibold text-violet-800">
              <Lock className="h-3.5 w-3.5 text-violet-600" />
              <span>Active 检修闭锁违规</span>
            </div>
            {lockViols.map((v, idx) => (
              <p key={idx}>
                <TextWithEntityChips text={v} onFocus={onFocusEntities} />
              </p>
            ))}
          </div>
        )}

        <Section icon={<Activity className="h-3.5 w-3.5 text-slate-600" />} title="各馈线实时动态负荷" first={vipAlerts.length === 0 && loopWarns.length === 0 && lockViols.length === 0}>
          <FeederMetricsList feeders={feederMap} onFocus={onFocusEntities} />
        </Section>
      </div>
    )
  }

  // ---------------- 7. 本体模型结构查询 (query_ontology) ----------------
  if (intent === 'query_ontology') {
    const classCount = Number(sr.class_count ?? 0)
    const classes = (sr.classes as string[] | undefined) ?? []
    const ruleIds = (sr.rule_ids as string[] | undefined) ?? []

    return (
      <div className="space-y-2.5">
        <div className="flex flex-wrap items-baseline gap-x-3 gap-y-1 border-b border-slate-100 pb-2 font-mono text-xs tabular-nums">
          <span className="font-semibold text-blue-800">{classCount} 个核心类</span>
          <span className="text-slate-600">
            {ruleIds.length} 条规则 ({ruleIds[0]}–{ruleIds[ruleIds.length - 1]})
          </span>
        </div>

        <Section icon={<Network className="h-3.5 w-3.5 text-blue-600" />} title="模型摘要" first>
          <ProseBreakdown text={answer} onFocus={onFocusEntities} />
        </Section>

        {classes.length > 0 && (
          <Section icon={<Info className="h-3.5 w-3.5 text-slate-600" />} title={`核心类清单 (${classes.length})`}>
            <div className="flex flex-wrap gap-1">
              {classes.map((c) => (
                <EntityChip key={c} id={c} onFocus={onFocusEntities} />
              ))}
            </div>
          </Section>
        )}
      </div>
    )
  }

  // ---------------- 8. 通用电网运行态 / 单设备查询 (query_topology_status) ----------------
  if (intent === 'query_topology_status') {
    const entityId = sr.entity_id as string | null | undefined
    const feeders = (sr.feeders as Record<string, FeederMetric> | undefined) ?? {}
    const lockedMap = (sr.maintenance_locked_equipment as Record<string, string> | undefined) ?? {}
    const plannedMap = (sr.planned_maintenance_orders as Record<string, string> | undefined) ?? {}

    if (entityId) {
      return (
        <div className="space-y-2">
          <div className="flex items-center gap-1.5">
            <span className="text-[11px] text-slate-500">查询对象：</span>
            <EntityChip id={entityId} tone="transfer" onFocus={onFocusEntities} />
          </div>
          <ProseBreakdown text={answer} onFocus={onFocusEntities} />
        </div>
      )
    }

    return (
      <div className="space-y-2.5">
        <Section icon={<Activity className="h-3.5 w-3.5 text-emerald-600" />} title="全网基线负荷分布" first>
          <FeederMetricsList feeders={feeders} onFocus={onFocusEntities} />
        </Section>
        {(Object.keys(lockedMap).length > 0 || Object.keys(plannedMap).length > 0) && (
          <Section icon={<Wrench className="h-3.5 w-3.5 text-violet-700" />} title="检修闭锁态摘要">
            <div className="space-y-1 text-[11px]">
              {Object.entries(lockedMap).map(([eq, oid]) => (
                <div key={eq} className="flex flex-wrap items-center gap-1.5">
                  <Badge className="h-4 bg-grid-locked px-1.5 text-[10px] text-white">Active 闭锁</Badge>
                  <EntityChip id={eq} tone="locked" onFocus={onFocusEntities} />
                  <span className="text-slate-500">关联工单</span>
                  <EntityChip id={oid} tone="locked" onFocus={onFocusEntities} />
                </div>
              ))}
              {Object.entries(plannedMap).map(([eq, oid]) => (
                <div key={eq} className="flex flex-wrap items-center gap-1.5">
                  <Badge variant="outline" className="h-4 border-amber-300 bg-amber-50 px-1.5 text-[10px] text-amber-800">
                    Planned 未闭锁
                  </Badge>
                  <EntityChip id={eq} tone="warn" onFocus={onFocusEntities} />
                  <span className="text-slate-500">关联工单</span>
                  <EntityChip id={oid} tone="warn" onFocus={onFocusEntities} />
                </div>
              ))}
            </div>
          </Section>
        )}
      </div>
    )
  }

  // ---------------- 9. 兜底结构化分段展示 ----------------
  return <ProseBreakdown text={answer} onFocus={onFocusEntities} />
}
