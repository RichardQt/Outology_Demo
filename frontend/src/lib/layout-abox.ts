import type { ElementDefinition } from 'cytoscape'
import type {
  FeederSummaryOut,
  GraphHighlightOut,
  TopologyNodeOut,
  TopologyResponse,
} from '@/types/api'

export interface ABoxBuildOptions {
  showProtections: boolean
  showCustomers: boolean
  showMaintenanceOrders: boolean
  highlight: GraphHighlightOut | null
  focusedEntities: string[]
}

const ROW_GAP = 412
const SUBSTATION_X = -132
const BUSBAR_X = 64
const COL_START_X = 242
const COL_STEP_X = 174
const TRANSFORMER_OFFSET_Y = 74
const CUSTOMER_OFFSET_Y = 98
const CUSTOMER_SIBLING_STEP_X = 198
const PROTECTION_OFFSET_Y = -50
const ORDER_TRUNK_OFFSET_Y = -52
const ORDER_TIE_OFFSET_X = 152

const CUSTOMER_TYPES = new Set(['OrdinaryCustomer', 'ImportantCustomer'])
const SWITCH_TYPES = new Set(['CircuitBreaker', 'SectionSwitch', 'TieSwitch'])

function pairKey(a: string, b: string): string {
  return a < b ? `${a}::${b}` : `${b}::${a}`
}

function buildNodeLabel(node: TopologyNodeOut): string {
  if (node.node_type === 'Substation') {
    const meta: string[] = []
    if (node.voltage_level_kv !== null) meta.push(`${node.voltage_level_kv}kV`)
    if (node.derived_load_kw !== null) meta.push(`${Math.round(node.derived_load_kw)}kW`)
    if (node.household_count !== null) meta.push(`${node.household_count}户`)
    return `${node.id}\n${node.label}\n${meta.join(' · ')}`
  }

  if (node.node_type === 'ImportantCustomer') {
    const statusTag = node.is_affected_by_outage ? ' · 停电告警' : ''
    const hh = node.household_count !== null ? `${node.household_count}户` : ''
    return `[VIP] ${node.label}${statusTag}\n${node.id} · ${hh}`
  }

  if (node.node_type === 'OrdinaryCustomer') {
    const outTag = node.is_affected_by_outage ? ' [停电]' : ''
    const cat = node.customer_category ?? '普通用户'
    const hh = node.household_count !== null ? `${node.household_count}户` : ''
    return `${node.id}${outTag}\n${cat} · ${hh}`
  }

  if (node.node_type === 'MaintenanceOrder') {
    const lockTag = node.is_maintenance_locked ? '已闭锁' : '未闭锁'
    return `${node.id}\n${node.order_status ?? ''} · ${lockTag}`
  }

  if (node.node_type === 'DistributionTransformer') {
    const tags: string[] = []
    if (node.is_energized === false) {
      tags.push('失电')
    } else if (node.load_rate !== null) {
      tags.push(`${(node.load_rate * 100).toFixed(0)}%`)
    }
    if (node.is_maintenance_locked) tags.push('闭锁')
    if (node.is_faulted) tags.push('故障')
    else if (node.is_isolated) tags.push('隔离')
    if (node.has_vip_customer) tags.push('VIP')
    const head = tags.length > 0 ? `${node.id} [${tags.join('·')}]` : node.id
    const loadPart =
      node.current_load_kw !== null && node.rated_capacity_kw !== null
        ? `${Math.round(node.current_load_kw)}/${Math.round(node.rated_capacity_kw)}kW`
        : ''
    const hhPart = node.household_count !== null ? `${node.household_count}户` : ''
    const sub = [loadPart, hhPart].filter(Boolean).join(' · ')
    return sub ? `${head}\n${sub}` : head
  }

  const tags: string[] = []
  if (node.node_type === 'Busbar') {
    if (node.voltage_level_kv !== null) tags.push(`${node.voltage_level_kv}kV`)
    if (node.is_power_source) tags.push('电源')
  }
  if (SWITCH_TYPES.has(node.node_type)) {
    tags.push(node.is_closed ? '合' : '断')
  }
  if (node.node_type === 'LineSegment') {
    if (node.is_energized === false) {
      tags.push('失电')
    } else if (node.derived_load_kw !== null && node.derived_load_kw > 0) {
      tags.push(`${Math.round(node.derived_load_kw)}kW`)
    }
  }
  if (node.node_type === 'ProtectionDevice' && node.protection_tripped) {
    tags.push('跳闸')
  }
  if (node.is_maintenance_locked) {
    tags.push('闭锁')
  } else if (node.planned_order) {
    tags.push('计划')
  }
  if (node.is_faulted) {
    tags.push('故障')
  } else if (node.is_isolated) {
    tags.push('隔离')
  }
  const suffix = tags.length > 0 ? ` [${tags.join('·')}]` : ''
  return `${node.id}${suffix}`
}

