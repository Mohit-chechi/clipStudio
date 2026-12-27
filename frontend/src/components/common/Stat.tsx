import { cn } from 'cn'
import { Panel } from '@/components/common/Panel'

interface StatProps {
  label: string
  value: string | number
  tone?: 'default' | 'lime' | 'cyan'
  className?: string
}

export function Stat({ label, value, tone = 'default', className }: StatProps) {
  return (
    <Panel className={cn('flex flex-col gap-1 px-4 py-3.5', className)}>
      <span className="text-small text-ink-muted">{label}</span>
      <span
        className={cn(
          'font-heading text-page font-medium tabular-nums leading-tight',
          tone === 'lime' && 'text-lime',
          tone === 'cyan' && 'text-cyan',
          tone === 'default' && 'text-ink',
        )}
      >
        {value}
      </span>
    </Panel>
  )
}
