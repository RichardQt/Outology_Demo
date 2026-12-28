import { useState, type ReactNode } from 'react'
import {
  AlertTriangle,
  ArrowLeft,
  ArrowRight,
  Flame,
  Lock,
  Power,
  ShieldAlert,
} from 'lucide-react'
import { Alert, AlertDescription } from '@/components/ui/alert'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { ScrollArea } from '@/components/ui/scroll-area'
import { Skeleton } from '@/components/ui/skeleton'
import { Switch } from '@/components/ui/switch'
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table'
import type { ViewMode } from '@/components/graph/GridCanvas'
import {
  cleanZhPropLabel,
  groupTBoxObjectProperties,
  parseSelectedTBoxEdgeId,
  TBOX_DOMAIN_META,
} from '@/lib/layout-tbox'
import type { OntologyResponse, TopologyResponse } from '@/types/api'

interface NodeInspectorProps {
  viewMode: ViewMode
  topology: TopologyResponse | null
  ontology: OntologyResponse | null
  selectedId: string | null
  isSimulating: boolean
  onSelect: (id: string | null) => void
  onToggleSwitch: (switchId: string, nextClosed: boolean) => void
  onToggleFault: (equipmentId: string, nextFaulted: boolean) => void
}

const SWITCH_TYPES = new Set(['CircuitBreaker', 'SectionSwitch', 'TieSwitch'])
const CONDUCTING_TYPES = new Set([
  'Busbar',
  'CircuitBreaker',
  'SectionSwitch',
  'TieSwitch',
  'LineSegment',
  'DistributionTransformer',
])
const CUSTOMER_TYPES = new Set(['OrdinaryCustomer', 'ImportantCustomer'])

function InspectorFrame({
  headerLeft,
  headerRight,
  footer,
  children,
}: {
  headerLeft: ReactNode
  headerRight?: ReactNode
  footer?: ReactNode
  children: ReactNode
}) {
  return (
    <div className="panel-surface flex h-full flex-col overflow-hidden rounded-md">
      <div className="flex shrink-0 items-center justify-between gap-2 border-b border-border bg-slate-50/70 px-3.5 py-1.5">
        <div className="flex min-w-0 flex-wrap items-center gap-1.5">{headerLeft}</div>
        {headerRight && <div className="shrink-0">{headerRight}</div>}
      </div>
      <div className="min-h-0 flex-1 overflow-hidden">
        <ScrollArea className="h-full px-3.5 py-2">{children}</ScrollArea>
      </div>
      {footer && (
        <div className="shrink-0 border-t border-border bg-slate-50/85 px-3.5 py-1.5">
          {footer}
        </div>
      )}
    </div>
  )
}

function InspectorSkeleton() {
  return (
    <div className="panel-surface flex h-full flex-col overflow-hidden rounded-md">
      <div className="flex items-center justify-between border-b border-border bg-slate-50/70 px-3.5 py-1.5">
        <Skeleton className="h-4 w-40 rounded" />
        <Skeleton className="h-4 w-16 rounded" />
      </div>
      <div className="space-y-2 p-3.5" aria-hidden="true">
        <Skeleton className="h-7 w-full rounded" />
        <Skeleton className="h-9 w-full rounded" />
        <Skeleton className="h-9 w-full rounded" />
      </div>
    </div>
  )
}

function BackToSummaryButton({ label, onClick }: { label: string; onClick: () => void }) {
  return (
    <Button
      variant="ghost"
      size="sm"
      className="h-6 gap-1 px-2 text-[11px] text-slate-600 hover:bg-white hover:text-slate-900"
      onClick={onClick}
    >
      <ArrowLeft className="h-3 w-3" />
      {label}
    </Button>
  )
}

function AttrCell({
  label,
  value,
  highlight,
}: {
  label: string
  value: string
  highlight?: 'danger' | 'warn' | 'locked' | 'vip' | 'ok'
}) {
  const valueClass =
    highlight === 'danger'
      ? 'text-grid-overloaded'
      : highlight === 'warn'
        ? 'text-amber-700'
        : highlight === 'locked'
          ? 'text-grid-locked'
          : highlight === 'vip'
            ? 'text-rose-700'
            : highlight === 'ok'
              ? 'text-emerald-700'
              : 'text-foreground'

  return (
    <div className="min-w-0 py-0.5">
      <div className="text-[11px] text-slate-500">{label}</div>
      <div
        title={value}
        className={`mt-0.5 truncate font-mono text-[12.5px] font-semibold tabular-nums ${valueClass}`}
      >
        {value}
      </div>
    </div>
  )
}

