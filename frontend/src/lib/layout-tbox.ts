import type { ElementDefinition } from 'cytoscape'
import type { OntologyClassOut, OntologyEdgeOut, OntologyResponse } from '@/types/api'

export type TBoxRelationMode = 'all' | 'hierarchy' | 'dynamic'

export interface TBoxBuildOptions {
  relationMode: TBoxRelationMode
  showEnglishTerms: boolean
  selectedId: string | null
  focusedEntities: string[]
}

const NODE_SPACING_X = 166
const NODE_SPACING_X_BILINGUAL = 182
const LEVEL_HEIGHT_Y = 104
const TREE_GAP_X = 128
const ROW_GAP_Y = 148

export const TBOX_DOMAIN_META: Record<
  string,
  { zh: string; brief: string; colorClass: string; dotColor: string; order: number }
> = {
  GridContainer: {
    zh: '电网容器',
    brief: '变电站与馈线层级归属',
    colorClass: 'domain-container',
    dotColor: '#2563eb',
    order: 1,
  },
  Equipment: {
    zh: '一二次设备',
    brief: '一次导电主网与二次保护',
    colorClass: 'domain-equipment',
    dotColor: '#059669',
    order: 2,
  },
  TransferPlan: {
    zh: '转供方案',
    brief: '故障恢复与减载决策对象',
    colorClass: 'domain-plan',
    dotColor: '#7c3aed',
    order: 3,
  },
  OperationalEvent: {
    zh: '运行事件',
    brief: '故障、检修与停电影响',
    colorClass: 'domain-event',
    dotColor: '#dc2626',
    order: 4,
  },
  Customer: {
    zh: '电力用户',
    brief: '普通户与一级保电重点用户',
    colorClass: 'domain-customer',
    dotColor: '#d97706',
    order: 5,
  },
}

export function cleanZhPropLabel(label: string): string {
  return label.replace(/\(.*?\)|（.*?）/g, '').trim()
}

export function parseSelectedTBoxEdgeId(selectedId: string | null): string | null {
  if (!selectedId || !selectedId.startsWith('edge:')) return null
  return selectedId.slice('edge:'.length)
}

interface PositionedTree {
  rootId: string
  nodes: Array<{ cls: OntologyClassOut; relX: number; relY: number }>
  width: number
  height: number
}

function layoutSingleTree(
  rootId: string,
  childrenMap: Map<string, string[]>,
  classMap: Map<string, OntologyClassOut>,
  nodeSpacingX: number,
): PositionedTree {
  const relCoords = new Map<string, { x: number; y: number }>()
  let leafCursor = 0
  let maxDepth = 0

  function dfs(id: string, depth: number): number {
    if (depth > maxDepth) maxDepth = depth
    const kids = (childrenMap.get(id) ?? []).slice().sort()
    if (kids.length === 0) {
      const x = leafCursor * nodeSpacingX
      leafCursor += 1
      relCoords.set(id, { x, y: depth * LEVEL_HEIGHT_Y })
      return x
    }
    const childXs = kids.map((k) => dfs(k, depth + 1))
    const midX = (childXs[0] + childXs[childXs.length - 1]) / 2
    relCoords.set(id, { x: midX, y: depth * LEVEL_HEIGHT_Y })
    return midX
  }

  dfs(rootId, 0)
  const xs = Array.from(relCoords.values()).map((p) => p.x)
  const minX = Math.min(...xs)
  const maxX = Math.max(...xs)

  const nodes: Array<{ cls: OntologyClassOut; relX: number; relY: number }> = []
  for (const [id, pos] of relCoords.entries()) {
    const cls = classMap.get(id)
    if (cls) {
      nodes.push({ cls, relX: pos.x - minX, relY: pos.y })
    }
  }
  return {
    rootId,
    nodes,
    width: Math.max(maxX - minX, nodeSpacingX * 0.8),
    height: maxDepth * LEVEL_HEIGHT_Y,
  }
}

