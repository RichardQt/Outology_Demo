import { useCallback, useEffect, useRef, useState } from 'react'
import { AlertTriangle, Lock, RefreshCw, ShieldAlert } from 'lucide-react'
import { AgentPanel, type FeedItem } from '@/components/agent/AgentPanel'
import { GridCanvas, type ViewMode } from '@/components/graph/GridCanvas'
import { FeederLoadChart } from '@/components/inspector/FeederLoadChart'
import { NodeInspector } from '@/components/inspector/NodeInspector'
import { TopHeader } from '@/components/layout/TopHeader'
import { TextWithEntityChips } from '@/components/shared/EntityChip'
import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert'
import { Button } from '@/components/ui/button'
import {
  ApiError,
  fetchHealth,
  fetchOntology,
  fetchQuestions,
  fetchTopology,
  postChat,
  postSimulate,
  runAllQuestions,
  runQuestion,
} from '@/lib/api'
import type {
  GraphHighlightOut,
  HealthResponse,
  OntologyResponse,
  QuestionId,
  QuestionMetaOut,
  RunAllQuestionsResponse,
  TopologyResponse,
} from '@/types/api'

function nextId(prefix: string): string {
  return `${prefix}-${Date.now()}-${Math.random().toString(36).slice(2, 7)}`
}

