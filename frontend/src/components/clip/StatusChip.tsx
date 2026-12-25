import {
  AlertCircle,
  CheckCircle2,
  Clock,
  Loader2,
  Sparkles,
  XCircle,
} from 'lucide-react'
import { cn } from 'cn'

export type StatusKind =
  | 'waiting'
  | 'working'
  | 'ready'
  | 'approved'
  | 'rejected'
  | 'failed'

interface StatusChipProps {
  status: StatusKind
  label: string
  className?: string
}

const STATUS_META: Record<
  StatusKind,
  { className: string; Icon: typeof Clock; spin?: boolean }
> = {
  waiting: {
    className: 'border-border bg-elevated text-ink-muted',
    Icon: Clock,
  },
  working: {
    className: 'border-cyan/40 bg-cyan/15 text-cyan',
    Icon: Loader2,
    spin: true,
  },
  ready: {
    className: 'border-violet/40 bg-violet/15 text-ink',
    Icon: Sparkles,
  },
  approved: {
    className: 'border-lime/40 bg-lime/15 text-lime',
    Icon: CheckCircle2,
  },
  rejected: {
    className: 'border-coral/40 bg-coral/15 text-coral',
    Icon: XCircle,
  },
  failed: {
    className: 'border-coral/50 bg-coral/15 text-coral',
    Icon: AlertCircle,
  },
}

export function StatusChip({ status, label, className }: StatusChipProps) {
  const { className: toneClass, Icon, spin } = STATUS_META[status]

  return (
    <span
      className={cn(
        'inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-small font-medium whitespace-nowrap',
        toneClass,
        className,
      )}
    >
      <Icon
        className={cn('size-3.5 shrink-0', spin && 'animate-spin')}
        aria-hidden="true"
      />
      <span>{label}</span>
    </span>
  )
}