function formatEdgeLabel(
  props: OntologyEdgeOut[],
  showEnglishTerms: boolean,
  isExpanded: boolean,
): string {
  if (showEnglishTerms && isExpanded) {
    return props
      .map((p) => {
        const cleanZh = cleanZhPropLabel(p.label)
        const traits = [p.symmetric ? '双向' : '', p.transitive ? '传递' : '']
          .filter(Boolean)
          .join('·')
        const traitPart = traits ? ` [${traits}]` : ''
        return `${cleanZh} (${p.id})${traitPart}`
      })
      .join('\n')
  }

  if (props.length === 1) {
    const p = props[0]
    const cleanZh = cleanZhPropLabel(p.label)
    if (p.symmetric) return `${cleanZh} · 双向`
    if (p.transitive) return `${cleanZh} · 传递`
    return cleanZh
  }

  // 多条同类关系合并时，优先输出简洁清晰的中文短语
  const uniqueNames = Array.from(new Set(props.map((p) => cleanZhPropLabel(p.label))))
  return uniqueNames.join(' / ')
}

export interface GroupedTBoxRelation {
  edgeId: string
  source: string
  target: string
  dynamic: boolean
  props: OntologyEdgeOut[]
  zhTitle: string
}

export function groupTBoxObjectProperties(ontology: OntologyResponse): GroupedTBoxRelation[] {
  const grouped = new Map<string, OntologyEdgeOut[]>()
  for (const p of ontology.object_properties) {
    const kind = p.dynamic ? 'dyn' : 'sta'
    const key = `${p.source}-->${p.target}::${kind}`
    const arr = grouped.get(key) ?? []
    arr.push(p)
    grouped.set(key, arr)
  }

  const list: GroupedTBoxRelation[] = []
  for (const [key, props] of grouped.entries()) {
    const first = props[0]
    const uniqueNames = Array.from(new Set(props.map((p) => cleanZhPropLabel(p.label))))
    list.push({
      edgeId: `obj_${key}`,
      source: first.source,
      target: first.target,
      dynamic: first.dynamic,
      props,
      zhTitle: uniqueNames.join(' / '),
    })
  }
  return list
}

