import { useEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import cytoscape, { type Core } from 'cytoscape'
import { Maximize2, RotateCcw, X, ZoomIn, ZoomOut } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Skeleton } from '@/components/ui/skeleton'
import { Switch } from '@/components/ui/switch'
import { buildABoxElements } from '@/lib/layout-abox'
import {
  buildTBoxElements,
  cleanZhPropLabel,
  groupTBoxObjectProperties,
  parseSelectedTBoxEdgeId,
  TBOX_DOMAIN_META,
  type TBoxRelationMode,
} from '@/lib/layout-tbox'
import type {
  FeederSummaryOut,
  GraphHighlightOut,
  OntologyResponse,
  TopologyNodeOut,
  TopologyResponse,
} from '@/types/api'
import { ABOX_STYLESHEET } from './aboxStyles'
import { TBOX_STYLESHEET } from './tboxStyles'

export type ViewMode = 'abox' | 'tbox'

interface GridCanvasProps {
  viewMode: ViewMode
  topology: TopologyResponse | null
  ontology: OntologyResponse | null
  highlight: GraphHighlightOut | null
  selectedId: string | null
  focusedEntities: string[]
  onSelect: (id: string | null) => void
}

interface HoverCardState {
  kind: 'abox-node' | 'tbox-class' | 'tbox-edge'
  id: string
  propIds?: string[]
  left: number
  top: number
}

interface TooltipRow {
  label: string
  value: string
  emphasis?: 'danger' | 'warn' | 'vip' | 'locked' | 'ok' | 'info'
}

interface HoverSummary {
  title: string
  subtitle: string
  typeLabel: string
  description?: string
  rows: TooltipRow[]
  footer?: string
}

const FIT_PADDING = 30

const TYPE_ZH: Record<string, string> = {
  Substation: '变电站',
  Busbar: '10kV 母线',
  Feeder: '10kV 馈线',
  CircuitBreaker: '出线断路器',
  SectionSwitch: '分段开关',
  TieSwitch: '联络开关',
  LineSegment: '10kV 线路段',
  DistributionTransformer: '配电变压器',
  OrdinaryCustomer: '普通用户组',
  ImportantCustomer: '重要保电用户 (VIP)',
  ProtectionDevice: '继电保护装置',
  MaintenanceOrder: '检修工单',
}

function LegendItem({ icon, label }: { icon: ReactNode; label: string }) {
  return (
    <span className="inline-flex items-center gap-1 text-[11.5px] whitespace-nowrap text-slate-600">
      {icon}
      <span>{label}</span>
    </span>
  )
}

function SchematicSkeleton() {
  return (
    <div
      className="pointer-events-none absolute inset-0 flex flex-col justify-center gap-3 px-4 py-3 sm:gap-5 sm:px-8 sm:py-6"
      aria-label="正在加载图谱"
    >
      {[0, 1, 2].map((row) => (
        <div
          key={row}
          className="flex items-center gap-3 rounded-md border border-slate-200/70 bg-white/80 px-3.5 py-2.5 sm:gap-4 sm:px-5 sm:py-3.5"
        >
          <Skeleton className="h-7 w-18 shrink-0 rounded sm:h-9 sm:w-24" />
          <div className="h-px w-4 bg-slate-200 sm:w-6" />
          <Skeleton className="h-6 w-6 shrink-0 rounded-xs sm:h-7 sm:w-7" />
          <div className="h-px flex-1 bg-slate-200" />
          <Skeleton className="h-5 w-12 shrink-0 rounded sm:h-6 sm:w-16" />
          <div className="h-px flex-1 bg-slate-200" />
          <Skeleton className="h-6 w-6 shrink-0 rotate-45 rounded-xs sm:h-7 sm:w-7" />
          <div className="h-px flex-1 bg-slate-200" />
          <Skeleton className="h-6 w-6 shrink-0 rounded-full sm:h-8 sm:w-8" />
        </div>
      ))}
    </div>
  )
}

