import type { ReactNode } from 'react'
import type { LucideIcon } from 'lucide-react'
import { Panel } from './Panel'

interface EmptyStateProps {
  icon: LucideIcon
  title: string
  text: string
  action?: ReactNode
}

export function EmptyState({ icon: Icon, title, text, action }: EmptyStateProps) {
  return (
    <Panel className="flex flex-col items-center gap-3 py-12 text-center">
      <Icon className="size-10 text-cyan" aria-hidden />
      <h2 className="text-section font-semibold text-ink">{title}</h2>
      <p className="max-w-md text-ink-muted">{text}</p>
      {action}
    </Panel>
  )
}