export function buildTBoxElements(
  ontology: OntologyResponse,
  options: TBoxBuildOptions,
): ElementDefinition[] {
  const { relationMode, showEnglishTerms, selectedId, focusedEntities } = options
  const focusedSet = new Set(focusedEntities)
  const selectedEdgeId = parseSelectedTBoxEdgeId(selectedId)
  const selectedClassId = selectedEdgeId === null ? selectedId : null

  const nodeSpacingX = showEnglishTerms ? NODE_SPACING_X_BILINGUAL : NODE_SPACING_X

  const classMap = new Map<string, OntologyClassOut>()
  const childrenMap = new Map<string, string[]>()
  const roots: string[] = []

  for (const c of ontology.classes) {
    classMap.set(c.id, c)
    if (c.parent === null) {
      roots.push(c.id)
    } else {
      const arr = childrenMap.get(c.parent) ?? []
      arr.push(c.id)
      childrenMap.set(c.parent, arr)
    }
  }

  // 预先整理关系边，计算聚光灯邻接集合（选中类 / 选中边 / 动态推理视角）
  const groupedRelations = groupTBoxObjectProperties(ontology)
  const visibleRelations =
    relationMode === 'hierarchy'
      ? []
      : relationMode === 'dynamic'
        ? groupedRelations.filter((g) => g.dynamic)
        : groupedRelations

  const spotlightNodes = new Set<string>()
  const hasSpotlight =
    selectedClassId !== null || selectedEdgeId !== null || relationMode === 'dynamic'

  if (selectedClassId !== null) {
    spotlightNodes.add(selectedClassId)
    const cls = classMap.get(selectedClassId)
    if (cls?.parent) spotlightNodes.add(cls.parent)
    for (const kid of childrenMap.get(selectedClassId) ?? []) {
      spotlightNodes.add(kid)
    }
    for (const rel of visibleRelations) {
      if (rel.source === selectedClassId || rel.target === selectedClassId) {
        spotlightNodes.add(rel.source)
        spotlightNodes.add(rel.target)
      }
    }
  } else if (selectedEdgeId !== null) {
    const activeRel = groupedRelations.find((g) => g.edgeId === selectedEdgeId)
    if (activeRel) {
      spotlightNodes.add(activeRel.source)
      spotlightNodes.add(activeRel.target)
    }
  } else if (relationMode === 'dynamic') {
    for (const rel of visibleRelations) {
      spotlightNodes.add(rel.source)
      spotlightNodes.add(rel.target)
    }
  }

  const trees = roots
    .map((r) => layoutSingleTree(r, childrenMap, classMap, nodeSpacingX))
    .sort((a, b) => {
      const oa = TBOX_DOMAIN_META[a.rootId]?.order ?? 99
      const ob = TBOX_DOMAIN_META[b.rootId]?.order ?? 99
      if (oa !== ob) return oa - ob
      return b.nodes.length - a.nodes.length || a.rootId.localeCompare(b.rootId)
    })

  const topRow = trees.slice(0, Math.min(2, trees.length))
  const bottomRow = trees.slice(Math.min(2, trees.length))

  const elements: ElementDefinition[] = []
  const nodePositions = new Map<string, { x: number; y: number }>()

  const placeRow = (
    rowTrees: PositionedTree[],
    startX: number,
    startY: number,
    extraGapX = 0,
  ): number => {
    let cursorX = startX
    let maxRowH = 0
    for (const tree of rowTrees) {
      const domainMeta = TBOX_DOMAIN_META[tree.rootId] ?? {
        zh: tree.rootId,
        brief: '',
        colorClass: 'domain-default',
        dotColor: '#64748b',
        order: 99,
      }
      const domainContainerId = `domain_${tree.rootId}`
      const domainLabel = showEnglishTerms
        ? `${domainMeta.zh} · ${tree.rootId}`
        : domainMeta.zh

      elements.push({
        data: {
          id: domainContainerId,
          label: domainLabel,
          node_type: 'DomainContainer',
        },
        classes: `tbox-domain ${domainMeta.colorClass}`,
      })

      for (const item of tree.nodes) {
        const cls: string[] = ['tbox-class', domainMeta.colorClass]
        if (showEnglishTerms) cls.push('tbox-bilingual')
        if (item.cls.parent === null) cls.push('tbox-root-class')
        if (selectedClassId === item.cls.id) cls.push('tbox-selected')
        if (focusedSet.has(item.cls.id)) cls.push('hl-focus')
        if (hasSpotlight && !spotlightNodes.has(item.cls.id)) {
          cls.push('tbox-node-dim')
        } else if (hasSpotlight && selectedClassId !== item.cls.id) {
          cls.push('tbox-node-neighbor')
        }

        const pos = {
          x: cursorX + item.relX,
          y: startY + item.relY,
        }
        nodePositions.set(item.cls.id, pos)

        elements.push({
          data: {
            id: item.cls.id,
            parent: domainContainerId,
            label: showEnglishTerms ? `${item.cls.label}\n${item.cls.id}` : item.cls.label,
            node_type: 'OntologyClass',
            root: item.cls.root,
          },
          position: pos,
          classes: cls.join(' '),
        })
      }

      cursorX += tree.width + nodeSpacingX + TREE_GAP_X + extraGapX
      if (tree.height > maxRowH) maxRowH = tree.height
    }
    return maxRowH
  }

  const topH = placeRow(topRow, 0, 0, 0)
  if (bottomRow.length > 0) {
    placeRow(bottomRow, 24, topH + LEVEL_HEIGHT_Y + ROW_GAP_Y, 54)
  }

  // 分类层级边（父 <- 子）
  for (const e of ontology.inheritance_edges) {
    const cls = ['tbox-subclass']
    if (selectedClassId !== null) {
      const touchesSelected = e.source === selectedClassId || e.target === selectedClassId
      cls.push(touchesSelected ? 'tbox-subclass-active' : 'tbox-subclass-dim')
    } else if (selectedEdgeId !== null || relationMode === 'dynamic') {
      cls.push('tbox-subclass-dim')
    }
    elements.push({
      data: {
        id: e.id,
        source: e.source,
        target: e.target,
        label: '',
        edge_type: 'subClassOf',
      },
      classes: cls.join(' '),
    })
  }

  // 业务关联关系边（静态拓扑 + 动态推理）
  if (visibleRelations.length > 0) {
    const pairKinds = new Map<string, Set<string>>()
    for (const rel of visibleRelations) {
      const undirectedKey =
        rel.source < rel.target ? `${rel.source}<->${rel.target}` : `${rel.target}<->${rel.source}`
      const kinds = pairKinds.get(undirectedKey) ?? new Set<string>()
      kinds.add(rel.edgeId)
      pairKinds.set(undirectedKey, kinds)
    }

    let edgeSeq = 0
    for (const rel of visibleRelations) {
      const isSelfLoop = rel.source === rel.target
      const isActiveEdge =
        selectedEdgeId === rel.edgeId ||
        (selectedClassId !== null &&
          (rel.source === selectedClassId || rel.target === selectedClassId)) ||
        (relationMode === 'dynamic' && selectedClassId === null && selectedEdgeId === null)

      const label = formatEdgeLabel(rel.props, showEnglishTerms, isActiveEdge)
      const cls = ['tbox-objprop', rel.dynamic ? 'tbox-objprop-dynamic' : 'tbox-objprop-static']

      let cpDist = 0
      let cpWeight = 0.5

      if (isSelfLoop) {
        cls.push(rel.dynamic ? 'tbox-loop-right' : 'tbox-loop-left')
      } else {
        const undirectedKey =
          rel.source < rel.target ? `${rel.source}<->${rel.target}` : `${rel.target}<->${rel.source}`
        const hasParallel = (pairKinds.get(undirectedKey)?.size ?? 0) > 1
        const srcPos = nodePositions.get(rel.source)
        const tgtPos = nodePositions.get(rel.target)
        const dx = srcPos && tgtPos ? tgtPos.x - srcPos.x : 0
        const dy = srcPos && tgtPos ? tgtPos.y - srcPos.y : 0
        const dist = Math.hypot(dx, dy)

        if (hasParallel) {
          cpDist = rel.dynamic ? 50 : -50
          cpWeight = rel.dynamic ? 0.42 : 0.58
        } else if (dist > 600) {
          cpDist = dx < 0 ? -108 : -44
          cpWeight = edgeSeq % 2 === 0 ? 0.36 : 0.64
        } else if (Math.abs(dx) > 280 && Math.abs(dy) < 160) {
          cpDist = dy >= 0 ? 44 : -44
          cpWeight = 0.46
        } else {
          cpDist = edgeSeq % 2 === 0 ? 26 : -26
          cpWeight = edgeSeq % 3 === 0 ? 0.42 : 0.56
        }
        cls.push('tbox-routed')
        edgeSeq += 1
      }

      if (selectedClassId !== null || selectedEdgeId !== null) {
        cls.push(isActiveEdge ? 'tbox-objprop-active' : 'tbox-objprop-dim')
      } else if (relationMode === 'dynamic') {
        cls.push('tbox-objprop-active')
      }

      elements.push({
        data: {
          id: rel.edgeId,
          source: rel.source,
          target: rel.target,
          label,
          edge_type: 'objectProperty',
          prop_ids: rel.props.map((p) => p.id),
          cp_dist: cpDist,
          cp_weight: cpWeight,
        },
        classes: cls.join(' '),
      })
    }
  }

  return elements
}
