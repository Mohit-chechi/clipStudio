import { AlertCircle } from 'lucide-react'
import { ActionButton } from './ActionButton'

export function ErrorBox({ message, onRetry }: { message: string; onRetry?: () => void }) {
  return (
    <div
      role="alert"
      className="flex flex-wrap items-center gap-3 rounded-card border border-coral/50 bg-coral/10 p-4"
    >
      <AlertCircle className="size-5 shrink-0 text-coral" aria-hidden />
      <p className="min-w-0 flex-1 text-ink">{message}</p>
      {onRetry ? (
        <ActionButton tone="secondary" onClick={onRetry}>
          Try again
        </ActionButton>
      ) : null}
    </div>
  )
}