export function NodeInspector({
  viewMode,
  topology,
  ontology,
  selectedId,
  isSimulating,
  onSelect,
  onToggleSwitch,
  onToggleFault,
}: NodeInspectorProps) {
  const [tboxOverviewTab, setTboxOverviewTab] = useState<'guide' | 'rules'>('guide')

  // ---------------- TBox 视图：对外讲解友好的概念、关系与规则说明台 ----------------
  if (viewMode === 'tbox') {
    if (!ontology) {
      return <InspectorSkeleton />
    }

    const classLabelById = new Map(ontology.classes.map((c) => [c.id, c.label]))
    const propLabelById = new Map(
      ontology.object_properties.map((p) => [p.id, cleanZhPropLabel(p.label)]),
    )
    const groupedRelations = groupTBoxObjectProperties(ontology)
    const selectedEdgeId = parseSelectedTBoxEdgeId(selectedId)
    const selectedRel = selectedEdgeId
      ? groupedRelations.find((g) => g.edgeId === selectedEdgeId) ?? null
      : null
    const cls = !selectedEdgeId && selectedId
      ? ontology.classes.find((c) => c.id === selectedId) ?? null
      : null

    // 1. 选中某条业务关系边：展示直观的「起点 → 关系 → 终点」业务讲解卡片
    if (selectedRel) {
      const srcZh = classLabelById.get(selectedRel.source) ?? selectedRel.source
      const tgtZh = classLabelById.get(selectedRel.target) ?? selectedRel.target
      return (
        <InspectorFrame
          headerLeft={
            <>
              <span
                className={`h-2 w-2 shrink-0 rounded-full ${selectedRel.dynamic ? 'bg-blue-600' : 'bg-slate-500'}`}
              />
              <h2 className="text-xs font-semibold text-foreground">{selectedRel.zhTitle}</h2>
              <span
                className={
                  selectedRel.dynamic
                    ? 'text-[11px] font-medium text-blue-700'
                    : 'text-[11px] text-slate-500'
                }
              >
                {selectedRel.dynamic ? '动态推理关系' : '静态拓扑关系'}
              </span>
            </>
          }
          headerRight={<BackToSummaryButton label="返回导览" onClick={() => onSelect(null)} />}
        >
          <div className="space-y-2.5 text-xs">
            {/* 关系方向可视化条 */}
            <div className="flex flex-wrap items-center gap-2 rounded-md border border-slate-200/85 bg-slate-50/70 px-3 py-2">
              <button
                type="button"
                onClick={() => onSelect(selectedRel.source)}
                className="cursor-pointer rounded border border-slate-200 bg-white px-2 py-0.5 font-medium text-slate-900 transition-colors hover:border-blue-300 hover:bg-blue-50 hover:text-blue-800"
              >
                {srcZh}
              </button>
              <span className="inline-flex items-center gap-1 font-medium text-slate-600">
                <ArrowRight
                  className={`h-3.5 w-3.5 ${selectedRel.dynamic ? 'text-blue-600' : 'text-slate-500'}`}
                />
                <span className={selectedRel.dynamic ? 'text-blue-700' : 'text-slate-800'}>
                  {selectedRel.zhTitle}
                </span>
                <ArrowRight
                  className={`h-3.5 w-3.5 ${selectedRel.dynamic ? 'text-blue-600' : 'text-slate-500'}`}
                />
              </span>
              <button
                type="button"
                onClick={() => onSelect(selectedRel.target)}
                className="cursor-pointer rounded border border-slate-200 bg-white px-2 py-0.5 font-medium text-slate-900 transition-colors hover:border-blue-300 hover:bg-blue-50 hover:text-blue-800"
              >
                {tgtZh}
              </button>
            </div>

            <p className="text-xs leading-relaxed text-slate-600">
              {selectedRel.dynamic
                ? '属于动态推理层关系：不在静态电网底图中写死，而是由规则引擎与 OWL-RL 在开关变位、故障隔离或负荷转供时实时推演生成。'
                : '属于静态结构层关系：描述配电网固有的设备连接、站线隶属或保护监测结构，为动态推理提供拓扑骨架。'}
            </p>

            {/* 所含具体关系逐条解读 */}
            <div className="divide-y divide-slate-100 border-t border-slate-100">
              {selectedRel.props.map((p) => {
                const traits: string[] = []
                if (p.symmetric) traits.push('双向互通（对称）')
                if (p.transitive) traits.push('可沿链路多跳传递')
                if (p.inverse) {
                  traits.push(`支持反向查询：${propLabelById.get(p.inverse) ?? p.inverse}`)
                }
                return (
                  <div key={p.id} className="py-1.5">
                    <div className="flex flex-wrap items-baseline justify-between gap-2">
                      <span className="font-medium text-slate-900">
                        {cleanZhPropLabel(p.label)}
                      </span>
                      <span className="font-mono text-[11px] text-slate-500">pd:{p.id}</span>
                    </div>
                    {traits.length > 0 && (
                      <div className="mt-0.5 text-[11.5px] text-slate-600">
                        语义特征：{traits.join(' · ')}
                      </div>
                    )}
                  </div>
                )
              })}
            </div>
          </div>
        </InspectorFrame>
      )
    }

    // 2. 未选中节点/边：默认展示「概念与关系导览」+ 可切换「推理规则 (R1–R9)」
    if (!cls) {
      const domainSummary = Object.entries(TBOX_DOMAIN_META)
        .sort(([, a], [, b]) => a.order - b.order)
        .map(([rootId, meta]) => ({
          rootId,
          ...meta,
          count: ontology.classes.filter((c) => c.root === rootId).length,
        }))
        .filter((d) => d.count > 0)

      // 动态推理关系与核心跨域关系优先呈现，方便按业务脉络讲解
      const sortedRelations = [...groupedRelations].sort((a, b) => {
        if (a.dynamic !== b.dynamic) return a.dynamic ? -1 : 1
        return a.source.localeCompare(b.source)
      })

      return (
        <InspectorFrame
          headerLeft={
            <div className="flex items-center gap-2">
              <h2 className="text-xs font-semibold text-foreground">本体模型说明</h2>
              <div
                role="tablist"
                aria-label="本体说明视图"
                className="inline-flex items-center rounded border border-slate-200/90 bg-white p-0.5 text-[11px]"
              >
                <button
                  type="button"
                  role="tab"
                  aria-selected={tboxOverviewTab === 'guide'}
                  onClick={() => setTboxOverviewTab('guide')}
                  className={
                    tboxOverviewTab === 'guide'
                      ? 'cursor-pointer rounded-[3px] bg-slate-900 px-2 py-0.5 font-medium text-white'
                      : 'cursor-pointer rounded-[3px] px-2 py-0.5 text-slate-600 hover:bg-slate-100 hover:text-slate-900'
                  }
                >
                  领域与关系
                </button>
                <button
                  type="button"
                  role="tab"
                  aria-selected={tboxOverviewTab === 'rules'}
                  onClick={() => setTboxOverviewTab('rules')}
                  className={
                    tboxOverviewTab === 'rules'
                      ? 'cursor-pointer rounded-[3px] bg-slate-900 px-2 py-0.5 font-medium text-white'
                      : 'cursor-pointer rounded-[3px] px-2 py-0.5 text-slate-600 hover:bg-slate-100 hover:text-slate-900'
                  }
                >
                  推理规则 ({ontology.rules.length})
                </button>
              </div>
            </div>
          }
          headerRight={
            <span className="font-mono text-[11px] tabular-nums text-slate-500">
              5 域 · {ontology.class_count} 概念 · {ontology.total_object_property_count} 关系
            </span>
          }
        >
          {tboxOverviewTab === 'guide' ? (
            <div className="space-y-2.5">
              {/* 五大核心业务领域快捷聚焦 */}
              <div className="flex flex-wrap items-center gap-1.5">
                {domainSummary.map((d) => (
                  <button
                    key={d.rootId}
                    type="button"
                    title={`${d.zh}：${d.brief}（点击在画布中聚焦）`}
                    onClick={() => onSelect(d.rootId)}
                    className="inline-flex cursor-pointer items-center gap-1.5 rounded-md border border-slate-200/90 bg-slate-50/70 px-2 py-1 text-xs text-slate-800 transition-colors hover:border-blue-300 hover:bg-blue-50/60 hover:text-slate-950"
                  >
                    <span
                      className="h-2 w-2 shrink-0 rounded-full"
                      style={{ backgroundColor: d.dotColor }}
                    />
                    <span className="font-medium">{d.zh}</span>
                    <span className="font-mono text-[11px] text-slate-500">{d.count}</span>
                  </button>
                ))}
              </div>

              {/* 核心业务关系速览（点击即在画布高亮连线） */}
              <div className="divide-y divide-slate-100 rounded border border-slate-200/80 bg-white">
                {sortedRelations.map((rel) => {
                  const srcZh = classLabelById.get(rel.source) ?? rel.source
                  const tgtZh = classLabelById.get(rel.target) ?? rel.target
                  return (
                    <button
                      key={rel.edgeId}
                      type="button"
                      onClick={() => onSelect(`edge:${rel.edgeId}`)}
                      className="flex w-full cursor-pointer items-center justify-between gap-2 px-2.5 py-1.5 text-left text-xs transition-colors hover:bg-slate-50"
                    >
                      <div className="flex min-w-0 flex-wrap items-center gap-1.5">
                        <span className="font-medium text-slate-800">{srcZh}</span>
                        <span className={rel.dynamic ? 'text-blue-600' : 'text-slate-400'}>→</span>
                        <span
                          className={
                            rel.dynamic
                              ? 'font-semibold text-blue-700'
                              : 'font-medium text-slate-700'
                          }
                        >
                          {rel.zhTitle}
                        </span>
                        <span className={rel.dynamic ? 'text-blue-600' : 'text-slate-400'}>→</span>
                        <span className="font-medium text-slate-800">{tgtZh}</span>
                      </div>
                      <span
                        className={
                          rel.dynamic
                            ? 'shrink-0 text-[11px] font-medium text-blue-700'
                            : 'shrink-0 text-[11px] text-slate-500'
                        }
                      >
                        {rel.dynamic ? '动态推理' : '静态拓扑'}
                      </span>
                    </button>
                  )
                })}
              </div>
            </div>
          ) : (
            <div className="divide-y divide-slate-100">
              {ontology.rules.map((r) => (
                <div key={r.rule_id} className="py-2 first:pt-0.5 last:pb-0.5">
                  <div className="flex items-center gap-2 text-xs font-medium text-slate-900">
                    <span className="font-mono text-[11px] font-semibold text-slate-600">
                      {r.rule_id}
                    </span>
                    <span>{r.title}</span>
                  </div>
                  <p className="mt-0.5 text-xs leading-relaxed text-slate-600">{r.description}</p>
                </div>
              ))}
            </div>
          )}
        </InspectorFrame>
      )
    }

    // 3. 选中某个概念类：中文业务讲解为主，英文术语与 CIM 标准柔和退居次位
    const children = ontology.classes.filter((c) => c.parent === cls.id)
    const relatedGrouped = groupedRelations.filter(
      (g) => g.source === cls.id || g.target === cls.id,
    )
    const relatedDataProps = ontology.data_properties.filter((p) => p.domain === cls.id)
    const domainMeta = TBOX_DOMAIN_META[cls.root]
    const parentZh = cls.parent ? (classLabelById.get(cls.parent) ?? cls.parent) : null

    return (
      <InspectorFrame
        headerLeft={
          <>
            {domainMeta && (
              <span
                className="h-2 w-2 shrink-0 rounded-full"
                style={{ backgroundColor: domainMeta.dotColor }}
              />
            )}
            <h2 className="text-xs font-semibold text-foreground">{cls.label}</h2>
            <span className="text-[11.5px] text-slate-500">{domainMeta?.zh ?? cls.root}</span>
            <span className="font-mono text-[11px] text-slate-500">{cls.id}</span>
          </>
        }
        headerRight={<BackToSummaryButton label="返回导览" onClick={() => onSelect(null)} />}
      >
        <div className="space-y-2.5 text-xs">
          {/* 一句话业务定义 */}
          {cls.comment && (
            <p className="border-l-2 border-slate-300 bg-slate-50/70 py-1.5 pr-2 pl-2.5 text-xs leading-relaxed text-slate-700">
              {cls.comment}
            </p>
          )}

          {/* 分类层级（全中文可点击跳转） */}
          <div className="flex flex-wrap items-center gap-1.5 text-xs">
            <span className="text-slate-500">上级分类：</span>
            {cls.parent && parentZh ? (
              <button
                type="button"
                onClick={() => onSelect(cls.parent)}
                className="cursor-pointer rounded border border-slate-200 bg-white px-2 py-0.5 text-[11.5px] font-medium text-slate-800 hover:border-blue-300 hover:bg-blue-50 hover:text-blue-800"
              >
                {parentZh}
              </button>
            ) : (
              <span className="text-slate-600">五大核心根概念之一</span>
            )}
            {children.length > 0 && (
              <>
                <span className="ml-2 text-slate-500">下级细分：</span>
                {children.map((c) => (
                  <button
                    key={c.id}
                    type="button"
                    onClick={() => onSelect(c.id)}
                    className="cursor-pointer rounded border border-slate-200 bg-white px-2 py-0.5 text-[11.5px] font-medium text-slate-800 hover:border-blue-300 hover:bg-blue-50 hover:text-blue-800"
                  >
                    {c.label}
                  </button>
                ))}
              </>
            )}
          </div>

          {/* 关联业务关系（自然中文句子表达，支持点关系聚焦连线、点对端跳转概念） */}
          {relatedGrouped.length > 0 && (
            <div>
              <div className="mb-1 text-xs font-semibold text-foreground">
                关联业务关系 ({relatedGrouped.length})
              </div>
              <div className="divide-y divide-slate-100 rounded border border-slate-200/80 bg-white">
                {relatedGrouped.map((rel) => {
                  const srcZh = classLabelById.get(rel.source) ?? rel.source
                  const tgtZh = classLabelById.get(rel.target) ?? rel.target
                  const isSelf = rel.source === rel.target
                  const otherId = rel.source === cls.id ? rel.target : rel.source
                  const otherZh = classLabelById.get(otherId) ?? otherId
                  return (
                    <div
                      key={rel.edgeId}
                      className="flex flex-wrap items-center justify-between gap-2 px-2.5 py-1.5 text-xs hover:bg-slate-50/80"
                    >
                      <div className="flex min-w-0 flex-wrap items-center gap-1.5">
                        {rel.source === cls.id ? (
                          <span className="font-semibold text-slate-900">{srcZh}</span>
                        ) : (
                          <button
                            type="button"
                            onClick={() => onSelect(rel.source)}
                            className="cursor-pointer font-medium text-blue-700 hover:underline"
                          >
                            {srcZh}
                          </button>
                        )}
                        <span className={rel.dynamic ? 'text-blue-600' : 'text-slate-400'}>→</span>
                        <button
                          type="button"
                          onClick={() => onSelect(`edge:${rel.edgeId}`)}
                          title="点击在画布上聚焦此关系边"
                          className={
                            rel.dynamic
                              ? 'cursor-pointer font-semibold text-blue-700 hover:underline'
                              : 'cursor-pointer font-medium text-slate-800 hover:text-blue-700 hover:underline'
                          }
                        >
                          {rel.zhTitle}
                        </button>
                        <span className={rel.dynamic ? 'text-blue-600' : 'text-slate-400'}>→</span>
                        {isSelf || rel.target === cls.id ? (
                          <span className="font-semibold text-slate-900">{tgtZh}</span>
                        ) : (
                          <button
                            type="button"
                            onClick={() => onSelect(otherId)}
                            className="cursor-pointer font-medium text-blue-700 hover:underline"
                          >
                            {otherZh}
                          </button>
                        )}
                      </div>
                      <span
                        className={
                          rel.dynamic
                            ? 'shrink-0 text-[11px] font-medium text-blue-700'
                            : 'shrink-0 text-[11px] text-slate-500'
                        }
                      >
                        {rel.dynamic ? '动态推理' : '静态拓扑'}
                      </span>
                    </div>
                  )
                })}
              </div>
            </div>
          )}

          {/* 关键特征属性（中文名为主，悬停查看说明与英文字段名） */}
          {relatedDataProps.length > 0 && (
            <div>
              <div className="mb-1 text-xs font-semibold text-foreground">
                关键特征属性 ({relatedDataProps.length})
              </div>
              <div className="flex flex-wrap gap-1.5">
                {relatedDataProps.map((dp) => (
                  <span
                    key={dp.id}
                    title={dp.comment ? `${dp.id} (${dp.range})：${dp.comment}` : `${dp.id} (${dp.range})`}
                    className="inline-flex items-baseline gap-1 rounded border border-slate-200/90 bg-slate-50/75 px-2 py-0.5 text-[11.5px] text-slate-800"
                  >
                    <span className="font-medium">{dp.label}</span>
                    <span className="font-mono text-[10.5px] text-slate-500">{dp.id}</span>
                  </span>
                ))}
              </div>
            </div>
          )}

          {/* 国际标准参考（克制置于底部，不喧宾夺主） */}
          {cls.cim_mapping && (
            <div className="border-t border-slate-100 pt-1.5 text-[11px] text-slate-500">
              参考标准：{cls.cim_mapping}
            </div>
          )}
        </div>
      </InspectorFrame>
    )
  }

  // ---------------- ABox 视图 ----------------
  if (!topology) {
    return <InspectorSkeleton />
  }

  const nodeById = new Map(topology.nodes.map((n) => [n.id, n]))
  const selectedFeeder = selectedId
    ? topology.feeders.find((f) => f.feeder_id === selectedId)
    : undefined
  const selectedNode = selectedId ? nodeById.get(selectedId) : undefined

  // A. 选中馈线容器 (Feeder)
  if (selectedFeeder) {
    const ratePct = (selectedFeeder.load_rate * 100).toFixed(1)
    return (
      <InspectorFrame
        headerLeft={
          <>
            <h2 className="font-mono text-xs font-semibold text-foreground">
              {selectedFeeder.feeder_id}
            </h2>
            <span className="text-xs text-slate-500">{selectedFeeder.label}</span>
            <Badge
              variant={selectedFeeder.load_status === 'Overloaded' ? 'destructive' : 'outline'}
              className={
                selectedFeeder.load_status === 'HeavyLoad'
                  ? 'h-5 border-amber-300 bg-amber-50 font-mono text-[10.5px] tabular-nums text-amber-800'
                  : 'h-5 font-mono text-[10.5px] tabular-nums'
              }
            >
              {selectedFeeder.load_status} · {ratePct}%
            </Badge>
          </>
        }
        headerRight={<BackToSummaryButton label="返回摘要" onClick={() => onSelect(null)} />}
      >
        <div className="space-y-2 text-xs">
          <div className="grid grid-cols-3 gap-x-3 gap-y-2 border-b border-slate-100 pb-2">
            <AttrCell
              label="电压等级"
              value={
                selectedFeeder.voltage_level_kv !== null
                  ? `${selectedFeeder.voltage_level_kv} kV`
                  : '-'
              }
            />
            <AttrCell
              label="动态聚合负荷"
              value={`${Math.round(selectedFeeder.derived_load_kw)} / ${Math.round(selectedFeeder.rated_capacity_kw)} kW`}
              highlight={
                selectedFeeder.load_status === 'Overloaded'
                  ? 'danger'
                  : selectedFeeder.load_status === 'HeavyLoad'
                    ? 'warn'
                    : 'ok'
              }
            />
            <AttrCell label="当前供电户数" value={`${selectedFeeder.household_count} 户`} />
            <AttrCell
              label="90% 安全余量"
              value={`${Math.round(selectedFeeder.available_safety_margin_kw)} kW`}
              highlight={selectedFeeder.available_safety_margin_kw < 0 ? 'danger' : 'ok'}
            />
            <AttrCell label="负载率" value={`${ratePct}%`} />
            <AttrCell label="安全假设上限" value={`${Math.round(selectedFeeder.safety_limit_kw)} kW`} />
          </div>

          <div className="flex flex-wrap items-center gap-1.5 text-[11px]">
            <span className="text-slate-500">所属变电站：</span>
            {selectedFeeder.substation_id ? (
              <Badge
                variant="outline"
                className="cursor-pointer border-blue-200 bg-blue-50 font-mono text-[10px] text-blue-800 hover:bg-blue-100"
                onClick={() => onSelect(selectedFeeder.substation_id)}
              >
                {selectedFeeder.substation_id}
              </Badge>
            ) : (
              <span className="text-slate-500">-</span>
            )}
          </div>

          <div>
            <span className="text-[11px] text-slate-500">当前实际带电供电配变：</span>
            <div className="mt-1 flex flex-wrap gap-1.5">
              {selectedFeeder.supplied_transformers.length > 0 ? (
                selectedFeeder.supplied_transformers.map((tid) => (
                  <Badge
                    key={tid}
                    variant="outline"
                    className="cursor-pointer bg-white font-mono text-[10px] hover:border-blue-300 hover:bg-blue-50"
                    onClick={() => onSelect(tid)}
                  >
                    {tid}
                  </Badge>
                ))
              ) : (
                <span className="text-[11px] text-slate-500">无</span>
              )}
            </div>
          </div>
        </div>
      </InspectorFrame>
    )
  }

  // B. 选中变电站 (Substation)
  if (selectedNode && selectedNode.node_type === 'Substation') {
    return (
      <InspectorFrame
        headerLeft={
          <>
            <h2 className="font-mono text-xs font-semibold text-foreground">{selectedNode.id}</h2>
            <span className="text-xs text-slate-500">{selectedNode.label}</span>
            <Badge variant="outline" className="h-4.5 bg-white font-mono text-[10px]">
              Substation
            </Badge>
          </>
        }
        headerRight={<BackToSummaryButton label="返回摘要" onClick={() => onSelect(null)} />}
      >
        <div className="space-y-2 text-xs">
          <div className="grid grid-cols-3 gap-x-3 gap-y-2 border-b border-slate-100 pb-2">
            <AttrCell
              label="出线电压等级"
              value={
                selectedNode.voltage_level_kv !== null ? `${selectedNode.voltage_level_kv} kV` : '-'
              }
            />
            <AttrCell
              label="下辖馈线总负荷"
              value={`${Math.round(selectedNode.derived_load_kw ?? 0)} kW`}
            />
            <AttrCell
              label="下辖额定总容量"
              value={`${Math.round(selectedNode.rated_capacity_kw ?? 0)} kW`}
            />
            <AttrCell label="当前供电总户数" value={`${selectedNode.household_count ?? 0} 户`} />
            <AttrCell
              label="母线带电状态"
              value={selectedNode.is_energized ? '正常带电' : '失电'}
              highlight={selectedNode.is_energized ? 'ok' : 'danger'}
            />
            <AttrCell label="闭锁状态" value="未闭锁" />
          </div>

          <div className="flex flex-wrap items-center gap-1.5 text-[11px]">
            <span className="text-slate-500">包含母线 (hasBusbar)：</span>
            {selectedNode.busbars.map((bid) => (
              <Badge
                key={bid}
                variant="outline"
                className="cursor-pointer bg-white font-mono text-[10px] hover:border-blue-300 hover:bg-blue-50"
                onClick={() => onSelect(bid)}
              >
                {bid}
              </Badge>
            ))}
          </div>

          <div className="flex flex-wrap items-center gap-1.5 text-[11px]">
            <span className="text-slate-500">包含馈线 (hasFeeder)：</span>
            {selectedNode.feeders.map((fid) => (
              <Badge
                key={fid}
                variant="outline"
                className="cursor-pointer bg-white font-mono text-[10px] hover:border-blue-300 hover:bg-blue-50"
                onClick={() => onSelect(fid)}
              >
                {fid}
              </Badge>
            ))}
          </div>
        </div>
      </InspectorFrame>
    )
  }

  // C. 选中用户组 (OrdinaryCustomer / ImportantCustomer)
  if (selectedNode && CUSTOMER_TYPES.has(selectedNode.node_type)) {
    const isVip = selectedNode.is_important_customer
    const parentTr = selectedNode.served_by_transformer
      ? nodeById.get(selectedNode.served_by_transformer)
      : undefined
    return (
      <InspectorFrame
        headerLeft={
          <>
            <h2 className="font-mono text-xs font-semibold text-foreground">{selectedNode.id}</h2>
            <span className="text-xs text-slate-500">{selectedNode.label}</span>
            <Badge
              variant={isVip ? 'destructive' : 'outline'}
              className="h-4.5 font-mono text-[10px]"
            >
              {isVip ? 'ImportantCustomer · VIP' : 'OrdinaryCustomer'}
            </Badge>
          </>
        }
        headerRight={<BackToSummaryButton label="返回摘要" onClick={() => onSelect(null)} />}
      >
        <div className="space-y-2 text-xs">
          <div className="grid grid-cols-3 gap-x-3 gap-y-2 border-b border-slate-100 pb-2">
            <AttrCell label="用户户数" value={`${selectedNode.household_count ?? 0} 户`} />
            <AttrCell
              label="保电等级"
              value={
                selectedNode.priority_level === 1
                  ? '一级保电 (P1)'
                  : selectedNode.priority_level === 2
                    ? '二级保电 (P2)'
                    : `普通用户 (P${selectedNode.priority_level ?? 3})`
              }
              highlight={isVip ? 'vip' : undefined}
            />
            <AttrCell
              label="用户类别"
              value={selectedNode.customer_category ?? '-'}
              highlight={isVip ? 'vip' : undefined}
            />
            <AttrCell
              label="供电状态"
              value={selectedNode.is_affected_by_outage ? '停电受影响' : '正常供电'}
              highlight={selectedNode.is_affected_by_outage ? 'danger' : 'ok'}
            />
            <AttrCell
              label="上级台区电压"
              value={
                parentTr?.voltage_level_kv !== null && parentTr?.voltage_level_kv !== undefined
                  ? `${parentTr.voltage_level_kv}kV/0.4kV`
                  : '10kV/0.4kV'
              }
            />
            <AttrCell
              label="实际供电馈线"
              value={selectedNode.currently_supplied_by ?? '失电/无'}
              highlight={selectedNode.currently_supplied_by ? undefined : 'danger'}
            />
          </div>

          {selectedNode.critical_alert_level && (
            <Alert className="border-red-200 bg-red-50/80 py-1.5 text-red-900">
              <ShieldAlert className="h-3.5 w-3.5 text-red-600" />
              <AlertDescription className="text-[11px]">
                触发 {selectedNode.critical_alert_level}：重要保电用户停电，需优先恢复供电或接入应急发电车。
              </AlertDescription>
            </Alert>
          )}

          <div className="flex flex-wrap items-center gap-1.5 text-[11px]">
            <span className="text-slate-500">所属配变 (servedByTransformer)：</span>
            {selectedNode.served_by_transformer && (
              <Badge
                variant="outline"
                className="cursor-pointer bg-white font-mono text-[10px] hover:border-blue-300 hover:bg-blue-50"
                onClick={() => onSelect(selectedNode.served_by_transformer)}
              >
                {selectedNode.served_by_transformer}
              </Badge>
            )}
            {selectedNode.feeder_id && (
              <>
                <span className="ml-1 text-slate-500">静态馈线：</span>
                <Badge
                  variant="outline"
                  className="cursor-pointer bg-white font-mono text-[10px] hover:border-blue-300 hover:bg-blue-50"
                  onClick={() => onSelect(selectedNode.feeder_id)}
                >
                  {selectedNode.feeder_id}
                </Badge>
              </>
            )}
            {selectedNode.substation_id && (
              <>
                <span className="ml-1 text-slate-500">变电站：</span>
                <Badge
                  variant="outline"
                  className="cursor-pointer bg-white font-mono text-[10px] hover:border-blue-300 hover:bg-blue-50"
                  onClick={() => onSelect(selectedNode.substation_id)}
                >
                  {selectedNode.substation_id}
                </Badge>
              </>
            )}
          </div>
        </div>
      </InspectorFrame>
    )
  }

  // D. 选中检修工单 (MaintenanceOrder)
  if (selectedNode && selectedNode.node_type === 'MaintenanceOrder') {
    return (
      <InspectorFrame
        headerLeft={
          <>
            <h2 className="font-mono text-xs font-semibold text-foreground">{selectedNode.id}</h2>
            <Badge variant="outline" className="h-4.5 bg-white font-mono text-[10px]">
              MaintenanceOrder
            </Badge>
            {selectedNode.is_maintenance_locked ? (
              <Badge className="h-5 bg-grid-locked text-[10px] text-white">Active · 已闭锁</Badge>
            ) : (
              <Badge
                variant="outline"
                className="h-5 border-amber-300 bg-amber-50 text-[10px] text-amber-800"
              >
                {selectedNode.order_status} · 未闭锁
              </Badge>
            )}
          </>
        }
        headerRight={<BackToSummaryButton label="返回摘要" onClick={() => onSelect(null)} />}
      >
        <div className="space-y-2 text-xs">
          <div className="font-medium text-foreground">{selectedNode.label}</div>
          <div className="grid grid-cols-3 gap-x-3 gap-y-2 border-b border-slate-100 pb-2">
            <AttrCell
              label="工单状态"
              value={selectedNode.order_status ?? '-'}
              highlight={selectedNode.is_maintenance_locked ? 'locked' : 'warn'}
            />
            <AttrCell
              label="闭锁状态"
              value={selectedNode.is_maintenance_locked ? '已闭锁 (禁操作)' : '未闭锁 (计划态)'}
              highlight={selectedNode.is_maintenance_locked ? 'locked' : 'ok'}
            />
            <AttrCell label="计划检修窗口" value={selectedNode.scheduled_window || '-'} />
          </div>

          {selectedNode.work_description && (
            <div className="rounded-lg border border-slate-200/80 bg-slate-50/75 px-2.5 py-1.5 text-[11px] leading-relaxed text-slate-700">
              {selectedNode.work_description}
            </div>
          )}

          <div className="flex flex-wrap items-center gap-1.5 text-[11px]">
            <span className="text-slate-500">作用设备 (affectsEquipment)：</span>
            {selectedNode.affects_equipment && (
              <Badge
                variant="outline"
                className="cursor-pointer bg-white font-mono text-[10px] hover:border-blue-300 hover:bg-blue-50"
                onClick={() => onSelect(selectedNode.affects_equipment)}
              >
                {selectedNode.affects_equipment}
              </Badge>
            )}
          </div>
        </div>
      </InspectorFrame>
    )
  }

  // E. 选中一次导电设备或二次保护装置（支持完整属性展示 + What-if 开关变位与故障注入）
  if (selectedNode) {
    const isSwitch = SWITCH_TYPES.has(selectedNode.node_type)
    const isConducting = CONDUCTING_TYPES.has(selectedNode.node_type)
    const isSwitchOverridden =
      isSwitch &&
      selectedNode.is_closed !== null &&
      selectedNode.normal_closed !== null &&
      selectedNode.is_closed !== selectedNode.normal_closed
    const isTransferred =
      Boolean(selectedNode.feeder_id) &&
      Boolean(selectedNode.currently_supplied_by) &&
      selectedNode.feeder_id !== selectedNode.currently_supplied_by

    const lockText = selectedNode.is_maintenance_locked
      ? `Active 闭锁 (${selectedNode.locked_by_order})`
      : selectedNode.planned_order
        ? `未闭锁 (计划 ${selectedNode.planned_order})`
        : '未闭锁'

    const whatIfFooter = isConducting ? (
      <div className="flex flex-wrap items-center justify-between gap-2">
        {isSwitch ? (
          <label className="flex cursor-pointer items-center gap-2 select-none">
            <span className="text-xs font-medium text-slate-800">
              What-if 倒闸（当前{selectedNode.is_closed ? '闭合' : '断开'}）
            </span>
            <Switch
              size="sm"
              disabled={isSimulating}
              checked={Boolean(selectedNode.is_closed)}
              onCheckedChange={(checked) => onToggleSwitch(selectedNode.id, checked)}
            />
            {isSwitchOverridden && (
              <span className="font-mono text-[11px] font-medium text-amber-700">已偏离常态</span>
            )}
          </label>
        ) : (
          <span className="text-xs text-slate-600">What-if 故障注入沙箱</span>
        )}

        <Button
          size="sm"
          variant={selectedNode.is_faulted ? 'secondary' : 'destructive'}
          className="h-7 gap-1 rounded px-2.5 text-xs"
          disabled={isSimulating}
          onClick={() => onToggleFault(selectedNode.id, !selectedNode.is_faulted)}
        >
          <Flame className="h-3.5 w-3.5" />
          {selectedNode.is_faulted ? '清除故障' : '注入故障'}
        </Button>
      </div>
    ) : undefined

    return (
      <InspectorFrame
        headerLeft={
          <>
            <h2 className="font-mono text-xs font-semibold text-foreground">{selectedNode.id}</h2>
            <span className="text-xs text-slate-600">{selectedNode.label}</span>
            <span className="font-mono text-[11px] text-slate-500">{selectedNode.node_type}</span>
          </>
        }
        headerRight={<BackToSummaryButton label="返回摘要" onClick={() => onSelect(null)} />}
        footer={whatIfFooter}
      >
        <div className="space-y-2 text-xs">
          {/* 精简状态摘要行（语义圆点 + 纯文字，去高饱和实心徽章堆砌） */}
          <div className="flex flex-wrap items-center gap-x-3 gap-y-1 border-b border-slate-100 pb-1.5 text-[11.5px]">
            {selectedNode.is_energized !== null && (
              <span
                className={
                  selectedNode.is_energized
                    ? 'inline-flex items-center gap-1.5 font-medium text-emerald-700'
                    : 'inline-flex items-center gap-1.5 font-medium text-slate-600'
                }
              >
                <Power className="h-3 w-3" />
                {selectedNode.is_energized ? '带电' : '失电'}
              </span>
            )}
            {selectedNode.is_power_source && (
              <span className="font-medium text-emerald-700">电源根节点</span>
            )}
            {selectedNode.currently_supplied_by && (
              <button
                type="button"
                onClick={() => onSelect(selectedNode.currently_supplied_by)}
                className={
                  isTransferred
                    ? 'cursor-pointer font-mono font-medium text-blue-700 underline decoration-blue-300 underline-offset-3 hover:text-blue-800'
                    : 'cursor-pointer font-mono text-slate-700 underline decoration-slate-300 underline-offset-3 hover:text-blue-700'
                }
              >
                实际供电: {selectedNode.currently_supplied_by}
                {isTransferred ? ' (跨馈线转供)' : ''}
              </button>
            )}
            {selectedNode.is_maintenance_locked && (
              <button
                type="button"
                onClick={() => onSelect(selectedNode.locked_by_order)}
                className="inline-flex cursor-pointer items-center gap-1 font-medium text-violet-700 hover:underline"
              >
                <Lock className="h-3 w-3" />
                Active 闭锁 ({selectedNode.locked_by_order})
              </button>
            )}
            {!selectedNode.is_maintenance_locked && selectedNode.planned_order && (
              <button
                type="button"
                onClick={() => onSelect(selectedNode.planned_order)}
                className="cursor-pointer font-medium text-amber-800 hover:underline"
              >
                计划工单 {selectedNode.planned_order}
              </button>
            )}
            {selectedNode.has_vip_customer && (
              <span className="inline-flex items-center gap-1 font-medium text-rose-700">
                <ShieldAlert className="h-3 w-3" />
                重要保电: {selectedNode.vip_customers.join('、')}
              </span>
            )}
          </div>

          {/* 关键属性网格 */}
          {selectedNode.node_type === 'ProtectionDevice' ? (
            <div className="space-y-2">
              <div className="grid grid-cols-3 gap-x-3 gap-y-2 border-b border-slate-100 pb-2">
                <AttrCell
                  label="保护动作状态"
                  value={selectedNode.protection_tripped ? '已动作跳闸' : '未动作 (正常)'}
                  highlight={selectedNode.protection_tripped ? 'danger' : 'ok'}
                />
                <AttrCell label="保护对象" value={selectedNode.protects ?? '-'} />
                <AttrCell label="拓扑性质" value="二次保护设备" />
              </div>
              <div className="flex flex-wrap items-center gap-1.5 text-[11px]">
                {selectedNode.protects && (
                  <>
                    <span className="text-slate-500">保护开关：</span>
                    <Badge
                      variant="outline"
                      className="cursor-pointer bg-white font-mono text-[10px] hover:border-blue-300 hover:bg-blue-50"
                      onClick={() => onSelect(selectedNode.protects)}
                    >
                      {selectedNode.protects}
                    </Badge>
                  </>
                )}
                {selectedNode.feeder_id && (
                  <>
                    <span className="ml-1 text-slate-500">所属馈线：</span>
                    <Badge
                      variant="outline"
                      className="cursor-pointer bg-white font-mono text-[10px] hover:border-blue-300 hover:bg-blue-50"
                      onClick={() => onSelect(selectedNode.feeder_id)}
                    >
                      {selectedNode.feeder_id}
                    </Badge>
                  </>
                )}
              </div>
            </div>
          ) : (
            <div className="grid grid-cols-3 gap-x-3 gap-y-2 border-b border-slate-100 pb-2">
              <AttrCell
                label="电压等级"
                value={
                  selectedNode.voltage_level_kv !== null ? `${selectedNode.voltage_level_kv} kV` : '-'
                }
              />
              {selectedNode.node_type === 'DistributionTransformer' && (
                <>
                  <AttrCell
                    label="当前负荷 / 容量"
                    value={`${Math.round(selectedNode.current_load_kw ?? 0)} / ${Math.round(selectedNode.rated_capacity_kw ?? 0)} kW`}
                    highlight={selectedNode.load_status === 'Overloaded' ? 'danger' : undefined}
                  />
                  <AttrCell
                    label="负载率 / 状态"
                    value={`${((selectedNode.load_rate ?? 0) * 100).toFixed(1)}% (${selectedNode.load_status ?? '-'})`}
                    highlight={
                      selectedNode.load_status === 'Overloaded'
                        ? 'danger'
                        : selectedNode.load_status === 'HeavyLoad'
                          ? 'warn'
                          : 'ok'
                    }
                  />
                  <AttrCell
                    label="关联总户数"
                    value={`${selectedNode.household_count ?? 0} 户`}
                    highlight={selectedNode.has_vip_customer ? 'vip' : undefined}
                  />
                </>
              )}
              {selectedNode.node_type === 'LineSegment' && (
                <>
                  <AttrCell
                    label="区段聚合负荷"
                    value={`${Math.round(selectedNode.derived_load_kw ?? 0)} kW`}
                  />
                  <AttrCell
                    label="区段关联户数"
                    value={`${selectedNode.household_count ?? 0} 户`}
                    highlight={selectedNode.has_vip_customer ? 'vip' : undefined}
                  />
                </>
              )}
              {isSwitch && (
                <>
                  <AttrCell
                    label="当前开关状态"
                    value={selectedNode.is_closed ? '闭合 (Closed)' : '断开 (Open)'}
                    highlight={selectedNode.is_closed ? 'ok' : undefined}
                  />
                  <AttrCell
                    label="常态开关状态"
                    value={selectedNode.normal_closed ? '常态闭合' : '常态断开'}
                  />
                </>
              )}
              {selectedNode.node_type === 'Busbar' && (
                <AttrCell
                  label="电源属性"
                  value={selectedNode.is_power_source ? 'isPowerSource=true' : '非电源点'}
                  highlight={selectedNode.is_power_source ? 'ok' : undefined}
                />
              )}
              <AttrCell
                label="闭锁状态"
                value={lockText}
                highlight={
                  selectedNode.is_maintenance_locked
                    ? 'locked'
                    : selectedNode.planned_order
                      ? 'warn'
                      : undefined
                }
              />
              <AttrCell
                label="故障 / 隔离"
                value={
                  selectedNode.is_faulted
                    ? '故障中'
                    : selectedNode.is_isolated
                      ? '检修隔离中'
                      : '正常'
                }
                highlight={
                  selectedNode.is_faulted ? 'danger' : selectedNode.is_isolated ? 'warn' : 'ok'
                }
              />
            </div>
          )}

          {/* 归属与关联跳转行 */}
          <div className="flex flex-wrap items-center gap-1.5 text-[11px]">
            {selectedNode.substation_id && (
              <>
                <span className="text-slate-500">变电站：</span>
                <Badge
                  variant="outline"
                  className="cursor-pointer border-blue-200 bg-blue-50 font-mono text-[10px] text-blue-800 hover:bg-blue-100"
                  onClick={() => onSelect(selectedNode.substation_id)}
                >
                  {selectedNode.substation_id}
                </Badge>
              </>
            )}
            {selectedNode.feeder_id && (
              <>
                <span className="text-slate-500">静态馈线：</span>
                <Badge
                  variant="outline"
                  className="cursor-pointer bg-white font-mono text-[10px] hover:border-blue-300 hover:bg-blue-50"
                  onClick={() => onSelect(selectedNode.feeder_id)}
                >
                  {selectedNode.feeder_id}
                </Badge>
              </>
            )}
            {selectedNode.connects_feeders.length > 0 && (
              <>
                <span className="text-slate-500">跨接馈线：</span>
                {selectedNode.connects_feeders.map((fid) => (
                  <Badge
                    key={fid}
                    variant="outline"
                    className="cursor-pointer bg-white font-mono text-[10px] hover:border-blue-300 hover:bg-blue-50"
                    onClick={() => onSelect(fid)}
                  >
                    {fid}
                  </Badge>
                ))}
              </>
            )}
          </div>

          {/* 配变下属用户组快捷跳转 */}
          {selectedNode.served_customers.length > 0 && (
            <div className="flex flex-wrap items-center gap-1.5 text-[11px]">
              <span className="text-slate-500">供电用户组 (servesCustomer)：</span>
              {selectedNode.served_customers.map((cid) => {
                const cNode = nodeById.get(cid)
                const isVip = Boolean(cNode?.is_important_customer)
                return (
                  <Badge
                    key={cid}
                    variant={isVip ? 'destructive' : 'outline'}
                    className="cursor-pointer font-mono text-[10px]"
                    onClick={() => onSelect(cid)}
                  >
                    {isVip ? 'VIP · ' : ''}
                    {cid} ({cNode?.household_count ?? 0}户)
                  </Badge>
                )
              })}
            </div>
          )}

          {/* 配变本体过载边界说明 */}
          {selectedNode.relief_note && (
            <Alert className="border-amber-200 bg-amber-50/70 py-1.5 text-amber-900">
              <AlertTriangle className="h-3.5 w-3.5 text-amber-600" />
              <AlertDescription className="text-xs">{selectedNode.relief_note}</AlertDescription>
            </Alert>
          )}
        </div>
      </InspectorFrame>
    )
  }

  // F. 默认状态：本体实体概览 + 检修工单状态表
  const substations = topology.nodes.filter((n) => n.node_type === 'Substation')
  const vipCustomers = topology.nodes.filter((n) => n.node_type === 'ImportantCustomer')
  const ordinaryCustomers = topology.nodes.filter((n) => n.node_type === 'OrdinaryCustomer')
  const totalEntities = topology.nodes.length + topology.feeders.length
  const outageHouseholds = topology.outage.total_affected_households

  return (
    <InspectorFrame
      headerLeft={
        <div className="flex items-baseline gap-2">
          <h2 className="text-xs font-semibold text-foreground">本体实体与检修工单</h2>
          <span className="hidden text-[11.5px] text-slate-500 sm:inline">
            {totalEntities} 实体 · 点击画布查看详情
          </span>
        </div>
      }
      headerRight={
        <span
          className={
            outageHouseholds > 0
              ? 'font-mono text-xs font-semibold tabular-nums text-red-600'
              : 'font-mono text-xs tabular-nums text-slate-600'
          }
        >
          停电 {outageHouseholds} 户
        </span>
      }
    >
      <div className="space-y-2">
        <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-slate-600">
          <span className="inline-flex items-center gap-1.5">
            <span className="text-slate-500">变电站</span>
            {substations.map((s) => (
              <button
                key={s.id}
                type="button"
                onClick={() => onSelect(s.id)}
                className="cursor-pointer font-mono text-xs font-medium text-slate-800 underline decoration-slate-300 underline-offset-3 hover:text-blue-700 hover:decoration-blue-400"
              >
                {s.id}
              </button>
            ))}
          </span>
          <span className="text-slate-300">·</span>
          <span className="inline-flex items-center gap-1.5">
            <span className="text-slate-500">一级保电</span>
            {vipCustomers.map((v) => (
              <button
                key={v.id}
                type="button"
                onClick={() => onSelect(v.id)}
                className="cursor-pointer font-medium text-rose-700 underline decoration-rose-300 underline-offset-3 hover:text-rose-800"
              >
                {v.label}
              </button>
            ))}
          </span>
          <span className="text-slate-300">·</span>
          <span className="text-slate-600">普通用户 {ordinaryCustomers.length} 组</span>
        </div>

        <div className="overflow-hidden rounded border border-slate-200/85">
          <Table>
            <TableHeader>
              <TableRow className="bg-slate-50/75 hover:bg-slate-50/75">
                <TableHead className="h-7 px-2.5 text-[11.5px] font-medium text-slate-600">
                  工单号
                </TableHead>
                <TableHead className="h-7 px-2 text-[11.5px] font-medium text-slate-600">
                  设备
                </TableHead>
                <TableHead className="h-7 px-2 text-[11.5px] font-medium text-slate-600">
                  状态
                </TableHead>
                <TableHead className="h-7 px-2.5 text-[11.5px] font-medium text-slate-600">
                  说明
                </TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {topology.maintenance_orders.map((o) => {
                const desc = o.work_description || o.label
                return (
                  <TableRow
                    key={o.order_id}
                    title={desc}
                    className="cursor-pointer hover:bg-slate-50"
                    onClick={() => onSelect(o.order_id)}
                  >
                    <TableCell className="px-2.5 py-1.5 font-mono text-xs font-medium text-foreground">
                      {o.order_id}
                    </TableCell>
                    <TableCell className="px-2 py-1.5 font-mono text-xs">
                      <button
                        type="button"
                        className="cursor-pointer font-medium text-blue-700 hover:underline"
                        onClick={(e) => {
                          e.stopPropagation()
                          onSelect(o.target_equipment_id)
                        }}
                      >
                        {o.target_equipment_id}
                      </button>
                    </TableCell>
                    <TableCell className="px-2 py-1.5 font-mono text-[11.5px]">
                      {o.is_currently_locked ? (
                        <span className="inline-flex items-center gap-1.5 font-medium text-violet-700">
                          <span className="h-1.5 w-1.5 rounded-full bg-violet-600" />
                          Active 闭锁
                        </span>
                      ) : (
                        <span className="inline-flex items-center gap-1.5 text-amber-800">
                          <span className="h-1.5 w-1.5 rounded-full bg-amber-500" />
                          {o.order_status} 未闭锁
                        </span>
                      )}
                    </TableCell>
                    <TableCell className="max-w-[220px] truncate px-2.5 py-1.5 text-xs text-slate-600">
                      {desc}
                    </TableCell>
                  </TableRow>
                )
              })}
            </TableBody>
          </Table>
        </div>
      </div>
    </InspectorFrame>
  )
}
