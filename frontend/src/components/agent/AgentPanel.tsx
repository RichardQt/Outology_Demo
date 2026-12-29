import { useEffect, useRef, useState } from 'react'
import { AlertCircle, Loader2 } from 'lucide-react'
import {
  Accordion,
  AccordionContent,
  AccordionItem,
  AccordionTrigger,
} from '@/components/ui/accordion'
import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { ScrollArea } from '@/components/ui/scroll-area'
import type {
  AgentQueryPlan,
  GraphHighlightOut,
  ProofStepOut,
  QuestionId,
  QuestionMetaOut,
  RunAllQuestionsResponse,
  TopologyResponse,
} from '@/types/api'
import { AnswerView } from './AnswerView'
import { BenchmarkBar } from './BenchmarkBar'
import { ProofTraceList } from './ProofTraceList'

export interface FeedItem {
  id: string
  kind: 'question' | 'chat' | 'simulate' | 'error'
  questionId?: QuestionId
  title: string
  prompt: string
  answer: string
  translatorMode?: 'llm_translator' | 'local_parser'
  translatorNote?: string | null
  llmModel?: string | null
  llmThinkingEnabled?: boolean | null
  parsedQuery?: AgentQueryPlan
  structuredResult?: Record<string, unknown>
  proofTrace: ProofStepOut[]
  highlight?: GraphHighlightOut
  topologySnapshot?: TopologyResponse | null
  errorStatus?: number
}

interface AgentPanelProps {
  questions: QuestionMetaOut[]
  activeQuestionId: QuestionId | null
  runningQuestionId: QuestionId | 'all' | null
  runAllResult: RunAllQuestionsResponse | null
  feed: FeedItem[]
  isChatting: boolean
  onRunQuestion: (qid: QuestionId) => void
  onRunAll: () => void
  onCloseRunAll: () => void
  onClearFeed: () => void
  onSendChat: (question: string) => void
  onApplySnapshot: (item: FeedItem) => void
  onFocusEntities: (entities: string[]) => void
}

const SAMPLE_PROMPTS = [
  'S1 断开后哪些配变失电？',
  '当前哪些设备过载？如何减载转供？',
  '能否通过 L2 直接转供至馈线 Z？',
  '本体模型定义了哪些核心类和规则？',
]