function buildFeederLabel(f: FeederSummaryOut): string {
  const ratePct = (f.load_rate * 100).toFixed(1)
  const statusZh =
    f.load_status === 'Overloaded'
      ? '过载'
      : f.load_status === 'HeavyLoad'
        ? '重载'
        : '正常'
  const vPart = f.voltage_level_kv !== null ? `${f.voltage_level_kv}kV · ` : ''
  return `${f.label} (${f.feeder_id}) · ${vPart}${Math.round(f.derived_load_kw)}/${Math.round(f.rated_capacity_kw)} kW · ${ratePct}% · ${f.household_count}户 [${statusZh}]`
}

/**
 * 纯数据驱动 ABox 确定性单线图布局（零硬编码实体 ID，覆盖变电站、母线、馈线、开关、线路段、配变、普通/VIP 用户、二次保护与检修工单）。
 */
export function buildABoxElements(
  topology: TopologyResponse,
  options: ABoxBuildOptions,
): ElementDefinition[] {
  const { showProtections, showCustomers, showMaintenanceOrders, highlight, focusedEntities } = options
  const nodeMap = new Map<string, TopologyNodeOut>()
  for (const n of topology.nodes) {
    nodeMap.set(n.id, n)
  }

  // 构建物理邻接表（不含保护/用户/工单边）
  const physAdj = new Map<string, Set<string>>()
  const tieAdj = new Map<string, Set<string>>()
  for (const e of topology.edges) {
    if (e.edge_type === 'physical') {
      if (!physAdj.has(e.source)) physAdj.set(e.source, new Set())
      if (!physAdj.has(e.target)) physAdj.set(e.target, new Set())
      physAdj.get(e.source)!.add(e.target)
      physAdj.get(e.target)!.add(e.source)
    } else if (e.edge_type === 'tie_link') {
      if (!tieAdj.has(e.source)) tieAdj.set(e.source, new Set())
      if (!tieAdj.has(e.target)) tieAdj.set(e.target, new Set())
      tieAdj.get(e.source)!.add(e.target)
      tieAdj.get(e.target)!.add(e.source)
    }
  }

  // 馈线行顺序（按变电站、馈线 ID 稳定排序）
  const feeders = [...topology.feeders].sort((a, b) =>
    `${a.substation_id}_${a.feeder_id}`.localeCompare(`${b.substation_id}_${b.feeder_id}`),
  )
  const feederRowY = new Map<string, number>()
  const subRows = new Map<string, number[]>()
  feeders.forEach((f, idx) => {
    const y = idx * ROW_GAP
    feederRowY.set(f.feeder_id, y)
    const rows = subRows.get(f.substation_id) ?? []
    rows.push(y)
    subRows.set(f.substation_id, rows)
  })

  const positions = new Map<string, { x: number; y: number }>()
  let maxChainX = COL_START_X

  // 1. 变电站与母线节点居中放置在所属变电站各馈线行之间
  for (const n of topology.nodes) {
    if (n.node_type !== 'Substation' && n.node_type !== 'Busbar') continue
    const rows = (n.substation_id && subRows.get(n.substation_id)) || [0]
    const avgY = rows.reduce((acc, v) => acc + v, 0) / rows.length
    positions.set(n.id, {
      x: n.node_type === 'Substation' ? SUBSTATION_X : BUSBAR_X,
      y: avgY,
    })
  }

  // 2. 每条馈线沿物理连接 BFS 排布主干（CB -> LineSegment -> SectionSwitch -> ...）
  for (const f of feeders) {
    const yBase = feederRowY.get(f.feeder_id) ?? 0
    const feederNodes = topology.nodes.filter(
      (n) =>
        n.feeder_id === f.feeder_id &&
        n.node_type !== 'Substation' &&
        n.node_type !== 'Busbar' &&
        n.node_type !== 'DistributionTransformer' &&
        n.node_type !== 'ProtectionDevice' &&
        n.node_type !== 'TieSwitch' &&
        n.node_type !== 'MaintenanceOrder' &&
        !CUSTOMER_TYPES.has(n.node_type),
    )
    const feederNodeIds = new Set(feederNodes.map((n) => n.id))

    const startNode =
      feederNodes.find((n) => n.node_type === 'CircuitBreaker') ??
      feederNodes.find((n) =>
        Array.from(physAdj.get(n.id) ?? []).some((nb) => nodeMap.get(nb)?.node_type === 'Busbar'),
      ) ??
      feederNodes[0]

    const visited = new Set<string>()
    const queue: Array<{ id: string; depth: number }> = []
    if (startNode) {
      visited.add(startNode.id)
      queue.push({ id: startNode.id, depth: 0 })
    }

    const depthBuckets = new Map<number, string[]>()
    while (queue.length > 0) {
      const { id, depth } = queue.shift()!
      const list = depthBuckets.get(depth) ?? []
      list.push(id)
      depthBuckets.set(depth, list)

      const neighbors = Array.from(physAdj.get(id) ?? [])
        .filter((nb) => feederNodeIds.has(nb) && !visited.has(nb))
        .sort()
      for (const nb of neighbors) {
        visited.add(nb)
        queue.push({ id: nb, depth: depth + 1 })
      }
    }

    for (const n of feederNodes) {
      if (!visited.has(n.id)) {
        const nextDepth = depthBuckets.size
        depthBuckets.set(nextDepth, [n.id])
      }
    }

    for (const [depth, ids] of depthBuckets.entries()) {
      const x = COL_START_X + depth * COL_STEP_X
      if (x > maxChainX) maxChainX = x
      ids.forEach((id, slotIdx) => {
        const yOff = ids.length > 1 ? (slotIdx - (ids.length - 1) / 2) * 58 : 0
        positions.set(id, { x, y: yBase + yOff })
      })
    }
  }

  // 3. 配变排布在其物理挂接线路段正下方（同段多台时横向错开）
  const segTransformers = new Map<string, string[]>()
  for (const n of topology.nodes) {
    if (n.node_type !== 'DistributionTransformer') continue
    const hostSeg = Array.from(physAdj.get(n.id) ?? []).find(
      (nb) => nodeMap.get(nb)?.node_type === 'LineSegment',
    )
    if (hostSeg) {
      const arr = segTransformers.get(hostSeg) ?? []
      arr.push(n.id)
      segTransformers.set(hostSeg, arr)
    } else {
      positions.set(n.id, { x: maxChainX, y: TRANSFORMER_OFFSET_Y })
    }
  }
  for (const [segId, trIds] of segTransformers.entries()) {
    const segPos = positions.get(segId) ?? { x: COL_START_X, y: 0 }
    trIds.sort()
    trIds.forEach((trId, idx) => {
      const xOff = trIds.length > 1 ? (idx - (trIds.length - 1) / 2) * 180 : 0
      positions.set(trId, { x: segPos.x + xOff, y: segPos.y + TRANSFORMER_OFFSET_Y })
    })
  }

  // 4. 用户组节点（OrdinaryCustomer / ImportantCustomer）排布在所属配变正下方（VIP 优先靠左）
  const trCustomers = new Map<string, TopologyNodeOut[]>()
  for (const n of topology.nodes) {
    if (!CUSTOMER_TYPES.has(n.node_type)) continue
    const trId = n.served_by_transformer
    if (trId) {
      const arr = trCustomers.get(trId) ?? []
      arr.push(n)
      trCustomers.set(trId, arr)
    } else {
      positions.set(n.id, { x: maxChainX, y: TRANSFORMER_OFFSET_Y + CUSTOMER_OFFSET_Y })
    }
  }
  for (const [trId, custs] of trCustomers.entries()) {
    const trPos = positions.get(trId) ?? { x: COL_START_X, y: TRANSFORMER_OFFSET_Y }
    custs.sort((a, b) => {
      if (a.is_important_customer !== b.is_important_customer) {
        return a.is_important_customer ? -1 : 1
      }
      return a.id.localeCompare(b.id)
    })
    custs.forEach((c, idx) => {
      const xOff =
        custs.length > 1 ? (idx - (custs.length - 1) / 2) * CUSTOMER_SIBLING_STEP_X : 0
      positions.set(c.id, { x: trPos.x + xOff, y: trPos.y + CUSTOMER_OFFSET_Y })
    })
  }

  // 5. 二次保护装置排布在所保护开关正上方
  for (const n of topology.nodes) {
    if (n.node_type !== 'ProtectionDevice') continue
    const targetPos = n.protects ? positions.get(n.protects) : undefined
    if (targetPos) {
      positions.set(n.id, { x: targetPos.x, y: targetPos.y + PROTECTION_OFFSET_Y })
    }
  }

  // 6. 联络开关置于右侧联络走廊，按跨度排序避免连线互穿
  const tieSwitches = topology.nodes
    .filter((n) => n.node_type === 'TieSwitch')
    .map((n) => {
      const endpoints = Array.from(tieAdj.get(n.id) ?? [])
        .map((nb) => positions.get(nb))
        .filter((p): p is { x: number; y: number } => Boolean(p))
      const ys = endpoints.map((p) => p.y)
      const span = ys.length >= 2 ? Math.abs(Math.max(...ys) - Math.min(...ys)) : 0
      const midY = ys.length > 0 ? ys.reduce((a, b) => a + b, 0) / ys.length : 0
      return { node: n, span, midY }
    })
    .sort((a, b) => a.span - b.span || a.node.id.localeCompare(b.node.id))

  const longSpanTieIds = new Set(
    tieSwitches.filter((item) => item.span > ROW_GAP * 1.2).map((item) => item.node.id),
  )

  tieSwitches.forEach((item, idx) => {
    positions.set(item.node.id, {
      x: maxChainX + 165 + idx * 145,
      y: item.midY,
    })
  })

  // 7. 检修工单节点排布在作用设备旁（主干线路段置于正上方，联络开关置于右侧空区）
  for (const n of topology.nodes) {
    if (n.node_type !== 'MaintenanceOrder') continue
    const target = n.affects_equipment ? nodeMap.get(n.affects_equipment) : undefined
    const targetPos = n.affects_equipment ? positions.get(n.affects_equipment) : undefined
    if (targetPos) {
      if (target?.node_type === 'TieSwitch') {
        positions.set(n.id, { x: targetPos.x + ORDER_TIE_OFFSET_X, y: targetPos.y })
      } else {
        positions.set(n.id, { x: targetPos.x, y: targetPos.y + ORDER_TRUNK_OFFSET_Y })
      }
    }
  }

  // 高亮集合整理
  const deEnergizedSet = new Set(highlight?.de_energized_nodes ?? [])
  const overloadedSet = new Set(highlight?.overloaded_nodes ?? [])
  const heavyloadSet = new Set(highlight?.heavyload_nodes ?? [])
  const suspectSet = new Set(highlight?.suspect_nodes ?? [])
  const lockedSet = new Set(highlight?.locked_nodes ?? [])
  const transferSet = new Set(highlight?.transfer_nodes ?? [])
  const vipAlertSet = new Set(highlight?.vip_alert_nodes ?? [])
  const focusedSet = new Set(focusedEntities)
  const transferEdgePairs = new Set(
    (highlight?.transfer_edges ?? [])
      .filter((pair) => pair.length >= 2)
      .map((pair) => pairKey(pair[0], pair[1])),
  )

  const elements: ElementDefinition[] = []

  // A. 馈线 Compound 父容器节点（使 Feeder_X / Feeder_Y / Feeder_Z 在画布中可直接被高亮和点击）
  for (const f of feeders) {
    const cls: string[] = ['feeder-container']
    if (f.load_status === 'Overloaded' || overloadedSet.has(f.feeder_id)) {
      cls.push('feeder-overloaded')
    } else if (f.load_status === 'HeavyLoad' || heavyloadSet.has(f.feeder_id)) {
      cls.push('feeder-heavyload')
    } else {
      cls.push('feeder-normal')
    }
    if (focusedSet.has(f.feeder_id)) cls.push('hl-focus')
    elements.push({
      data: {
        id: f.feeder_id,
        label: buildFeederLabel(f),
        node_type: 'Feeder',
        feeder_status: f.load_status,
      },
      classes: cls.join(' '),
    })
  }

  // B. 全部实体节点
  for (const n of topology.nodes) {
    if (n.node_type === 'ProtectionDevice' && !showProtections) continue
    if (CUSTOMER_TYPES.has(n.node_type) && !showCustomers) continue
    if (n.node_type === 'MaintenanceOrder' && !showMaintenanceOrders) continue

    const pos = positions.get(n.id) ?? { x: COL_START_X, y: 0 }
    const cls: string[] = [`type-${n.node_type}`]

    const isCustomer = CUSTOMER_TYPES.has(n.node_type)
    const isMeta = n.node_type === 'ProtectionDevice' || n.node_type === 'MaintenanceOrder'

    // 供电与开关基态
    if (!isMeta && n.node_type !== 'Substation') {
      if (n.is_energized === false || n.is_affected_by_outage || deEnergizedSet.has(n.id)) {
        cls.push('state-deenergized')
      } else {
        cls.push('state-energized')
      }
    }
    if (n.is_closed === false) {
      cls.push('switch-open')
    }

    // 语义状态类（按样式表后声明优先覆盖）
    if (n.load_status === 'HeavyLoad' || heavyloadSet.has(n.id)) cls.push('hl-heavyload')
    if (transferSet.has(n.id)) cls.push('hl-transfer')
    if (n.node_type === 'MaintenanceOrder') {
      if (n.is_maintenance_locked) cls.push('order-active')
      else cls.push('order-planned')
    } else {
      if (n.planned_order && !n.is_maintenance_locked) cls.push('state-planned')
      if (n.is_maintenance_locked || lockedSet.has(n.id)) cls.push('hl-locked')
    }
    if (n.load_status === 'Overloaded' || overloadedSet.has(n.id)) cls.push('hl-overloaded')
    if (n.has_vip_customer || n.is_important_customer) cls.push('has-vip')
    if (
      vipAlertSet.has(n.id) ||
      Boolean(n.critical_alert_level) ||
      ((n.has_vip_customer || n.is_important_customer) && (n.is_energized === false || n.is_affected_by_outage))
    ) {
      cls.push('hl-vip-alert')
    }
    if (n.is_isolated) cls.push('hl-isolated')
    if (n.is_faulted || suspectSet.has(n.id)) cls.push('hl-suspect')
    if (focusedSet.has(n.id)) cls.push('hl-focus')

    // 是否跨馈线转供供电（实际供电馈线 != 静态所属馈线）
    const suppliedByOther =
      !isCustomer &&
      Boolean(n.feeder_id) &&
      Boolean(n.currently_supplied_by) &&
      n.feeder_id !== n.currently_supplied_by
    if (suppliedByOther) cls.push('state-transferred')

    const parentFeeder =
      n.node_type !== 'Substation' &&
      n.node_type !== 'Busbar' &&
      n.node_type !== 'TieSwitch' &&
      n.feeder_id &&
      feederRowY.has(n.feeder_id)
        ? n.feeder_id
        : undefined

    elements.push({
      data: {
        id: n.id,
        label: buildNodeLabel(n),
        node_type: n.node_type,
        ...(parentFeeder ? { parent: parentFeeder } : {}),
      },
      position: pos,
      classes: cls.join(' '),
    })
  }

  // C. 边合并策略：存在 energizes 有向边时替代同一物理对，消除双线重叠
  const energizedPairSet = new Set<string>()
  for (const e of topology.edges) {
    if (e.edge_type === 'energizes') {
      energizedPairSet.add(pairKey(e.source, e.target))
    }
  }

  for (const e of topology.edges) {
    if (e.edge_type === 'substation_busbar') {
      elements.push({
        data: { id: e.id, source: e.source, target: e.target, label: e.label },
        classes: 'edge-substation-busbar',
      })
      continue
    }

    if (e.edge_type === 'serves_customer') {
      if (!showCustomers) continue
      const targetNode = nodeMap.get(e.target)
      const cls = ['edge-serves-customer']
      if (!e.is_active) cls.push('edge-serves-off')
      if (targetNode?.is_important_customer) cls.push('edge-serves-vip')
      elements.push({
        data: { id: e.id, source: e.source, target: e.target, label: '' },
        classes: cls.join(' '),
      })
      continue
    }

    if (e.edge_type === 'protects') {
      if (!showProtections) continue
      elements.push({
        data: { id: e.id, source: e.source, target: e.target, label: '' },
        classes: 'edge-protects',
      })
      continue
    }

    if (e.edge_type === 'maintenance') {
      if (!showMaintenanceOrders) continue
      elements.push({
        data: { id: e.id, source: e.source, target: e.target, label: '' },
        classes: e.is_active ? 'edge-maintenance-active' : 'edge-maintenance-planned',
      })
      continue
    }

    const pk = pairKey(e.source, e.target)
    if (e.edge_type === 'energizes') {
      const cls = ['edge-energizes']
      const isTransferHighlight =
        e.is_reversed ||
        transferEdgePairs.has(pk) ||
        (transferSet.has(e.source) && transferSet.has(e.target))
      if (e.is_reversed) {
        cls.push('edge-reversed')
      } else if (isTransferHighlight) {
        cls.push('edge-transfer')
      }
      elements.push({
        data: {
          id: e.id,
          source: e.source,
          target: e.target,
          label: e.is_reversed ? '反向转供' : '',
        },
        classes: cls.join(' '),
      })
      continue
    }

    if (e.edge_type === 'physical' || e.edge_type === 'tie_link') {
      if (energizedPairSet.has(pk)) continue

      const cls = [e.edge_type === 'tie_link' ? 'edge-tie-open' : 'edge-physical-off']
      const involvesLocked =
        lockedSet.has(e.source) ||
        lockedSet.has(e.target) ||
        nodeMap.get(e.source)?.is_maintenance_locked ||
        nodeMap.get(e.target)?.is_maintenance_locked
      if (e.edge_type === 'tie_link' && involvesLocked) {
        cls.push('edge-tie-locked')
      } else if (
        transferEdgePairs.has(pk) ||
        (transferSet.has(e.source) && transferSet.has(e.target))
      ) {
        cls.push('edge-transfer')
      }
      if (e.edge_type === 'tie_link' && (longSpanTieIds.has(e.source) || longSpanTieIds.has(e.target))) {
        const srcPos = positions.get(e.source)
        const tgtPos = positions.get(e.target)
        if (srcPos && tgtPos) {
          // 统一向各线路段上方空白走廊弧绕（dy 负方向），彻底避开悬挂在线路段下方的配变与用户组节点
          const dx = tgtPos.x - srcPos.x
          const bendPositive = dx < 0
          cls.push(bendPositive ? 'edge-arc-pos' : 'edge-arc-neg')
        }
      }

      elements.push({
        data: {
          id: e.id,
          source: e.source,
          target: e.target,
          label: e.edge_type === 'tie_link' ? (involvesLocked ? '闭锁联络' : '常开联络') : '',
        },
        classes: cls.join(' '),
      })
    }
  }

  return elements
}