function buildABoxHoverSummary(id: string, topology: TopologyResponse | null): HoverSummary | null {
  if (!topology) return null

  const feeder: FeederSummaryOut | undefined = topology.feeders.find((f) => f.feeder_id === id)
  if (feeder) {
    return {
      title: feeder.feeder_id,
      subtitle: feeder.label,
      typeLabel: TYPE_ZH.Feeder,
      rows: [
        { label: '所属变电站', value: feeder.substation_id || '-' },
        {
          label: '电压等级',
          value: feeder.voltage_level_kv !== null ? `${feeder.voltage_level_kv} kV` : '-',
        },
        {
          label: '动态负荷/容量',
          value: `${Math.round(feeder.derived_load_kw)} / ${Math.round(feeder.rated_capacity_kw)} kW (${(feeder.load_rate * 100).toFixed(1)}%)`,
          emphasis:
            feeder.load_status === 'Overloaded'
              ? 'danger'
              : feeder.load_status === 'HeavyLoad'
                ? 'warn'
                : 'ok',
        },
        { label: '当前供电户数', value: `${feeder.household_count} 户` },
        { label: '90%安全余量', value: `${Math.round(feeder.available_safety_margin_kw)} kW` },
      ],
      footer: '点击在下方详情台查看完整属性',
    }
  }

  const node: TopologyNodeOut | undefined = topology.nodes.find((n) => n.id === id)
  if (!node) return null

  const rows: TooltipRow[] = []
  if (node.voltage_level_kv !== null) {
    rows.push({ label: '电压等级', value: `${node.voltage_level_kv} kV` })
  }
  if (node.node_type === 'Substation') {
    if (node.derived_load_kw !== null) {
      rows.push({
        label: '下辖总负荷',
        value: `${Math.round(node.derived_load_kw)} / ${Math.round(node.rated_capacity_kw ?? 0)} kW`,
      })
    }
    if (node.household_count !== null) {
      rows.push({ label: '供电总户数', value: `${node.household_count} 户` })
    }
    rows.push({
      label: '包含母线/馈线',
      value: `${node.busbars.join(', ')} · ${node.feeders.join(', ')}`,
    })
  } else if (node.node_type === 'OrdinaryCustomer' || node.node_type === 'ImportantCustomer') {
    rows.push({
      label: '用户类别',
      value: node.customer_category ?? (node.is_important_customer ? '重要保电用户' : '普通用户'),
      emphasis: node.is_important_customer ? 'vip' : undefined,
    })
    rows.push({
      label: '户数 / 等级',
      value: `${node.household_count ?? 0} 户 · ${node.priority_level === 1 ? '一级保电' : `P${node.priority_level ?? 3}`}`,
    })
    rows.push({ label: '所属配变', value: node.served_by_transformer ?? '-' })
    rows.push({
      label: '供电状态',
      value: node.is_affected_by_outage
        ? node.critical_alert_level || '受停电影响'
        : `正常供电 (${node.currently_supplied_by ?? '-'})`,
      emphasis: node.is_affected_by_outage ? 'danger' : 'ok',
    })
  } else if (node.node_type === 'MaintenanceOrder') {
    rows.push({
      label: '工单状态',
      value: node.is_maintenance_locked
        ? `${node.order_status} · 已闭锁`
        : `${node.order_status} · 未闭锁`,
      emphasis: node.is_maintenance_locked ? 'locked' : 'warn',
    })
    rows.push({ label: '作用设备', value: node.affects_equipment ?? '-' })
    if (node.scheduled_window) {
      rows.push({ label: '检修窗口', value: node.scheduled_window })
    }
  } else if (node.node_type === 'ProtectionDevice') {
    rows.push({ label: '保护对象', value: node.protects ?? '-' })
    rows.push({
      label: '动作状态',
      value: node.protection_tripped ? '已动作跳闸' : '正常监测',
      emphasis: node.protection_tripped ? 'danger' : 'ok',
    })
  } else {
    if (node.is_energized !== null) {
      rows.push({
        label: '带电 / 供电',
        value: node.is_energized
          ? `带电${node.currently_supplied_by ? ` (${node.currently_supplied_by})` : ''}`
          : '失电',
        emphasis: node.is_energized ? 'ok' : 'danger',
      })
    }
    if (node.is_closed !== null) {
      rows.push({
        label: '开关状态',
        value: `当前${node.is_closed ? '闭合' : '断开'} / ${node.normal_closed ? '常闭' : '常开'}`,
      })
    }
    if (node.current_load_kw !== null && node.rated_capacity_kw !== null) {
      rows.push({
        label: '负荷 / 容量',
        value: `${Math.round(node.current_load_kw)} / ${Math.round(node.rated_capacity_kw)} kW (${((node.load_rate ?? 0) * 100).toFixed(1)}%)`,
        emphasis:
          node.load_status === 'Overloaded'
            ? 'danger'
            : node.load_status === 'HeavyLoad'
              ? 'warn'
              : 'ok',
      })
    } else if (node.derived_load_kw !== null) {
      rows.push({ label: '区段聚合负荷', value: `${Math.round(node.derived_load_kw)} kW` })
    }
    if (node.household_count !== null) {
      rows.push({
        label: '关联户数',
        value: `${node.household_count} 户${node.has_vip_customer ? ' (含VIP)' : ''}`,
        emphasis: node.has_vip_customer ? 'vip' : undefined,
      })
    }
    rows.push({
      label: '闭锁状态',
      value: node.is_maintenance_locked
        ? `Active 闭锁 (${node.locked_by_order})`
        : node.planned_order
          ? `计划工单 (${node.planned_order})`
          : '未闭锁',
      emphasis: node.is_maintenance_locked ? 'locked' : node.planned_order ? 'warn' : undefined,
    })
  }

  return {
    title: node.id,
    subtitle: node.label,
    typeLabel: TYPE_ZH[node.node_type] ?? node.node_type,
    rows,
    footer: '点击节点在下方详情台查看与操控',
  }
}

