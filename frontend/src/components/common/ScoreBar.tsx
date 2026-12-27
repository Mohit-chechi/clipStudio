import { cn } from 'cn'

interface ScoreBarProps {
  label: string
  value: number
  tone?: 'violet' | 'lime' | 'cyan' | 'coral'
}

export function ScoreBar({ label, value, tone = 'violet' }: ScoreBarProps) {
  const pct = Math.max(0, Math.min(100, Math.round(value)))
  const barColor =
    tone === 'lime'
      ? 'bg-lime'
      : tone === 'cyan'
        ? 'bg-cyan'
        : tone === 'coral'
          ? 'bg-coral'
          : 'bg-violet'
  return (
    <div className="flex flex-col gap-1.5">
      <div className="flex items-center justify-between gap-2 text-small">
        <span className="text-ink">{label}</span>
        <span className="font-medium text-ink-muted tabular-nums">{pct}</span>
      </div>
      <div className="h-1.5 w-full overflow-hidden rounded-full bg-elevated">
        <div
          className={cn('h-full rounded-full transition-[width] duration-200', barColor)}
          style={{ width: `${pct}%` }}
        />
      </div>
    </div>
  )
}
