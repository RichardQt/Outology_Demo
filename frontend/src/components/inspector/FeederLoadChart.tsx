import { useEffect, useMemo, useRef, useState } from 'react'
import { BarChart } from 'echarts/charts'
import { GridComponent, MarkLineComponent, TooltipComponent } from 'echarts/components'
import * as echarts from 'echarts/core'
import { CanvasRenderer } from 'echarts/renderers'
import { Skeleton } from '@/components/ui/skeleton'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import type { GraphHighlightOut, TopologyResponse } from '@/types/api'

echarts.use([BarChart, GridComponent, TooltipComponent, MarkLineComponent, CanvasRenderer])

interface LoadBarChartProps {
  items: Array<{
    id: string
    name: string
    loadKw: number
    ratedKw: number
    ratePct: number
    status: string
    highlighted: boolean
    selected: boolean
    deEnergized?: boolean
  }>
  heavyPct: number
  safetyPct: number
  overloadPct: number
  onBarClick?: (id: string) => void
}

function statusColor(status: string, deEnergized?: boolean): string {
  if (deEnergized) return '#94a3b8'
  if (status === 'Overloaded') return '#dc2626'
  if (status === 'HeavyLoad') return '#d97706'
  return '#059669'
}

function statusZh(status: string, deEnergized?: boolean): string {
  if (deEnergized) return '失电'
  if (status === 'Overloaded') return '过载'
  if (status === 'HeavyLoad') return '重载'
  return '正常'
}