export default function App() {
  const [health, setHealth] = useState<HealthResponse | null>(null)
  const [ontology, setOntology] = useState<OntologyResponse | null>(null)
  const [baselineTopology, setBaselineTopology] = useState<TopologyResponse | null>(null)
  const [topology, setTopology] = useState<TopologyResponse | null>(null)
  const [questions, setQuestions] = useState<QuestionMetaOut[]>([])

  const [viewMode, setViewMode] = useState<ViewMode>(() => {
    if (typeof window !== 'undefined') {
      const param = new URLSearchParams(window.location.search).get('view')
      if (param === 'tbox' || param === 'abox') return param
    }
    return 'abox'
  })
  const [selectedId, setSelectedId] = useState<string | null>(null)
  const [highlight, setHighlight] = useState<GraphHighlightOut | null>(null)
  const [focusedEntities, setFocusedEntities] = useState<string[]>([])

  const [switchOverrides, setSwitchOverrides] = useState<Record<string, boolean>>({})
  const [faultedEquipment, setFaultedEquipment] = useState<string[]>([])
  const [isolatedEquipment, setIsolatedEquipment] = useState<string[]>([])

  const [activeQuestionId, setActiveQuestionId] = useState<QuestionId | null>(null)
  const [runningQuestionId, setRunningQuestionId] = useState<QuestionId | 'all' | null>(null)
  const [runAllResult, setRunAllResult] = useState<RunAllQuestionsResponse | null>(null)
  const [feed, setFeed] = useState<FeedItem[]>([])
  const [isChatting, setIsChatting] = useState(false)
  const [isSimulating, setIsSimulating] = useState(false)
  const [initError, setInitError] = useState<string | null>(null)
  const [loadingInit, setLoadingInit] = useState(true)

  const focusTimerRef = useRef<number | null>(null)

  // 渐进式并发注水：轻量接口（health / questions / ontology）一返回即刻渲染，避免被 OWL-RL 闭包阻塞造成首屏跳动
  const loadInitialData = useCallback(async () => {
    setLoadingInit(true)
    setInitError(null)
    try {
      await Promise.all([
        fetchHealth().then(setHealth),
        fetchOntology().then(setOntology),
        fetchQuestions().then(setQuestions),
        fetchTopology().then((topo) => {
          setBaselineTopology(topo)
          setTopology(topo)
        }),
      ])
    } catch (err) {
      const msg =
        err instanceof ApiError ? err.detail : '无法连接后端服务（请确认 run_server.py 已启动）'
      setInitError(msg)
    } finally {
      setLoadingInit(false)
    }
  }, [])

  useEffect(() => {
    void loadInitialData()
    return () => {
      if (focusTimerRef.current !== null) {
        window.clearTimeout(focusTimerRef.current)
      }
    }
  }, [loadInitialData])

  const handleFocusEntities = useCallback((entities: string[]) => {
    setFocusedEntities(entities)
    if (entities.length === 1) {
      setSelectedId(entities[0])
    }
    if (focusTimerRef.current !== null) {
      window.clearTimeout(focusTimerRef.current)
    }
    focusTimerRef.current = window.setTimeout(() => {
      setFocusedEntities([])
    }, 4500)
  }, [])

  const handleResetBaseline = useCallback(async () => {
    setIsSimulating(true)
    try {
      const fresh = await fetchTopology()
      setBaselineTopology(fresh)
      setTopology(fresh)
      setSwitchOverrides({})
      setFaultedEquipment([])
      setIsolatedEquipment([])
      setHighlight(null)
      setFocusedEntities([])
      setActiveQuestionId(null)
      setSelectedId(null)
      setViewMode('abox')
    } catch (err) {
      const detail = err instanceof ApiError ? err.detail : '恢复基线失败'
      setFeed((prev) => [
        ...prev,
        {
          id: nextId('err'),
          kind: 'error',
          title: '恢复基线失败',
          prompt: 'GET /api/topology',
          answer: detail,
          proofTrace: [],
          errorStatus: err instanceof ApiError ? err.status : undefined,
        },
      ])
    } finally {
      setIsSimulating(false)
    }
  }, [])

  const runSimulation = useCallback(
    async (
      nextOverrides: Record<string, boolean>,
      nextFaults: string[],
      nextIsolated: string[],
      actionLabel: string,
    ) => {
      setIsSimulating(true)
      try {
        const res = await postSimulate({
          switch_overrides: nextOverrides,
          faulted_equipment: nextFaults,
          isolated_equipment: nextIsolated,
        })
        setTopology(res)
        setSwitchOverrides(nextOverrides)
        setFaultedEquipment(nextFaults)
        setIsolatedEquipment(nextIsolated)
        setActiveQuestionId(null)
        setViewMode('abox')
        const nextHl: GraphHighlightOut = {
          view_hint: 'abox',
          de_energized_nodes: [
            ...res.outage.de_energized_segments,
            ...res.outage.de_energized_transformers,
            ...res.outage.affected_customers.map((c) => c.customer_id),
          ],
          overloaded_nodes: res.nodes
            .filter((n) => n.load_status === 'Overloaded')
            .map((n) => n.id),
          heavyload_nodes: res.feeders
            .filter((f) => f.load_status === 'HeavyLoad')
            .map((f) => f.feeder_id),
          suspect_nodes: [...res.faulted_equipment],
          locked_nodes: res.nodes.filter((n) => n.is_maintenance_locked).map((n) => n.id),
          transfer_nodes: Object.entries(nextOverrides)
            .filter(([, v]) => v)
            .map(([k]) => k),
          transfer_edges: [],
          vip_alert_nodes: Array.from(
            new Set(
              res.outage.affected_customers
                .filter((c) => c.is_important)
                .flatMap((c) => [c.transformer_id, c.customer_id]),
            ),
          ),
          switch_overrides_applied: nextOverrides,
        }
        setHighlight(nextHl)

        const feederSummary = res.feeders
          .map(
            (f) =>
              `${f.feeder_id}=${Math.round(f.derived_load_kw)}kW(${(f.load_rate * 100).toFixed(1)}%, ${f.load_status})`,
          )
          .join('；')
        const warnParts: string[] = []
        if (res.outage.critical_alerts.length > 0) {
          warnParts.push(`保电告警：${res.outage.critical_alerts.join('；')}`)
        }
        if (res.loop_warnings.length > 0) {
          warnParts.push(`合环告警：${res.loop_warnings.join('；')}`)
        }
        if (res.lock_violations.length > 0) {
          warnParts.push(`闭锁违规：${res.lock_violations.join('；')}`)
        }

        setFeed((prev) => [
          ...prev,
          {
            id: nextId('sim'),
            kind: 'simulate',
            title: 'What-if 交互推演',
            prompt: actionLabel,
            answer: `推演完成：当前停电 ${res.outage.total_affected_households} 户；各馈线动态负荷：${feederSummary}。${warnParts.length > 0 ? warnParts.join('；') + '。' : '无合环及闭锁违规。'}`,
            proofTrace: res.proof_trace,
            highlight: nextHl,
            topologySnapshot: res,
          },
        ])
      } catch (err) {
        const detail = err instanceof ApiError ? err.detail : '推演请求失败'
        setFeed((prev) => [
          ...prev,
          {
            id: nextId('err'),
            kind: 'error',
            title: 'What-if 推演被拒绝',
            prompt: actionLabel,
            answer: detail,
            proofTrace: [],
            errorStatus: err instanceof ApiError ? err.status : undefined,
          },
        ])
      } finally {
        setIsSimulating(false)
      }
    },
    [],
  )

  const handleToggleSwitch = useCallback(
    (switchId: string, nextClosed: boolean) => {
      const nextOverrides = { ...switchOverrides }
      const baseClosed = baselineTopology?.switch_states[switchId]
      if (baseClosed === nextClosed) {
        delete nextOverrides[switchId]
      } else {
        nextOverrides[switchId] = nextClosed
      }
      void runSimulation(
        nextOverrides,
        faultedEquipment,
        isolatedEquipment,
        `人工变位开关 ${switchId} → ${nextClosed ? '闭合' : '断开'}`,
      )
    },
    [switchOverrides, baselineTopology, faultedEquipment, isolatedEquipment, runSimulation],
  )

  const handleToggleFault = useCallback(
    (equipmentId: string, nextFaulted: boolean) => {
      const nextFaults = nextFaulted
        ? Array.from(new Set([...faultedEquipment, equipmentId]))
        : faultedEquipment.filter((id) => id !== equipmentId)
      void runSimulation(
        switchOverrides,
        nextFaults,
        isolatedEquipment,
        `${nextFaulted ? '注入故障' : '清除故障'}：${equipmentId}`,
      )
    },
    [switchOverrides, faultedEquipment, isolatedEquipment, runSimulation],
  )

  const handleRunQuestion = useCallback(async (qid: QuestionId) => {
    setRunningQuestionId(qid)
    try {
      const res = await runQuestion(qid, true)
      setActiveQuestionId(qid)
      setViewMode(res.highlight.view_hint)
      setHighlight(res.highlight)
      setFocusedEntities([])
      if (res.topology_snapshot) {
        setTopology(res.topology_snapshot)
        setSwitchOverrides(res.highlight.switch_overrides_applied ?? {})
        setFaultedEquipment(res.topology_snapshot.faulted_equipment)
        setIsolatedEquipment(res.topology_snapshot.isolated_equipment)
      }
      setFeed((prev) => [
        ...prev,
        {
          id: nextId(qid),
          kind: 'question',
          questionId: qid,
          title: `${qid.toUpperCase()} · ${res.title}`,
          prompt: res.prompt,
          answer: res.answer,
          structuredResult: res.structured_result,
          proofTrace: res.proof_trace,
          highlight: res.highlight,
          topologySnapshot: res.topology_snapshot,
        },
      ])
    } catch (err) {
      const detail = err instanceof ApiError ? err.detail : '验证题执行失败'
      setFeed((prev) => [
        ...prev,
        {
          id: nextId('err'),
          kind: 'error',
          title: `验证题 ${qid.toUpperCase()} 执行失败`,
          prompt: `POST /api/questions/${qid}`,
          answer: detail,
          proofTrace: [],
          errorStatus: err instanceof ApiError ? err.status : undefined,
        },
      ])
    } finally {
      setRunningQuestionId(null)
    }
  }, [])

  const handleRunAll = useCallback(async () => {
    setRunningQuestionId('all')
    try {
      const res = await runAllQuestions(false)
      setRunAllResult(res)
    } catch (err) {
      const detail = err instanceof ApiError ? err.detail : '全量验证执行失败'
      setFeed((prev) => [
        ...prev,
        {
          id: nextId('err'),
          kind: 'error',
          title: '全量验证失败',
          prompt: 'POST /api/questions/run-all',
          answer: detail,
          proofTrace: [],
          errorStatus: err instanceof ApiError ? err.status : undefined,
        },
      ])
    } finally {
      setRunningQuestionId(null)
    }
  }, [])

  const handleSendChat = useCallback(async (question: string) => {
    setIsChatting(true)
    try {
      const res = await postChat({ question, include_topology: true })
      setActiveQuestionId(null)
      setViewMode(res.highlight.view_hint)
      setHighlight(res.highlight)
      setFocusedEntities([])
      if (res.topology_snapshot) {
        setTopology(res.topology_snapshot)
        setSwitchOverrides(res.highlight.switch_overrides_applied ?? {})
        setFaultedEquipment(res.topology_snapshot.faulted_equipment)
        setIsolatedEquipment(res.topology_snapshot.isolated_equipment)
      }
      setFeed((prev) => [
        ...prev,
        {
          id: nextId('chat'),
          kind: 'chat',
          title: '自然语言推理',
          prompt: res.question,
          answer: res.answer,
          translatorMode: res.translator_mode,
          translatorNote: res.translator_note,
          llmModel: res.llm_model,
          llmThinkingEnabled: res.llm_thinking_enabled,
          parsedQuery: res.parsed_query,
          structuredResult: res.structured_result,
          proofTrace: res.proof_trace,
          highlight: res.highlight,
          topologySnapshot: res.topology_snapshot,
        },
      ])
    } catch (err) {
      const detail = err instanceof ApiError ? err.detail : '自然语言推理请求失败'
      setFeed((prev) => [
        ...prev,
        {
          id: nextId('err'),
          kind: 'error',
          title: '自然语言请求校验未通过',
          prompt: question,
          answer: detail,
          proofTrace: [],
          errorStatus: err instanceof ApiError ? err.status : undefined,
        },
      ])
    } finally {
      setIsChatting(false)
    }
  }, [])

  const handleApplySnapshot = useCallback((item: FeedItem) => {
    if (item.highlight) {
      setViewMode(item.highlight.view_hint)
      setHighlight(item.highlight)
      setSwitchOverrides(item.highlight.switch_overrides_applied ?? {})
    }
    if (item.topologySnapshot) {
      setTopology(item.topologySnapshot)
      setFaultedEquipment(item.topologySnapshot.faulted_equipment)
      setIsolatedEquipment(item.topologySnapshot.isolated_equipment)
    }
    setFocusedEntities([])
  }, [])

  const hasActiveScenario =
    activeQuestionId !== null ||
    Object.keys(switchOverrides).length > 0 ||
    faultedEquipment.length > 0 ||
    isolatedEquipment.length > 0 ||
    highlight !== null

  const vipAlerts = topology?.outage.critical_alerts ?? []
  const loopWarnings = topology?.loop_warnings ?? []
  const lockViolations = topology?.lock_violations ?? []

  return (
    <div className="flex min-h-dvh flex-col bg-background text-foreground lg:h-dvh lg:overflow-hidden">
      <TopHeader
        health={health}
        viewMode={viewMode}
        hasActiveScenario={hasActiveScenario}
        isBusy={isSimulating || isChatting || runningQuestionId !== null}
        onViewModeChange={(mode) => {
          setViewMode(mode)
          setSelectedId(null)
        }}
        onResetBaseline={handleResetBaseline}
      />

      <main className="mx-auto flex min-h-0 w-full max-w-[1680px] flex-1 flex-col gap-2.5 overflow-y-auto px-4 py-2.5 lg:overflow-hidden">
        {/* 连接失败告警 */}
        {initError && (
          <Alert className="border-red-200 bg-red-50 text-red-900 shadow-2xs">
            <AlertTriangle className="h-4 w-4 text-red-600" />
            <AlertTitle className="flex items-center justify-between text-xs font-semibold">
              <span>后端初始化加载失败</span>
              <Button
                size="sm"
                variant="outline"
                className="h-6 gap-1 bg-white text-[11px]"
                onClick={loadInitialData}
              >
                <RefreshCw className="h-3 w-3" />
                重试
              </Button>
            </AlertTitle>
            <AlertDescription className="text-xs text-red-800">{initError}</AlertDescription>
          </Alert>
        )}

        {/* 动态运行态关键告警条（紧凑单行流布局，避免过度挤压画布，点击芯片可聚焦） */}
        {(vipAlerts.length > 0 || loopWarnings.length > 0 || lockViolations.length > 0) && (
          <div className="flex shrink-0 flex-col gap-1.5" role="region" aria-label="运行态告警">
            {vipAlerts.length > 0 && (
              <div
                role="alert"
                className="flex items-start gap-2 rounded-md border border-red-200/95 bg-red-50/90 px-3 py-1.5 text-xs leading-snug text-red-950"
              >
                <ShieldAlert className="mt-0.5 h-3.5 w-3.5 shrink-0 text-red-600" />
                <div className="min-w-0 flex-1">
                  <span className="mr-1.5 font-semibold text-red-900">
                    重要用户保电告警（R6）：
                  </span>
                  <TextWithEntityChips
                    text={vipAlerts.join('；')}
                    onFocus={handleFocusEntities}
                  />
                </div>
              </div>
            )}
            {loopWarnings.length > 0 && (
              <div
                role="alert"
                className="flex items-start gap-2 rounded-md border border-amber-200/95 bg-amber-50/90 px-3 py-1.5 text-xs leading-snug text-amber-950"
              >
                <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0 text-amber-600" />
                <div className="min-w-0 flex-1">
                  <span className="mr-1.5 font-semibold text-amber-900">
                    合环并列风险告警（R1/R5）：
                  </span>
                  <TextWithEntityChips
                    text={loopWarnings.join('；')}
                    onFocus={handleFocusEntities}
                  />
                </div>
              </div>
            )}
            {lockViolations.length > 0 && (
              <div
                role="alert"
                className="flex items-start gap-2 rounded-md border border-violet-200/95 bg-violet-50/90 px-3 py-1.5 text-xs leading-snug text-violet-950"
              >
                <Lock className="mt-0.5 h-3.5 w-3.5 shrink-0 text-violet-600" />
                <div className="min-w-0 flex-1">
                  <span className="mr-1.5 font-semibold text-violet-900">
                    Active 检修闭锁违规（R7）：
                  </span>
                  <TextWithEntityChips
                    text={lockViolations.join('；')}
                    onFocus={handleFocusEntities}
                  />
                </div>
              </div>
            )}
          </div>
        )}

        {/* 主工作台：左 8 列（图谱 + 底部等高双仪表面板） / 右 4 列（验证题 + Agent 推理面板） */}
        <div className="grid min-h-0 flex-1 grid-cols-1 gap-3 lg:grid-cols-12">
          <div className="flex min-h-0 flex-col gap-3 lg:col-span-8">
            <div className="min-h-[300px] flex-1 lg:min-h-[260px]">
              <GridCanvas
                viewMode={viewMode}
                topology={topology}
                ontology={ontology}
                highlight={highlight}
                selectedId={selectedId}
                focusedEntities={focusedEntities}
                onSelect={setSelectedId}
              />
            </div>

            <div className="grid shrink-0 grid-cols-1 gap-3 md:h-[246px] md:grid-cols-12">
              <div className="min-h-[246px] md:col-span-5 md:h-full md:min-h-0 xl:col-span-6">
                <FeederLoadChart
                  topology={topology}
                  highlight={highlight}
                  selectedId={selectedId}
                  onSelectEntity={(id) => {
                    setViewMode('abox')
                    setSelectedId(id)
                  }}
                />
              </div>
              <div className="min-h-[246px] md:col-span-7 md:h-full md:min-h-0 xl:col-span-6">
                <NodeInspector
                  viewMode={viewMode}
                  topology={topology}
                  ontology={ontology}
                  selectedId={selectedId}
                  isSimulating={isSimulating || loadingInit}
                  onSelect={setSelectedId}
                  onToggleSwitch={handleToggleSwitch}
                  onToggleFault={handleToggleFault}
                />
              </div>
            </div>
          </div>

          <div className="min-h-[540px] lg:col-span-4 lg:min-h-0">
            <AgentPanel
              questions={questions}
              activeQuestionId={activeQuestionId}
              runningQuestionId={runningQuestionId}
              runAllResult={runAllResult}
              feed={feed}
              isChatting={isChatting}
              onRunQuestion={handleRunQuestion}
              onRunAll={handleRunAll}
              onCloseRunAll={() => setRunAllResult(null)}
              onClearFeed={() => setFeed([])}
              onSendChat={handleSendChat}
              onApplySnapshot={handleApplySnapshot}
              onFocusEntities={handleFocusEntities}
            />
          </div>
        </div>
      </main>
    </div>
  )
}
