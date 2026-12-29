import { useEffect, useRef, useState } from 'react'
import { RotateCcw } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Separator } from '@/components/ui/separator'
import { Skeleton } from '@/components/ui/skeleton'
import { Tabs, TabsList, TabsTrigger } from '@/components/ui/tabs'
import type { ViewMode } from '@/components/graph/GridCanvas'
import type { HealthResponse } from '@/types/api'

interface TopHeaderProps {
  health: HealthResponse | null
  viewMode: ViewMode
  hasActiveScenario: boolean
  isBusy: boolean
  onViewModeChange: (mode: ViewMode) => void
  onResetBaseline: () => void
}

export function TopHeader({
  health,
  viewMode,
  hasActiveScenario,
  isBusy,
  onViewModeChange,
  onResetBaseline,
}: TopHeaderProps) {
  const [policyOpen, setPolicyOpen] = useState(false)
  const policyWrapRef = useRef<HTMLDivElement | null>(null)

  const heavyPct = health ? Math.round(health.policy.heavy_load_threshold * 100) : 80
  const safetyPct = health ? Math.round(health.policy.transfer_safety_limit * 100) : 90
  const overloadPct = health ? Math.round(health.policy.overload_threshold * 100) : 100

  useEffect(() => {
    if (!policyOpen) return
    const onPointerDown = (e: MouseEvent) => {
      if (policyWrapRef.current && !policyWrapRef.current.contains(e.target as Node)) {
        setPolicyOpen(false)
      }
    }
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') setPolicyOpen(false)
    }
    document.addEventListener('mousedown', onPointerDown)
    window.addEventListener('keydown', onKeyDown)
    return () => {
      document.removeEventListener('mousedown', onPointerDown)
      window.removeEventListener('keydown', onKeyDown)
    }
  }, [policyOpen])

  return (
    <header className="sticky top-0 z-20 border-b border-border bg-card">
      <div className="mx-auto flex max-w-[1680px] flex-wrap items-center justify-between gap-x-4 gap-y-2 px-4 py-2">
        {/* 标题与运行态标识：纯排版层级，去图标盒与彩色胶囊 */}
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-2.5">
            <h1 className="text-sm font-semibold tracking-tight text-foreground">
              配电网本体模型与知识推理工作台
            </h1>
            <span className="inline-flex items-center gap-1.5 font-mono text-[11.5px] text-slate-600">
              <span
                className={
                  hasActiveScenario
                    ? 'h-1.5 w-1.5 rounded-full bg-amber-500'
                    : 'h-1.5 w-1.5 rounded-full bg-emerald-600'
                }
              />
              {hasActiveScenario ? '推演态' : '基线态'}
            </span>
          </div>
          <p className="mt-0.5 flex flex-wrap items-center gap-x-1.5 gap-y-0.5 text-[11.5px] text-slate-500">
            <span className="whitespace-nowrap">OWL 2 (rdflib + owlrl)</span>
            <span aria-hidden="true" className="text-slate-300">
              /
            </span>
            <span className="whitespace-nowrap">规则引擎 R1–R9</span>
            <span aria-hidden="true" className="text-slate-300">
              /
            </span>
            <span className="whitespace-nowrap">神经符号解耦</span>
          </p>
        </div>

        {/* 视图切换：ABox 拓扑 vs TBox 本体（支持窄屏与大字号换行） */}
        <Tabs value={viewMode} onValueChange={(v) => onViewModeChange(v as ViewMode)}>
          <TabsList className="h-auto min-h-9 max-w-full flex-wrap rounded-md border border-slate-200/90 bg-slate-100/90 p-0.5 sm:min-h-7">
            <TabsTrigger value="abox" className="rounded-[4px] px-3 text-xs">
              配网拓扑 (ABox)
            </TabsTrigger>
            <TabsTrigger value="tbox" className="rounded-[4px] px-3 text-xs">
              本体模型 (TBox)
            </TabsTrigger>
          </TabsList>
        </Tabs>

        {/* 系统状态遥测、可点击阈值说明与基线重置 */}
        <div className="flex flex-wrap items-center gap-2.5">
          {health ? (
            <div className="hidden items-center gap-2 font-mono text-[11.5px] tabular-nums text-slate-600 sm:flex">
              <span>{health.ontology_classes} 类</span>
              <span className="text-slate-300">·</span>
              <span>
                {health.base_triples}→{health.inferred_triples} 三元组
              </span>
              <span className="text-slate-300">·</span>
              <span>
                {health.llm_configured
                  ? `大模型: ${health.llm_model ?? '已配置'}${
                      health.llm_thinking_enabled === false
                        ? '（思考已关）'
                        : health.llm_thinking_enabled === true
                          ? '（思考已开）'
                          : ''
                    }`
                  : '本地解析（未用大模型）'}
              </span>
            </div>
          ) : (
            <div className="hidden items-center gap-2 sm:flex" aria-hidden="true">
              <Skeleton className="h-4 w-44 rounded" />
            </div>
          )}

          <div ref={policyWrapRef} className="relative">
            <Button
              type="button"
              variant={policyOpen ? 'secondary' : 'ghost'}
              size="sm"
              aria-expanded={policyOpen}
              aria-controls="policy-assumptions-popover"
              className="h-7 px-2 text-xs text-slate-600 hover:bg-slate-100 hover:text-slate-900"
              onClick={() => setPolicyOpen((open) => !open)}
            >
              阈值假设
            </Button>
            {policyOpen && (
              <div
                id="policy-assumptions-popover"
                role="dialog"
                aria-label="可配置工程策略假设"
                className="float-surface absolute right-0 z-30 mt-1.5 w-72 rounded-md border border-slate-200 bg-white p-3 text-xs leading-relaxed text-slate-700"
              >
                <div className="font-semibold text-slate-900">可配置工程策略假设（非物理常数）</div>
                <dl className="mt-2 space-y-1.5 font-mono text-[11.5px] tabular-nums">
                  <div className="flex items-center justify-between">
                    <dt className="font-sans text-slate-500">重载预警线</dt>
                    <dd className="font-semibold text-amber-700">≥ {heavyPct}%</dd>
                  </div>
                  <div className="flex items-center justify-between">
                    <dt className="font-sans text-slate-500">转供安全假设线（预留 N-1）</dt>
                    <dd className="font-semibold text-blue-700">≤ {safetyPct}%</dd>
                  </div>
                  <div className="flex items-center justify-between">
                    <dt className="font-sans text-slate-500">过载判定线</dt>
                    <dd className="font-semibold text-red-700">≥ {overloadPct}%</dd>
                  </div>
                </dl>
              </div>
            )}
          </div>

          <Separator
            orientation="vertical"
            className="h-4 bg-slate-200 data-vertical:self-center"
          />

          <Button
            variant={hasActiveScenario ? 'default' : 'outline'}
            size="sm"
            className="h-7 gap-1.5 rounded-md px-2.5 text-xs"
            disabled={isBusy}
            onClick={onResetBaseline}
          >
            <RotateCcw className="h-3 w-3" />
            恢复基线
          </Button>
        </div>
      </div>
    </header>
  )
}