function LoadBarChart({
  items,
  heavyPct,
  safetyPct,
  overloadPct,
  onBarClick,
}: LoadBarChartProps) {
  const containerRef = useRef<HTMLDivElement | null>(null)
  const onClickRef = useRef(onBarClick)

  useEffect(() => {
    onClickRef.current = onBarClick
  }, [onBarClick])

  useEffect(() => {
    const el = containerRef.current
    if (!el) return
    const chart = echarts.init(el)

    const buildOption = (width: number): echarts.EChartsCoreOption => {
      const isNarrow = width > 0 && width < 330
      const maxVal = Math.max(128, ...items.map((i) => Math.ceil(i.ratePct / 10) * 10 + 18))
      const hasHeavyOrAbove = items.some((i) => i.ratePct >= heavyPct)
      const hasSafetyOrAbove = items.some((i) => i.ratePct >= safetyPct)
      return {
        animationDuration: 240,
        animationEasing: 'cubicOut',
        grid: {
          left: isNarrow ? 34 : 40,
          right: isNarrow ? 64 : 72,
          top: 26,
          bottom: 24,
        },
        tooltip: {
          trigger: 'axis',
          axisPointer: {
            type: 'shadow',
            shadowStyle: { color: 'rgba(37, 99, 235, 0.05)' },
          },
          backgroundColor: 'rgba(255, 255, 255, 0.98)',
          borderColor: '#dde3ec',
          borderWidth: 1,
          padding: [8, 10],
          extraCssText: 'box-shadow: 0 10px 24px -6px rgba(15, 23, 42, 0.12); border-radius: 6px;',
          textStyle: { color: '#0f172a', fontSize: 12 },
          formatter: (params: unknown) => {
            const arr = Array.isArray(params) ? params : [params]
            const first = arr[0] as { dataIndex?: number } | undefined
            const item = first?.dataIndex !== undefined ? items[first.dataIndex] : undefined
            if (!item) return ''
            const color = statusColor(item.status, item.deEnergized)
            return [
              `<div style="display:flex;align-items:center;gap:6px;font-weight:600;margin-bottom:4px">`,
              `<span style="display:inline-block;width:7px;height:7px;border-radius:999px;background:${color}"></span>`,
              `<span>${item.name} (${item.id})</span>`,
              `</div>`,
              `<div style="color:#475569;font-family:ui-monospace,Consolas,monospace">当前负荷：<b style="color:#0f172a">${Math.round(item.loadKw)}</b> / ${Math.round(item.ratedKw)} kW</div>`,
              `<div style="color:#475569;font-family:ui-monospace,Consolas,monospace">负载率：<b style="color:${color}">${item.ratePct.toFixed(1)}%</b>（${statusZh(item.status, item.deEnergized)}）</div>`,
            ].join('')
          },
        },
        xAxis: {
          type: 'category',
          data: items.map((i) => i.id),
          axisTick: { show: false },
          axisLine: { lineStyle: { color: '#cbd5e1' } },
          axisLabel: {
            interval: 0,
            hideOverlap: false,
            formatter: (val: string) =>
              isNarrow
                ? val.replace(/^Feeder_/, '馈线').replace(/^Trans_/, '配变')
                : val,
            color: '#334155',
            fontSize: items.length > 5 ? 10 : isNarrow ? 10.5 : 11,
            fontWeight: 500,
            fontFamily: '"JetBrains Mono", "Cascadia Code", ui-monospace, Consolas, "PingFang SC", "Microsoft YaHei", monospace',
          },
        },
        yAxis: {
          type: 'value',
          max: maxVal,
          splitNumber: 4,
          axisLabel: {
            formatter: '{value}%',
            color: '#475569',
            fontSize: isNarrow ? 9.5 : 10.5,
            fontFamily: '"JetBrains Mono", "Cascadia Code", ui-monospace, Consolas, monospace',
          },
          splitLine: { lineStyle: { color: '#e2e8f0', type: 'dashed' } },
        },
        series: [
          {
            type: 'bar',
            z: 3,
            barMaxWidth: items.length > 4 ? 26 : 36,
            cursor: 'pointer',
            showBackground: true,
            backgroundStyle: {
              color: 'rgba(241, 245, 249, 0.72)',
              borderRadius: [4, 4, 0, 0],
            },
            label: {
              show: true,
              position: 'top',
              distance: 5,
              formatter: '{c}%',
              fontSize: isNarrow ? 10 : 11,
              fontWeight: 600,
              fontFamily: '"JetBrains Mono", "Cascadia Code", ui-monospace, Consolas, monospace',
              color: '#0f172a',
              textBorderColor: '#ffffff',
              textBorderWidth: 2.5,
            },
            data: items.map((item) => {
              const isEmphasized = item.selected || item.highlighted
              return {
                value: Number(item.ratePct.toFixed(1)),
                itemStyle: {
                  color: statusColor(item.status, item.deEnergized),
                  borderRadius: [4, 4, 0, 0],
                  borderColor: item.selected ? '#2563eb' : item.highlighted ? '#0f172a' : 'transparent',
                  borderWidth: isEmphasized ? 2 : 0,
                },
              }
            }),
            markLine: {
              z: 1,
              symbol: 'none',
              silent: true,
              label: {
                formatter: '{b}',
                fontSize: isNarrow ? 9.5 : 10,
                fontWeight: 500,
                distance: 5,
              },
              data: [
                {
                  name: `${heavyPct}% 重载`,
                  yAxis: heavyPct,
                  lineStyle: {
                    color: '#d97706',
                    type: 'dashed',
                    width: 1,
                    opacity: hasHeavyOrAbove ? 0.75 : 0.45,
                  },
                  label: { color: '#b45309', offset: [0, 4] },
                },
                {
                  name: `${safetyPct}% 裕度`,
                  yAxis: safetyPct,
                  lineStyle: {
                    color: '#2563eb',
                    type: 'dashed',
                    width: 1,
                    opacity: hasSafetyOrAbove ? 0.75 : 0.45,
                  },
                  label: { color: '#1d4ed8', offset: [0, 0] },
                },
                {
                  name: `${overloadPct}% 过载`,
                  yAxis: overloadPct,
                  lineStyle: { color: '#dc2626', type: 'solid', width: 1.35, opacity: 0.9 },
                  label: { color: '#b91c1c', fontWeight: 600, offset: [0, -4] },
                },
              ],
            },
          },
        ],
      }
    }

    let lastNarrow = el.clientWidth > 0 && el.clientWidth < 330
    chart.setOption(buildOption(el.clientWidth))

    chart.on('click', (params) => {
      if (typeof params.dataIndex === 'number' && items[params.dataIndex]) {
        onClickRef.current?.(items[params.dataIndex].id)
      }
    })

    const ro = new ResizeObserver(() => {
      chart.resize()
      const nextNarrow = el.clientWidth > 0 && el.clientWidth < 330
      if (nextNarrow !== lastNarrow) {
        lastNarrow = nextNarrow
        chart.setOption(buildOption(el.clientWidth))
      }
    })
    ro.observe(el)
    return () => {
      ro.disconnect()
      chart.dispose()
    }
  }, [items, heavyPct, safetyPct, overloadPct])

  return <div ref={containerRef} className="h-full min-h-[176px] w-full" />
}