export function AgentPanel({
  questions,
  activeQuestionId,
  runningQuestionId,
  runAllResult,
  feed,
  isChatting,
  onRunQuestion,
  onRunAll,
  onCloseRunAll,
  onClearFeed,
  onSendChat,
  onApplySnapshot,
  onFocusEntities,
}: AgentPanelProps) {
  const [input, setInput] = useState('')
  const inputRef = useRef<HTMLInputElement | null>(null)
  const scrollWrapRef = useRef<HTMLDivElement | null>(null)
  const latestCardRef = useRef<HTMLDivElement | null>(null)

  const isRunningSingleQuestion = runningQuestionId !== null && runningQuestionId !== 'all'
  const isComputingTurn = isChatting || isRunningSingleQuestion

  useEffect(() => {
    const viewport = scrollWrapRef.current?.querySelector(
      '[data-slot="scroll-area-viewport"]',
    ) as HTMLElement | null
    if (!viewport) return
    if (latestCardRef.current) {
      const targetTop = Math.max(0, latestCardRef.current.offsetTop - 8)
      viewport.scrollTo({ top: targetTop, behavior: 'smooth' })
    } else {
      viewport.scrollTo({ top: 0 })
    }
  }, [feed.length, isComputingTurn])

  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key !== '/' || e.metaKey || e.ctrlKey || e.altKey) return
      const active = document.activeElement
      if (
        active instanceof HTMLInputElement ||
        active instanceof HTMLTextAreaElement ||
        (active instanceof HTMLElement && active.isContentEditable)
      ) {
        return
      }
      e.preventDefault()
      inputRef.current?.focus()
    }
    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
  }, [])

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault()
    const trimmed = input.trim()
    if (!trimmed || isChatting) return
    onSendChat(trimmed)
    setInput('')
  }

  return (
    <div className="panel-surface flex h-full flex-col overflow-hidden rounded-md">
      {/* 顶部：5 道验证题快捷区 */}
      <BenchmarkBar
        questions={questions}
        activeQuestionId={activeQuestionId}
        runningQuestionId={runningQuestionId}
        runAllResult={runAllResult}
        hasFeed={feed.length > 0}
        onRunQuestion={onRunQuestion}
        onRunAll={onRunAll}
        onCloseRunAll={onCloseRunAll}
        onClearFeed={onClearFeed}
      />

      {/* 中部：推理记录（无 AI 宣传空状态，仅保留朴素工程查询列表） */}
      <div ref={scrollWrapRef} className="flex min-h-0 flex-1 flex-col overflow-hidden">
        <ScrollArea className="h-full px-3.5 py-3">
          {feed.length === 0 && !isComputingTurn ? (
            <div className="space-y-3 py-1">
              <div className="space-y-1">
                <div className="text-xs font-semibold text-slate-800">推理输出记录</div>
                <p className="text-xs leading-relaxed text-slate-600">
                  选择上方 Q1–Q5 基准题或输入调度查询。自然语言仅解析为受控结构化计划，全部拓扑与负荷数值由 OWL-RL 及规则 R1–R9 实算。
                </p>
              </div>

              <div className="space-y-1.5">
                <div className="text-[11.5px] font-medium text-slate-600">常用查询示例</div>
                <div className="divide-y divide-slate-200/80 overflow-hidden rounded border border-slate-200/90 bg-slate-50/40">
                  {SAMPLE_PROMPTS.map((text) => (
                    <button
                      key={text}
                      type="button"
                      disabled={isChatting}
                      onClick={() => onSendChat(text)}
                      className="flex w-full cursor-pointer items-center justify-between px-3 py-2 text-left text-xs text-slate-700 transition-colors hover:bg-white hover:text-slate-950 disabled:pointer-events-none disabled:opacity-50"
                    >
                      <span>{text}</span>
                    </button>
                  ))}
                </div>
              </div>
            </div>
          ) : (
            <div className="space-y-3">
              {feed.map((item, idx) => {
                const isLatest = idx === feed.length - 1 && !isComputingTurn
                if (item.kind === 'error') {
                  return (
                    <div
                      key={item.id}
                      ref={isLatest ? latestCardRef : undefined}
                      className="space-y-1.5"
                    >
                      <div className="rounded border border-slate-200 bg-slate-50 px-3 py-1.5 text-xs text-slate-700">
                        {item.prompt}
                      </div>
                      <Alert className="rounded border-red-200 bg-red-50/80 text-red-900">
                        <AlertCircle className="h-4 w-4 text-red-600" />
                        <AlertTitle className="text-xs font-semibold">
                          {item.title}
                          {item.errorStatus ? ` (HTTP ${item.errorStatus})` : ''}
                        </AlertTitle>
                        <AlertDescription className="text-xs text-red-800">
                          {item.answer}
                        </AlertDescription>
                      </Alert>
                    </div>
                  )
                }

                return (
                  <article
                    key={item.id}
                    ref={isLatest ? latestCardRef : undefined}
                    className="divide-y divide-slate-200/85 overflow-hidden rounded-md border border-slate-200/95 bg-white"
                  >
                    {/* 1. 记录顶栏 */}
                    <header className="flex items-center justify-between gap-2 bg-slate-50/75 px-3.5 py-1.5">
                      <div className="flex min-w-0 flex-wrap items-center gap-2">
                        <h3 className="truncate text-xs font-semibold text-slate-900">
                          {item.title}
                        </h3>
                        {item.translatorMode === 'llm_translator' ? (
                          <span className="inline-flex items-center gap-1 rounded border border-blue-200 bg-blue-50 px-1.5 py-0.5 font-mono text-[10.5px] font-medium text-blue-800">
                            大模型 · {item.llmModel ?? 'LLM'}
                            {item.llmThinkingEnabled === false
                              ? ' · 思考已关'
                              : item.llmThinkingEnabled === true
                                ? ' · 思考已开'
                                : ''}
                          </span>
                        ) : item.translatorMode === 'local_parser' ? (
                          <span className="rounded border border-slate-200 bg-white px-1.5 py-0.5 text-[10.5px] text-slate-600">
                            本地规则解析（未用大模型）
                          </span>
                        ) : item.kind === 'question' ? (
                          <span className="rounded border border-slate-200 bg-white px-1.5 py-0.5 text-[10.5px] text-slate-600">
                            规则引擎直算（未用大模型）
                          </span>
                        ) : (
                          <span className="rounded border border-slate-200 bg-white px-1.5 py-0.5 text-[10.5px] text-slate-600">
                            规则引擎推演（未用大模型）
                          </span>
                        )}
                      </div>
                      {(item.topologySnapshot || item.highlight) && (
                        <Button
                          variant="ghost"
                          size="sm"
                          className="h-6 shrink-0 rounded px-2 text-xs font-medium text-blue-700 hover:bg-white hover:text-blue-800"
                          onClick={() => onApplySnapshot(item)}
                        >
                          同步画布
                        </Button>
                      )}
                    </header>

                    {/* 2. 查询输入 */}
                    <div className="bg-slate-50/35 px-3.5 py-2">
                      <p className="text-xs leading-relaxed text-slate-700">{item.prompt}</p>
                    </div>

                    {/* 3. 引擎实算结论 */}
                    <div className="space-y-2 bg-white px-3.5 py-2.5">
                      <div className="flex items-baseline justify-between gap-2">
                        <span className="text-xs font-semibold text-slate-900">实算结论</span>
                        <span className="font-mono text-[11px] text-slate-500">
                          OWL-RL + R1–R9
                        </span>
                      </div>
                      <AnswerView
                        kind={item.kind}
                        questionId={item.questionId}
                        intent={item.parsedQuery?.intent}
                        answer={item.answer}
                        structuredResult={item.structuredResult}
                        topologySnapshot={item.topologySnapshot}
                        onFocusEntities={onFocusEntities}
                      />
                      {item.translatorNote && (
                        <p
                          className={
                            item.translatorMode === 'llm_translator'
                              ? 'rounded border border-blue-200/80 bg-blue-50/60 px-2.5 py-1.5 text-[11.5px] leading-relaxed text-blue-950'
                              : 'border-t border-slate-100 pt-1.5 text-[11.5px] text-slate-600'
                          }
                        >
                          说明：{item.translatorNote}
                        </p>
                      )}
                    </div>

                    {/* 4. 确定性推理规则链 */}
                    {item.proofTrace.length > 0 && (
                      <ProofTraceList
                        steps={item.proofTrace}
                        defaultExpandFirst={isLatest}
                        onFocusEntities={onFocusEntities}
                      />
                    )}

                    {/* 5. 结构化查询计划 */}
                    {item.parsedQuery && (
                      <Accordion type="single" collapsible>
                        <AccordionItem value="plan" className="border-0">
                          <AccordionTrigger className="rounded-none bg-slate-50/50 px-3.5 py-1.5 text-xs text-slate-600 hover:bg-slate-50 hover:text-slate-900 hover:no-underline">
                            <span className="flex items-baseline gap-1.5">
                              <span>结构化查询计划</span>
                              <span className="font-mono text-[11px] text-slate-500">
                                {item.parsedQuery.intent}
                              </span>
                            </span>
                          </AccordionTrigger>
                          <AccordionContent className="border-t border-slate-200/70 bg-slate-50/30 px-3.5 pt-2 pb-2.5">
                            <pre className="max-h-56 overflow-auto rounded border border-slate-200 bg-white p-2 font-mono text-[11px] leading-relaxed text-slate-700">
                              {JSON.stringify(item.parsedQuery, null, 2)}
                            </pre>
                          </AccordionContent>
                        </AccordionItem>
                      </Accordion>
                    )}
                  </article>
                )
              })}

              {isComputingTurn && (
                <div
                  ref={latestCardRef}
                  className="flex items-center gap-2 rounded border border-slate-200 bg-slate-50/70 px-3.5 py-2.5 text-xs text-slate-700"
                  role="status"
                >
                  <Loader2 className="h-3.5 w-3.5 shrink-0 animate-spin text-slate-500" />
                  <span>
                    {isRunningSingleQuestion
                      ? `正在计算 ${String(runningQuestionId).toUpperCase()}...`
                      : '正在执行本体闭包与规则推导...'}
                  </span>
                </div>
              )}
            </div>
          )}
        </ScrollArea>
      </div>

      {/* 底部：自然语言输入框 */}
      <form onSubmit={handleSubmit} className="border-t border-border bg-slate-50/70 p-2.5">
        <div className="flex gap-2">
          <div className="relative min-w-0 flex-1">
            <label htmlFor="agent-query-input" className="sr-only">
              自然语言配网推理提问
            </label>
            <Input
              ref={inputRef}
              id="agent-query-input"
              aria-label="自然语言配网推理提问"
              value={input}
              onChange={(e) => setInput(e.target.value)}
              placeholder="输入调度查询，例如：S1 断开后哪些配变失电？"
              className="h-8 rounded border-slate-200 bg-white pr-6 text-xs"
              disabled={isChatting}
              maxLength={2000}
            />
            {!input && !isChatting && (
              <kbd
                aria-hidden="true"
                className="pointer-events-none absolute top-1/2 right-2 hidden h-4 -translate-y-1/2 items-center rounded border border-slate-200 bg-slate-50 px-1 font-mono text-[10px] text-slate-400 sm:inline-flex"
              >
                /
              </kbd>
            )}
          </div>
          <Button
            type="submit"
            size="sm"
            className="h-8 shrink-0 rounded px-3 text-xs"
            disabled={isChatting || !input.trim()}
          >
            {isChatting && <Loader2 className="mr-1 h-3.5 w-3.5 animate-spin" />}
            查询
          </Button>
        </div>
      </form>
    </div>
  )
}
