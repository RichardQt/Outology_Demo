import { Loader2 } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Skeleton } from '@/components/ui/skeleton'
import { Tooltip, TooltipContent, TooltipTrigger } from '@/components/ui/tooltip'
import type { QuestionId, QuestionMetaOut, RunAllQuestionsResponse } from '@/types/api'

interface BenchmarkBarProps {
  questions: QuestionMetaOut[]
  activeQuestionId: QuestionId | null
  runningQuestionId: QuestionId | 'all' | null
  runAllResult: RunAllQuestionsResponse | null
  hasFeed: boolean
  onRunQuestion: (qid: QuestionId) => void
  onRunAll: () => void
  onCloseRunAll: () => void
  onClearFeed: () => void
}

const SHORT_TITLES: Record<QuestionId, string> = {
  q1: '故障与VIP',
  q2: '过载减载',
  q3: '三约束拒否',
  q4: '计划检修',
  q5: '溯源反转',
}

export function BenchmarkBar({
  questions,
  activeQuestionId,
  runningQuestionId,
  runAllResult,
  hasFeed,
  onRunQuestion,
  onRunAll,
  onCloseRunAll,
  onClearFeed,
}: BenchmarkBarProps) {
  return (
    <div className="space-y-2 border-b border-border bg-slate-50/70 px-3.5 py-2">
      <div className="flex items-center justify-between gap-2">
        <h2 className="text-xs font-semibold text-foreground">基准推理验证（Q1–Q5）</h2>
        <div className="flex items-center gap-1">
          {hasFeed && (
            <Button
              size="sm"
              variant="ghost"
              className="h-6 rounded px-2 text-[11.5px] text-slate-600 hover:bg-white hover:text-slate-900"
              onClick={onClearFeed}
            >
              清空记录
            </Button>
          )}
          <Button
            size="sm"
            variant="outline"
            className="h-6 gap-1 rounded bg-white px-2 text-[11.5px]"
            disabled={runningQuestionId !== null}
            onClick={onRunAll}
          >
            {runningQuestionId === 'all' && <Loader2 className="h-3 w-3 animate-spin" />}
            批量运行
          </Button>
        </div>
      </div>

      {questions.length === 0 ? (
        <div className="flex flex-wrap gap-1.5" aria-hidden="true">
          {[0, 1, 2, 3, 4].map((idx) => (
            <Skeleton key={idx} className="h-7 flex-1 basis-[116px] rounded" />
          ))}
        </div>
      ) : (
        <div className="flex flex-wrap gap-1.5">
          {questions.map((q) => {
            const isRunning = runningQuestionId === q.question_id
            const isActive = activeQuestionId === q.question_id
            const code = q.question_id.toUpperCase()
            const shortTitle = SHORT_TITLES[q.question_id] ?? q.title
            return (
              <Tooltip key={q.question_id}>
                <TooltipTrigger asChild>
                  <Button
                    size="sm"
                    variant={isActive ? 'default' : 'outline'}
                    className={
                      isActive
                        ? 'h-7 min-w-[114px] flex-1 basis-[calc(33.333%-0.375rem)] justify-start gap-1.5 rounded bg-slate-900 px-2 text-[11.5px] text-white hover:bg-slate-800'
                        : 'h-7 min-w-[114px] flex-1 basis-[calc(33.333%-0.375rem)] justify-start gap-1.5 rounded border-slate-200 bg-white px-2 text-[11.5px] text-slate-700 hover:border-slate-300 hover:bg-slate-50 hover:text-slate-900'
                    }
                    disabled={runningQuestionId !== null}
                    onClick={() => onRunQuestion(q.question_id)}
                  >
                    {isRunning ? (
                      <Loader2 className="h-3 w-3 shrink-0 animate-spin" />
                    ) : (
                      <span
                        className={
                          isActive
                            ? 'font-mono text-[11px] font-semibold text-slate-300'
                            : 'font-mono text-[11px] font-semibold text-slate-500'
                        }
                      >
                        {code}
                      </span>
                    )}
                    <span className="truncate">{shortTitle}</span>
                  </Button>
                </TooltipTrigger>
                <TooltipContent className="max-w-xs text-xs leading-relaxed">
                  <p className="font-semibold">
                    {code} · {q.title}
                  </p>
                  <p className="mt-1 text-[11px] opacity-90">{q.prompt}</p>
                  <p className="mt-1 font-mono text-[10px] opacity-85">
                    规则：{q.rules_covered.join(' → ')}
                  </p>
                </TooltipContent>
              </Tooltip>
            )
          })}
        </div>
      )}

      {runAllResult && (
        <div className="rounded border border-slate-200 bg-white p-2 text-[11px]">
          <div className="mb-1 flex items-center justify-between border-b border-slate-100 pb-1">
            <span className="font-medium text-emerald-800">
              全部通过（{runAllResult.total}/{runAllResult.total}）
            </span>
            <button
              type="button"
              className="cursor-pointer text-[10.5px] text-slate-500 hover:text-slate-900"
              onClick={onCloseRunAll}
            >
              收起
            </button>
          </div>
          <div className="divide-y divide-slate-100">
            {runAllResult.results.map((r) => (
              <button
                type="button"
                key={r.question_id}
                onClick={() => onRunQuestion(r.question_id)}
                className="flex w-full cursor-pointer items-center justify-between gap-2 py-1 text-left hover:bg-slate-50"
              >
                <div className="flex min-w-0 items-center gap-1.5">
                  <span className="shrink-0 font-mono text-[10.5px] font-semibold uppercase text-slate-500">
                    {r.question_id}
                  </span>
                  <span className="truncate text-slate-800">{r.title}</span>
                </div>
                <span className="shrink-0 font-mono text-[11px] tabular-nums text-slate-500">
                  {r.proof_trace.length} 步
                </span>
              </button>
            ))}
          </div>
        </div>
      )}
    </div>
  )
}