interface FeederLoadChartProps {
  topology: TopologyResponse | null
  highlight: GraphHighlightOut | null
  selectedId?: string | null
  onSelectEntity: (id: string) => void
}

export function FeederLoadChart({
  topology,
  highlight,
  selectedId = null,
  onSelectEntity,
}: FeederLoadChartProps) {
  const [tab, setTab] = useState<'feeders' | 'transformers'>('feeders')

  const highlightIds = useMemo(() => {
    const s = new Set<string>()
    for (const id of highlight?.overloaded_nodes ?? []) s.add(id)
    for (const id of highlight?.heavyload_nodes ?? []) s.add(id)
    for (const id of highlight?.transfer_nodes ?? []) s.add(id)
    return s
  }, [highlight])

  if (!topology) {
    return (
      <div className="panel-surface flex h-full flex-col overflow-hidden rounded-md">
        <div className="flex items-center justify-between border-b border-border bg-slate-50/70 px-3.5 py-2">
          <span className="text-xs font-semibold text-foreground">实时动态负荷校核</span>
          <Skeleton className="h-5 w-24 rounded" />
        </div>
        <div className="flex flex-1 items-end justify-around gap-6 px-8 pt-6 pb-5" aria-hidden="true">
          <Skeleton className="h-[82%] w-9 rounded-t" />
          <Skeleton className="h-[34%] w-9 rounded-t" />
          <Skeleton className="h-[68%] w-9 rounded-t" />
        </div>
      </div>
    )
  }

  const heavyPct = Math.round(topology.policy.heavy_load_threshold * 100)
  const safetyPct = Math.round(topology.policy.transfer_safety_limit * 100)
  const overloadPct = Math.round(topology.policy.overload_threshold * 100)

  const feederItems = topology.feeders.map((f) => ({
    id: f.feeder_id,
    name: f.label,
    loadKw: f.derived_load_kw,
    ratedKw: f.rated_capacity_kw,
    ratePct: f.load_rate * 100,
    status: f.load_status,
    highlighted: highlightIds.has(f.feeder_id),
    selected: selectedId === f.feeder_id,
  }))

  const transformerItems = topology.nodes
    .filter((n) => n.node_type === 'DistributionTransformer')
    .map((t) => ({
      id: t.id,
      name: t.label,
      loadKw: t.is_energized ? (t.current_load_kw ?? 0) : 0,
      ratedKw: t.rated_capacity_kw ?? 1,
      ratePct: t.is_energized ? (t.load_rate ?? 0) * 100 : 0,
      status: t.load_status ?? 'Normal',
      highlighted: highlightIds.has(t.id),
      selected: selectedId === t.id,
      deEnergized: t.is_energized === false,
    }))

  return (
    <div className="panel-surface flex h-full flex-col overflow-hidden rounded-md">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-border bg-slate-50/70 px-3.5 py-1.5">
        <div className="flex min-w-0 items-baseline gap-2">
          <h2 className="text-xs font-semibold text-foreground">实时动态负荷校核</h2>
          <span className="hidden truncate text-[11.5px] text-slate-500 xl:inline">
            带电配变聚合
          </span>
        </div>
        <Tabs value={tab} onValueChange={(v) => setTab(v as 'feeders' | 'transformers')}>
          <TabsList className="h-7 rounded border border-slate-200/90 bg-white p-0.5">
            <TabsTrigger value="feeders" className="h-6 rounded-[3px] px-2.5 text-[11px]">
              馈线 ({feederItems.length})
            </TabsTrigger>
            <TabsTrigger value="transformers" className="h-6 rounded-[3px] px-2.5 text-[11px]">
              配变 ({transformerItems.length})
            </TabsTrigger>
          </TabsList>
        </Tabs>
      </div>
      <div className="min-h-0 flex-1 px-2.5 py-1.5">
        <Tabs value={tab} className="h-full">
          <TabsContent value="feeders" className="mt-0 h-full">
            <LoadBarChart
              items={feederItems}
              heavyPct={heavyPct}
              safetyPct={safetyPct}
              overloadPct={overloadPct}
              onBarClick={onSelectEntity}
            />
          </TabsContent>
          <TabsContent value="transformers" className="mt-0 h-full">
            <LoadBarChart
              items={transformerItems}
              heavyPct={heavyPct}
              safetyPct={safetyPct}
              overloadPct={overloadPct}
              onBarClick={onSelectEntity}
            />
          </TabsContent>
        </Tabs>
      </div>
    </div>
  )
}