function buildTBoxHoverSummary(
  card: HoverCardState,
  ontology: OntologyResponse | null,
): HoverSummary | null {
  if (!ontology) return null

  const classLabelById = new Map(ontology.classes.map((c) => [c.id, c.label]))
  const propLabelById = new Map(
    ontology.object_properties.map((p) => [p.id, cleanZhPropLabel(p.label)]),
  )

  if (card.kind === 'tbox-class') {
    const cls = ontology.classes.find((c) => c.id === card.id)
    if (!cls) return null
    const objCount = ontology.object_properties.filter(
      (p) => p.source === cls.id || p.target === cls.id,
    ).length
    const dataCount = ontology.data_properties.filter((p) => p.domain === cls.id).length
    const domainZh = TBOX_DOMAIN_META[cls.root]?.zh ?? cls.root
    const parentZh = cls.parent ? (classLabelById.get(cls.parent) ?? cls.parent) : '五大核心根概念之一'

    return {
      title: cls.label,
      subtitle: cls.id,
      typeLabel: domainZh,
      description: cls.comment || undefined,
      rows: [
        { label: '上级分类', value: parentZh },
        { label: '关联业务关系', value: `${objCount} 条` },
        { label: '关键特征属性', value: `${dataCount} 项` },
      ],
      footer: '点击聚焦关联关系，并在下方查看详细说明',
    }
  }

  if (card.kind === 'tbox-edge' && card.propIds && card.propIds.length > 0) {
    const props = ontology.object_properties.filter((p) => card.propIds!.includes(p.id))
    if (props.length === 0) return null
    const first = props[0]
    const srcZh = classLabelById.get(first.source) ?? first.source
    const tgtZh = classLabelById.get(first.target) ?? first.target
    const uniqueTitles = Array.from(new Set(props.map((p) => cleanZhPropLabel(p.label))))

    const rows: TooltipRow[] = [
      {
        label: '关系类型',
        value: first.dynamic ? '动态推理（随开关/故障实时更新）' : '静态拓扑（电网固有连接与归属）',
        emphasis: first.dynamic ? 'info' : undefined,
      },
    ]
    for (const p of props) {
      const traits = [
        p.symmetric ? '双向互通' : '',
        p.transitive ? '支持多跳传递' : '',
        p.inverse ? `可反查:${propLabelById.get(p.inverse) ?? p.inverse}` : '',
      ]
        .filter(Boolean)
        .join(' · ')
      rows.push({
        label: cleanZhPropLabel(p.label),
        value: traits ? `${traits} (${p.id})` : p.id,
      })
    }
    return {
      title: uniqueTitles.join(' / '),
      subtitle: `${srcZh} → ${tgtZh}`,
      typeLabel: first.dynamic ? '动态推理关系' : '静态拓扑关系',
      rows,
      footer: '点击选中该关系，在下方查看完整业务说明',
    }
  }

  return null
}

