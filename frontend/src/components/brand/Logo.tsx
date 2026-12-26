import { cn } from 'cn'

export function Logo({ compact = false, className }: { compact?: boolean; className?: string }) {
  return (
    <span className={cn('inline-flex items-center gap-2.5', className)}>
      <img src="/favicon.svg" alt={compact ? 'ClipStudio' : ''} className="size-8" />
      {compact ? null : (
        <span className="font-heading text-section font-semibold tracking-tight text-ink">
          Clip<span className="ss-gradient-text">Studio</span>
        </span>
      )}
    </span>
  )
}
