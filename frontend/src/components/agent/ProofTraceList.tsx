import { useState } from 'react'
import { EntityChip, TextWithEntityChips } from '@/components/shared/EntityChip'
import {
  Accordion,
  AccordionContent,
  AccordionItem,
  AccordionTrigger,
} from '@/components/ui/accordion'
import type { ProofStepOut } from '@/types/api'

interface ProofTraceListProps {
  steps: ProofStepOut[]
  defaultExpandFirst?: boolean
  onFocusEntities: (entities: string[]) => void
}

export function ProofTraceList({
  steps,
  defaultExpandFirst = false,
  onFocusEntities,
}: ProofTraceListProps) {
  const allValues = steps.map((_, idx) => `step-${idx}`)
  const [openItems, setOpenItems] = useState<string[]>(() =>
    defaultExpandFirst && steps.length > 0 ? ['step-0'] : [],
  )

  if (steps.length === 0) {
    return (
      <div className="px-3.5 py-2 text-xs text-slate-600">
        元数据检索，未触发动态规则链。
      </div>
    )
  }

  const allExpanded = openItems.length === steps.length

  const toggleAll = () => {
    setOpenItems(allExpanded ? [] : allValues)
  }

  return (
    <div className="bg-slate-50/40">
      <div className="flex items-center justify-between gap-2 px-3.5 pt-2 pb-1.5">
        <div className="flex items-baseline gap-1.5 text-xs">
          <span className="font-semibold text-slate-800">推理规则链</span>
          <span className="font-mono text-[11px] tabular-nums text-slate-500">
            {steps.length} 步
          </span>
        </div>
        <button
          type="button"
          className="cursor-pointer text-[11.5px] text-slate-600 hover:text-slate-900"
          onClick={toggleAll}
        >
          {allExpanded ? '全部收起' : '全部展开'}
        </button>
      </div>

      <div className="px-3.5 pb-3">
        <Accordion
          type="multiple"
          value={openItems}
          onValueChange={setOpenItems}
          className="divide-y divide-slate-200/80 overflow-hidden rounded border border-slate-200/90 bg-white"
        >
          {steps.map((step, idx) => {
            const val = `step-${idx}`
            const isOpen = openItems.includes(val)
            return (
              <AccordionItem key={`${step.rule_id}-${idx}`} value={val} className="border-slate-200/80">
                <AccordionTrigger className="rounded-none px-3 py-2 text-left text-xs transition-colors hover:bg-slate-50/70 hover:no-underline">
                  <div className="min-w-0 flex-1 space-y-0.5 pr-1">
                    <div className="flex items-center gap-2">
                      <span className="shrink-0 font-mono text-[11.5px] font-semibold text-slate-700">
                        {step.rule_id}
                      </span>
                      <span className="truncate font-medium text-slate-900">{step.rule_name}</span>
                    </div>
                    {!isOpen && (
                      <p className="truncate text-[11.5px] font-normal text-slate-600">
                        {step.conclusion}
                      </p>
                    )}
                  </div>
                </AccordionTrigger>
                <AccordionContent className="border-t border-slate-100 bg-slate-50/30 px-3 pt-2 pb-2.5 text-xs">
                  <div className="space-y-2">
                    {step.premises.length > 0 && (
                      <div className="space-y-1">
                        <div className="text-[11px] font-medium text-slate-500">前提</div>
                        <ul className="list-disc space-y-1 pl-4 text-slate-700">
                          {step.premises.map((p, pIdx) => (
                            <li key={pIdx} className="break-words leading-relaxed">
                              <TextWithEntityChips text={p} onFocus={onFocusEntities} />
                            </li>
                          ))}
                        </ul>
                      </div>
                    )}

                    <div className="space-y-0.5 border-t border-slate-200/60 pt-1.5">
                      <div className="text-[11px] font-medium text-slate-500">结论</div>
                      <div className="break-words leading-relaxed text-slate-900">
                        <TextWithEntityChips text={step.conclusion} onFocus={onFocusEntities} />
                      </div>
                    </div>

                    {step.affected_entities.length > 0 && (
                      <div className="flex flex-wrap items-center gap-1 pt-0.5">
                        <button
                          type="button"
                          onClick={() => onFocusEntities(step.affected_entities)}
                          className="cursor-pointer text-[11.5px] font-medium text-blue-700 hover:underline"
                        >
                          定位关联 ({step.affected_entities.length})：
                        </button>
                        {step.affected_entities.slice(0, 12).map((ent) => (
                          <EntityChip key={ent} id={ent} onFocus={onFocusEntities} />
                        ))}
                        {step.affected_entities.length > 12 && (
                          <span className="text-[11px] text-slate-500">
                            +{step.affected_entities.length - 12}
                          </span>
                        )}
                      </div>
                    )}
                  </div>
                </AccordionContent>
              </AccordionItem>
            )
          })}
        </Accordion>
      </div>
    </div>
  )
}