export function GridCanvas({
  viewMode,
  topology,
  ontology,
  highlight,
  selectedId,
  focusedEntities,
  onSelect,
}: GridCanvasProps) {
  const containerRef = useRef<HTMLDivElement | null>(null)
  const cyRef = useRef<Core | null>(null)
  const onSelectRef = useRef(onSelect)
  const viewportByModeRef = useRef<
    Record<ViewMode, { zoom: number; pan: { x: number; y: number } } | null>
  >({ abox: null, tbox: null })
  const draggedPositionsRef = useRef<Record<ViewMode, Map<string, { x: number; y: number }>>>({
    abox: new Map(),
    tbox: new Map(),
  })
  const hasFittedModeRef = useRef<Record<ViewMode, boolean>>({ abox: false, tbox: false })
  const fitBaselineZoomRef = useRef<Record<ViewMode, number>>({ abox: 1, tbox: 1 })
  const isProgrammaticViewportRef = useRef(false)

  useEffect(() => {
    onSelectRef.current = onSelect
  }, [onSelect])

  const [showProtections, setShowProtections] = useState(true)
  const [showCustomers, setShowCustomers] = useState(true)
  const [showMaintenanceOrders, setShowMaintenanceOrders] = useState(true)
  const [tboxRelationMode, setTboxRelationMode] = useState<TBoxRelationMode>('all')
  const [showEnglishTerms, setShowEnglishTerms] = useState(false)
  const [hoverCard, setHoverCard] = useState<HoverCardState | null>(null)
  const [zoomPct, setZoomPct] = useState<number>(100)
  const [hasModifiedByMode, setHasModifiedByMode] = useState<Record<ViewMode, boolean>>({
    abox: false,
    tbox: false,
  })
  const hasModifiedByModeRef = useRef<Record<ViewMode, boolean>>({
    abox: false,
    tbox: false,
  })

  useEffect(() => {
    hasModifiedByModeRef.current = hasModifiedByMode
  }, [hasModifiedByMode])

  const tboxSelectedId = viewMode === 'tbox' ? selectedId : null
  const effectiveTBoxRelationMode: TBoxRelationMode =
    parseSelectedTBoxEdgeId(tboxSelectedId) !== null && tboxRelationMode === 'hierarchy'
      ? 'all'
      : tboxRelationMode

  const elements = useMemo(() => {
    if (viewMode === 'abox') {
      if (!topology) return []
      return buildABoxElements(topology, {
        showProtections,
        showCustomers,
        showMaintenanceOrders,
        highlight,
        focusedEntities,
      })
    }
    if (!ontology) return []
    return buildTBoxElements(ontology, {
      relationMode: effectiveTBoxRelationMode,
      showEnglishTerms,
      selectedId: tboxSelectedId,
      focusedEntities,
    })
  }, [
    viewMode,
    topology,
    ontology,
    showProtections,
    showCustomers,
    showMaintenanceOrders,
    effectiveTBoxRelationMode,
    showEnglishTerms,
    highlight,
    tboxSelectedId,
    focusedEntities,
  ])

  useEffect(() => {
    const el = containerRef.current
    if (!el) return

    const cy = cytoscape({
      container: el,
      elements: [],
      style: viewMode === 'abox' ? ABOX_STYLESHEET : TBOX_STYLESHEET,
      minZoom: 0.25,
      maxZoom: 2.4,
    })

    const hasFittedMap = hasFittedModeRef.current
    const viewportMap = viewportByModeRef.current

    const computeCardPos = (pos: { x: number; y: number }) => {
      const rect = el.getBoundingClientRect()
      const cardW = 276
      const cardH = 196
      const left =
        pos.x + 16 + cardW > rect.width ? Math.max(8, pos.x - cardW - 14) : pos.x + 16
      const top =
        pos.y + 12 + cardH > rect.height
          ? Math.max(8, rect.height - cardH - 10)
          : Math.max(8, pos.y + 12)
      return { left, top }
    }

    const saveViewport = () => {
      const baseZoom = fitBaselineZoomRef.current[viewMode] || 1
      setZoomPct(Math.round((cy.zoom() / baseZoom) * 100))
      if (hasFittedMap[viewMode]) {
        viewportMap[viewMode] = {
          zoom: cy.zoom(),
          pan: { ...cy.pan() },
        }
      }
    }

    cy.on('tap', 'node', (evt) => {
      const id = evt.target.id()
      if (id.startsWith('domain_')) return
      setHoverCard(null)
      onSelectRef.current(id)
    })
    cy.on('tap', 'edge.tbox-objprop', (evt) => {
      const edgeId = evt.target.id()
      if (edgeId) {
        setHoverCard(null)
        onSelectRef.current(`edge:${edgeId}`)
      }
    })
    cy.on('tap', (evt) => {
      if (evt.target === cy) {
        setHoverCard(null)
        onSelectRef.current(null)
      }
    })
    cy.on('mouseover', 'node', (evt) => {
      const id = evt.target.id()
      if (id.startsWith('domain_')) return
      if (viewMode === 'tbox') {
        evt.target.connectedEdges('.tbox-objprop').addClass('tbox-objprop-hover')
      }
      const { left, top } = computeCardPos(evt.renderedPosition)
      setHoverCard({
        kind: viewMode === 'abox' ? 'abox-node' : 'tbox-class',
        id,
        left,
        top,
      })
    })
    cy.on('mouseout', 'node', (evt) => {
      if (viewMode === 'tbox') {
        evt.target.connectedEdges('.tbox-objprop').removeClass('tbox-objprop-hover')
      }
      setHoverCard(null)
    })
    cy.on('mouseover', 'edge.tbox-objprop', (evt) => {
      if (viewMode !== 'tbox') return
      const edge = evt.target
      edge.addClass('tbox-objprop-hover')
      const propIds = (edge.data('prop_ids') as string[] | undefined) ?? []
      const { left, top } = computeCardPos(evt.renderedPosition)
      setHoverCard({
        kind: 'tbox-edge',
        id: edge.id(),
        propIds,
        left,
        top,
      })
    })
    cy.on('mouseout', 'edge.tbox-objprop', (evt) => {
      evt.target.removeClass('tbox-objprop-hover')
      setHoverCard(null)
    })
    cy.on('pan zoom', () => {
      setHoverCard(null)
      saveViewport()
      if (hasFittedMap[viewMode] && !isProgrammaticViewportRef.current) {
        setHasModifiedByMode((prev) => (prev[viewMode] ? prev : { ...prev, [viewMode]: true }))
      }
    })
    cy.on('dragfree', 'node', (evt) => {
      const target = evt.target
      const draggedMap = draggedPositionsRef.current[viewMode]
      if (target.isParent()) {
        target
          .descendants()
          .not(':parent')
          .forEach((child: cytoscape.NodeSingular) => {
            draggedMap.set(child.id(), { ...child.position() })
          })
      } else {
        draggedMap.set(target.id(), { ...target.position() })
      }
      setHasModifiedByMode((prev) => (prev[viewMode] ? prev : { ...prev, [viewMode]: true }))
    })

    cyRef.current = cy

    let resizeFitTimer: number | null = null
    const ro = new ResizeObserver(() => {
      cy.resize()
      if (!hasFittedMap[viewMode] || hasModifiedByModeRef.current[viewMode]) return
      if (resizeFitTimer !== null) {
        window.clearTimeout(resizeFitTimer)
      }
      resizeFitTimer = window.setTimeout(() => {
        if (cy.destroyed() || cy.elements().length === 0 || hasModifiedByModeRef.current[viewMode]) {
          return
        }
        isProgrammaticViewportRef.current = true
        cy.fit(cy.elements(), FIT_PADDING)
        fitBaselineZoomRef.current[viewMode] = cy.zoom() || 1
        setZoomPct(100)
        viewportMap[viewMode] = {
          zoom: cy.zoom(),
          pan: { ...cy.pan() },
        }
        isProgrammaticViewportRef.current = false
      }, 60)
    })
    ro.observe(el)

    return () => {
      if (resizeFitTimer !== null) {
        window.clearTimeout(resizeFitTimer)
      }
      saveViewport()
      ro.disconnect()
      cy.destroy()
      cyRef.current = null
      hasFittedMap[viewMode] = false
    }
  }, [viewMode])

  useEffect(() => {
    const cy = cyRef.current
    if (!cy || elements.length === 0) return

    const draggedMap = draggedPositionsRef.current[viewMode]
    const nextNodes: typeof elements = []
    const nextEdges: typeof elements = []
    const nextNodeIds = new Set<string>()
    const nextEdgeIds = new Set<string>()

    for (const item of elements) {
      const id = item.data?.id
      if (!id) continue
      if (item.data?.source !== undefined && item.data?.target !== undefined) {
        nextEdges.push(item)
        nextEdgeIds.add(String(id))
      } else {
        nextNodes.push(item)
        nextNodeIds.add(String(id))
      }
    }

    cy.batch(() => {
      cy.edges().forEach((edge) => {
        if (!nextEdgeIds.has(edge.id())) edge.remove()
      })
      cy.nodes()
        .not(':parent')
        .forEach((node) => {
          if (!nextNodeIds.has(node.id())) node.remove()
        })
      cy.nodes(':parent').forEach((node) => {
        if (!nextNodeIds.has(node.id())) node.remove()
      })

      for (const item of nextNodes) {
        const id = String(item.data.id)
        const existing = cy.getElementById(id)
        const cls = typeof item.classes === 'string' ? item.classes : ''
        if (existing.length > 0 && existing.isNode()) {
          existing.data(item.data)
          existing.classes(cls)
          if (item.position && !existing.isParent() && !draggedMap.has(id)) {
            existing.position(item.position)
          }
        } else {
          const savedPos = draggedMap.get(id)
          cy.add(savedPos ? { ...item, position: savedPos } : item)
        }
      }

      for (const item of nextEdges) {
        const id = String(item.data.id)
        const existing = cy.getElementById(id)
        const cls = typeof item.classes === 'string' ? item.classes : ''
        if (
          existing.length > 0 &&
          existing.isEdge() &&
          existing.data('source') === item.data.source &&
          existing.data('target') === item.data.target
        ) {
          existing.data(item.data)
          existing.classes(cls)
        } else {
          if (existing.length > 0) existing.remove()
          cy.add(item)
        }
      }
    })

    if (!hasFittedModeRef.current[viewMode]) {
      const savedViewport = viewportByModeRef.current[viewMode]
      isProgrammaticViewportRef.current = true
      if (savedViewport) {
        cy.viewport(savedViewport)
      } else {
        cy.fit(cy.elements(), FIT_PADDING)
        fitBaselineZoomRef.current[viewMode] = cy.zoom() || 1
      }
      const baseZoom = fitBaselineZoomRef.current[viewMode] || 1
      setZoomPct(Math.round((cy.zoom() / baseZoom) * 100))
      hasFittedModeRef.current[viewMode] = true
      isProgrammaticViewportRef.current = false
    }
  }, [elements, viewMode])

  useEffect(() => {
    const cy = cyRef.current
    if (!cy) return
    cy.batch(() => {
      cy.$(':selected').unselect()
      if (selectedId) {
        const edgeId = parseSelectedTBoxEdgeId(selectedId)
        const target = cy.getElementById(edgeId ?? selectedId)
        if (target.length > 0) target.select()
      }
    })
  }, [selectedId, viewMode, elements])

  const handleZoom = (factor: number) => {
    const cy = cyRef.current
    if (!cy) return
    cy.zoom({
      level: Math.max(0.25, Math.min(2.4, cy.zoom() * factor)),
      renderedPosition: { x: cy.width() / 2, y: cy.height() / 2 },
    })
  }

  const handleFit = () => {
    const cy = cyRef.current
    if (!cy) return
    isProgrammaticViewportRef.current = true
    cy.fit(undefined, FIT_PADDING)
    fitBaselineZoomRef.current[viewMode] = cy.zoom() || 1
    setZoomPct(100)
    viewportByModeRef.current[viewMode] = {
      zoom: cy.zoom(),
      pan: { ...cy.pan() },
    }
    isProgrammaticViewportRef.current = false
  }

  const handleResetPositions = () => {
    const cy = cyRef.current
    if (!cy) return
    draggedPositionsRef.current[viewMode].clear()
    viewportByModeRef.current[viewMode] = null
    setHoverCard(null)
    cy.batch(() => {
      for (const item of elements) {
        const id = item.data?.id
        if (!id || !item.position) continue
        const node = cy.getElementById(String(id))
        if (node.length > 0 && node.isNode() && !node.isParent()) {
          node.position(item.position)
        }
      }
    })
    isProgrammaticViewportRef.current = true
    cy.resize()
    cy.reset()
    cy.fit(cy.elements(), FIT_PADDING)
    fitBaselineZoomRef.current[viewMode] = cy.zoom() || 1
    setZoomPct(100)
    viewportByModeRef.current[viewMode] = {
      zoom: cy.zoom(),
      pan: { ...cy.pan() },
    }
    isProgrammaticViewportRef.current = false
    setHasModifiedByMode((prev) => (prev[viewMode] ? { ...prev, [viewMode]: false } : prev))
  }

  const totalEntityCount = topology ? topology.nodes.length + topology.feeders.length : 0
  const hoverSummary = hoverCard
    ? hoverCard.kind === 'abox-node'
      ? buildABoxHoverSummary(hoverCard.id, topology)
      : buildTBoxHoverSummary(hoverCard, ontology)
    : null

  const selectedBadgeText = useMemo(() => {
    if (!selectedId) return null
    if (viewMode !== 'tbox' || !ontology) return selectedId
    const edgeId = parseSelectedTBoxEdgeId(selectedId)
    if (edgeId) {
      const rel = groupTBoxObjectProperties(ontology).find((g) => g.edgeId === edgeId)
      return rel ? `关系 · ${rel.zhTitle}` : edgeId
    }
    const cls = ontology.classes.find((c) => c.id === selectedId)
    return cls ? cls.label : selectedId
  }, [selectedId, viewMode, ontology])

  return (
    <div className="panel-surface flex h-full flex-col overflow-hidden rounded-md">
      {/* 单层平铺工程工具条：左侧无边框矢量图例 · 右侧图层开关与缩放 */}
      <div className="flex flex-wrap items-center justify-between gap-x-3 gap-y-1.5 border-b border-border bg-slate-50/70 px-3 py-1.5">
        <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
          {viewMode === 'abox' ? (
            <>
              <LegendItem
                label="变电站"
                icon={
                  <svg viewBox="0 0 12 12" className="h-2.5 w-2.5 shrink-0" aria-hidden="true">
                    <rect
                      x="1.5"
                      y="2.2"
                      width="9"
                      height="7.6"
                      rx="1.5"
                      fill="#eff6ff"
                      stroke="#1d4ed8"
                      strokeWidth="1.6"
                    />
                  </svg>
                }
              />
              <LegendItem
                label="带电"
                icon={
                  <svg viewBox="0 0 12 12" className="h-2.5 w-2.5 shrink-0" aria-hidden="true">
                    <circle cx="6" cy="6" r="3.8" fill="#059669" />
                  </svg>
                }
              />
              <LegendItem
                label="失电"
                icon={
                  <svg viewBox="0 0 12 12" className="h-2.5 w-2.5 shrink-0" aria-hidden="true">
                    <circle
                      cx="6"
                      cy="6"
                      r="3.8"
                      fill="none"
                      stroke="#64748b"
                      strokeWidth="1.5"
                      strokeDasharray="2.2 1.6"
                    />
                  </svg>
                }
              />
              <LegendItem
                label="用户"
                icon={
                  <svg viewBox="0 0 12 12" className="h-2.5 w-2.5 shrink-0" aria-hidden="true">
                    <rect
                      x="1.8"
                      y="2.5"
                      width="8.4"
                      height="7"
                      rx="1.5"
                      fill="#f0f9ff"
                      stroke="#0284c7"
                      strokeWidth="1.5"
                    />
                  </svg>
                }
              />
              <LegendItem
                label="VIP"
                icon={
                  <svg viewBox="0 0 12 12" className="h-2.5 w-2.5 shrink-0" aria-hidden="true">
                    <rect
                      x="1.6"
                      y="2.3"
                      width="8.8"
                      height="7.4"
                      rx="1.5"
                      fill="#fff1f2"
                      stroke="#e11d48"
                      strokeWidth="1.8"
                    />
                  </svg>
                }
              />
              <LegendItem
                label="重载"
                icon={
                  <svg viewBox="0 0 12 12" className="h-2.5 w-2.5 shrink-0" aria-hidden="true">
                    <circle cx="6" cy="6" r="3.8" fill="#fffbeb" stroke="#d97706" strokeWidth="1.8" />
                  </svg>
                }
              />
              <LegendItem
                label="过载"
                icon={
                  <svg viewBox="0 0 12 12" className="h-2.5 w-2.5 shrink-0" aria-hidden="true">
                    <circle cx="6" cy="6" r="3.8" fill="#dc2626" />
                  </svg>
                }
              />
              <LegendItem
                label="转供"
                icon={
                  <svg viewBox="0 0 14 12" className="h-2.5 w-3 shrink-0" aria-hidden="true">
                    <path
                      d="M1.5 6h9m0 0L7.5 3m3 3l-3 3"
                      fill="none"
                      stroke="#2563eb"
                      strokeWidth="1.6"
                      strokeLinecap="round"
                      strokeLinejoin="round"
                    />
                  </svg>
                }
              />
              <LegendItem
                label="闭锁"
                icon={
                  <svg viewBox="0 0 12 12" className="h-2.5 w-2.5 shrink-0" aria-hidden="true">
                    <path
                      d="M6 1.5L10.5 6 6 10.5 1.5 6 6 1.5z"
                      fill="#f5f3ff"
                      stroke="#7c3aed"
                      strokeWidth="1.6"
                    />
                  </svg>
                }
              />
            </>
          ) : (
            <>
              <LegendItem
                label="分类层级"
                icon={
                  <svg viewBox="0 0 12 12" className="h-2.5 w-2.5 shrink-0" aria-hidden="true">
                    <path
                      d="M6 2.2L10 9.5H2L6 2.2z"
                      fill="none"
                      stroke="#475569"
                      strokeWidth="1.5"
                      strokeLinejoin="round"
                    />
                  </svg>
                }
              />
              <LegendItem
                label="静态拓扑关系"
                icon={
                  <svg viewBox="0 0 14 12" className="h-2.5 w-3 shrink-0" aria-hidden="true">
                    <path
                      d="M1.5 6h9.5m0 0L8 3.2M11 6L8 8.8"
                      fill="none"
                      stroke="#64748b"
                      strokeWidth="1.5"
                      strokeLinecap="round"
                      strokeLinejoin="round"
                    />
                  </svg>
                }
              />
              <LegendItem
                label="动态推理关系"
                icon={
                  <svg viewBox="0 0 14 12" className="h-2.5 w-3 shrink-0" aria-hidden="true">
                    <path
                      d="M1.5 6h5.5"
                      fill="none"
                      stroke="#2563eb"
                      strokeWidth="1.5"
                      strokeDasharray="2 1.8"
                      strokeLinecap="round"
                    />
                    <path
                      d="M8.5 6H11m0 0L8.2 3.2M11 6L8.2 8.8"
                      fill="none"
                      stroke="#2563eb"
                      strokeWidth="1.5"
                      strokeLinecap="round"
                      strokeLinejoin="round"
                    />
                  </svg>
                }
              />
              <span className="hidden text-[11.5px] text-slate-500 xl:inline">
                点击概念或连线聚光灯讲解
              </span>
            </>
          )}
        </div>

        <div className="ml-auto flex flex-wrap items-center gap-2">
          {viewMode === 'abox' ? (
            <div className="flex flex-wrap items-center gap-2 text-[11px] text-slate-600">
              {totalEntityCount > 0 && (
                <span className="font-mono text-[10.5px] tabular-nums text-slate-500">
                  {totalEntityCount} 实体
                </span>
              )}
              <label className="flex cursor-pointer items-center gap-1 select-none hover:text-slate-900">
                <span>用户组</span>
                <Switch size="sm" checked={showCustomers} onCheckedChange={setShowCustomers} />
              </label>
              <label className="flex cursor-pointer items-center gap-1 select-none hover:text-slate-900">
                <span>工单</span>
                <Switch
                  size="sm"
                  checked={showMaintenanceOrders}
                  onCheckedChange={setShowMaintenanceOrders}
                />
              </label>
              <label className="flex cursor-pointer items-center gap-1 select-none hover:text-slate-900">
                <span>保护</span>
                <Switch size="sm" checked={showProtections} onCheckedChange={setShowProtections} />
              </label>
            </div>
          ) : (
            <div className="flex flex-wrap items-center gap-2">
              <div
                role="group"
                aria-label="本体关系展示视角"
                className="inline-flex items-center rounded border border-slate-200/95 bg-white p-0.5 text-[11px]"
              >
                {(
                  [
                    { id: 'all', label: '全览' },
                    { id: 'hierarchy', label: '仅分类' },
                    { id: 'dynamic', label: '动态推理' },
                  ] as const
                ).map((item) => {
                  const active = effectiveTBoxRelationMode === item.id
                  return (
                    <button
                      key={item.id}
                      type="button"
                      aria-pressed={active}
                      onClick={() => setTboxRelationMode(item.id)}
                      className={
                        active
                          ? 'cursor-pointer rounded-[3px] bg-slate-900 px-2 py-0.5 font-medium text-white'
                          : 'cursor-pointer rounded-[3px] px-2 py-0.5 text-slate-600 hover:bg-slate-100 hover:text-slate-900'
                      }
                    >
                      {item.label}
                    </button>
                  )
                })}
              </div>
              <label className="flex cursor-pointer items-center gap-1.5 text-[11.5px] text-slate-600 select-none hover:text-slate-900">
                <span>英文术语</span>
                <Switch size="sm" checked={showEnglishTerms} onCheckedChange={setShowEnglishTerms} />
              </label>
            </div>
          )}

          <div className="flex items-center gap-1">
            <div className="inline-flex items-center rounded border border-slate-200/95 bg-white">
              <Button
                variant="ghost"
                size="icon-xs"
                className="h-6 w-6 rounded-none text-slate-600 hover:bg-slate-100 hover:text-slate-900"
                onClick={() => handleZoom(0.82)}
                title="缩小画布"
                aria-label="缩小画布"
              >
                <ZoomOut className="h-3 w-3" />
              </Button>
              <button
                type="button"
                onClick={handleFit}
                title="自适应居中视口"
                aria-label={`当前缩放 ${zoomPct}%，点击自适应居中`}
                className="min-w-[40px] cursor-pointer border-x border-slate-200/80 px-1 text-center font-mono text-[10.5px] tabular-nums text-slate-600 hover:bg-slate-50 hover:text-slate-900"
              >
                {zoomPct}%
              </button>
              <Button
                variant="ghost"
                size="icon-xs"
                className="h-6 w-6 rounded-none text-slate-600 hover:bg-slate-100 hover:text-slate-900"
                onClick={() => handleZoom(1.2)}
                title="放大画布"
                aria-label="放大画布"
              >
                <ZoomIn className="h-3 w-3" />
              </Button>
              <Button
                variant="ghost"
                size="icon-xs"
                className="h-6 w-6 rounded-none border-l border-slate-200/80 text-slate-600 hover:bg-slate-100 hover:text-slate-900"
                onClick={handleFit}
                title="自适应居中"
                aria-label="自适应居中"
              >
                <Maximize2 className="h-3 w-3" />
              </Button>
            </div>

            <Button
              variant="outline"
              size="sm"
              className={
                hasModifiedByMode[viewMode]
                  ? 'h-6 gap-1 rounded border-slate-400 bg-white px-2 text-[10.5px] font-medium text-slate-900 hover:bg-slate-50'
                  : 'h-6 gap-1 rounded bg-white px-2 text-[10.5px] text-slate-500 hover:text-slate-900'
              }
              onClick={handleResetPositions}
              title="重置节点排布与画布视口"
            >
              <RotateCcw className="h-3 w-3" />
              重置
            </Button>
          </div>
        </div>
      </div>

      {/* Cytoscape 实际画布（干净素色工程台面） */}
      <div className="canvas-surface relative min-h-0 flex-1 overflow-hidden">
        <div ref={containerRef} className="h-full w-full" />

        {elements.length === 0 && <SchematicSkeleton />}

        {selectedBadgeText && elements.length > 0 && (
          <div className="float-surface absolute bottom-2.5 left-2.5 z-10 inline-flex items-center gap-1.5 rounded border border-slate-300/90 bg-white/95 px-2.5 py-1 text-xs">
            <span className="text-slate-500">{viewMode === 'tbox' ? '已聚焦:' : '选中:'}</span>
            <span className="font-medium text-slate-900">{selectedBadgeText}</span>
            <button
              type="button"
              onClick={() => onSelect(null)}
              aria-label="取消聚焦"
              title="取消聚焦"
              className="inline-flex h-4 w-4 cursor-pointer items-center justify-center rounded text-slate-500 hover:bg-slate-100 hover:text-slate-800"
            >
              <X className="h-3 w-3" />
            </button>
          </div>
        )}

        {hoverSummary && hoverCard && (
          <div
            className="float-surface pointer-events-none absolute z-20 w-[296px] rounded-md border border-slate-200 bg-white/98 p-3 text-xs"
            style={{ left: hoverCard.left, top: hoverCard.top }}
          >
            <div className="flex items-center justify-between gap-2">
              <span className="truncate text-[13px] font-semibold text-slate-900">
                {hoverSummary.title}
              </span>
              <span className="shrink-0 rounded border border-slate-200 bg-slate-50 px-1.5 py-0.5 text-[10.5px] font-medium text-slate-600">
                {hoverSummary.typeLabel}
              </span>
            </div>
            <div className="mt-0.5 truncate font-mono text-[11px] text-slate-500">
              {hoverSummary.subtitle}
            </div>
            {hoverSummary.description && (
              <p className="mt-1.5 line-clamp-2 text-[11.5px] leading-relaxed text-slate-600">
                {hoverSummary.description}
              </p>
            )}
            <div className="mt-2 space-y-1 border-t border-slate-100 pt-1.5 text-[11.5px]">
              {hoverSummary.rows.map((row) => (
                <div key={row.label} className="flex items-baseline justify-between gap-2">
                  <span className="shrink-0 text-[11px] text-slate-500">
                    {row.label}
                  </span>
                  <span
                    className={
                      row.emphasis === 'danger'
                        ? 'truncate text-right font-mono font-semibold tabular-nums text-red-600'
                        : row.emphasis === 'vip'
                          ? 'truncate text-right font-semibold text-rose-700'
                          : row.emphasis === 'warn'
                            ? 'truncate text-right font-mono font-semibold tabular-nums text-amber-700'
                            : row.emphasis === 'locked'
                              ? 'truncate text-right font-semibold text-violet-700'
                              : row.emphasis === 'ok'
                                ? 'truncate text-right font-mono font-medium tabular-nums text-emerald-700'
                                : row.emphasis === 'info'
                                  ? 'truncate text-right font-medium text-blue-700'
                                  : 'truncate text-right tabular-nums text-slate-800'
                    }
                  >
                    {row.value}
                  </span>
                </div>
              ))}
            </div>
            {hoverSummary.footer && (
              <div className="mt-2 truncate border-t border-slate-100 pt-1.5 text-[11px] text-slate-500">
                {hoverSummary.footer}
              </div>
            )}
          </div>
        )}
      </div>
    </div>
  )
}
