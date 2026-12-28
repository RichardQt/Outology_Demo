import type { ReactNode } from 'react'

export type EntityChipTone = 'neutral' | 'danger' | 'warn' | 'transfer' | 'locked' | 'ok' | 'vip'

const ENTITY_TOKEN_SOURCE =
  '\\b(Sub_[A-Za-z0-9_]+|Bus_[A-Za-z0-9_]+|Feeder_[A-Z0-9_]+|CB_[A-Z0-9_]+|Line_[A-Z0-9_]+|S_[A-Z0-9_]+|S\\d+|L\\d+|Trans_[A-Z0-9_]+|Cust_[A-Za-z0-9_]+|Prot_[A-Za-z0-9_]+|WO-\\d{4}-\\d{2})\\b'

export function EntityChip({
  id,
  tone = 'neutral',
  onFocus,
}: {
  id: string
  tone?: EntityChipTone
  onFocus: (entities: string[]) => void
}) {
  const dotCls =
    tone === 'danger'
      ? 'bg-red-600'
      : tone === 'vip'
        ? 'bg-rose-600'
        : tone === 'warn'
          ? 'bg-amber-500'
          : tone === 'transfer'
            ? 'bg-blue-600'
            : tone === 'locked'
              ? 'bg-violet-600'
              : tone === 'ok'
                ? 'bg-emerald-600'
                : ''

  const toneCls =
    tone === 'danger'
      ? 'border-red-200/90 bg-red-50/75 text-red-900 hover:border-red-300 hover:bg-red-100/80'
      : tone === 'vip'
        ? 'border-rose-200/90 bg-rose-50/75 text-rose-900 hover:border-rose-300 hover:bg-rose-100/80'
        : tone === 'warn'
          ? 'border-amber-200/90 bg-amber-50/65 text-amber-950 hover:border-amber-300 hover:bg-amber-100/75'
          : tone === 'transfer'
            ? 'border-blue-200/90 bg-blue-50/65 text-blue-900 hover:border-blue-300 hover:bg-blue-100/75'
            : tone === 'locked'
              ? 'border-violet-200/90 bg-violet-50/65 text-violet-900 hover:border-violet-300 hover:bg-violet-100/75'
              : tone === 'ok'
                ? 'border-slate-200/95 bg-white text-slate-800 hover:border-emerald-300 hover:bg-emerald-50/60'
                : 'border-slate-200/95 bg-slate-50/90 text-slate-800 hover:border-blue-300 hover:bg-blue-50/70 hover:text-blue-800'

  return (
    <button
      type="button"
      onClick={() => onFocus([id])}
      title={`在画布中定位并高亮 ${id}`}
      className={`inline-flex cursor-pointer items-center gap-1 rounded border px-1.5 py-0.5 font-mono text-[11.5px] font-medium leading-tight tabular-nums transition-colors focus-visible:ring-2 focus-visible:ring-ring/50 focus-visible:outline-none ${toneCls}`}
    >
      {dotCls && <span aria-hidden="true" className={`h-1.5 w-1.5 shrink-0 rounded-full ${dotCls}`} />}
      {id}
    </button>
  )
}

export function TextWithEntityChips({
  text,
  onFocus,
}: {
  text: string
  onFocus: (entities: string[]) => void
}) {
  const parts: ReactNode[] = []
  let lastIndex = 0
  const re = new RegExp(ENTITY_TOKEN_SOURCE, 'g')
  let match: RegExpExecArray | null = re.exec(text)
  let keyIdx = 0
  while (match !== null) {
    if (match.index > lastIndex) {
      parts.push(text.slice(lastIndex, match.index))
    }
    const token = match[0]
    parts.push(<EntityChip key={`${token}-${keyIdx++}`} id={token} onFocus={onFocus} />)
    lastIndex = match.index + token.length
    match = re.exec(text)
  }
  if (lastIndex < text.length) {
    parts.push(text.slice(lastIndex))
  }
  return <>{parts}</>
}
