import { cn } from 'cn'

interface ToggleRowProps {
  label: string
  hint?: string
  checked: boolean
  onChange: (checked: boolean) => void
  disabled?: boolean
}

/** Accessible full-row switch backed by a real checkbox. */
export function ToggleRow({ label, hint, checked, onChange, disabled = false }: ToggleRowProps) {
  return (
    <label
      className={cn(
        'flex min-h-11 w-full cursor-pointer items-center justify-between gap-3 rounded-control border border-border bg-elevated/40 px-3.5 py-2.5 transition-colors hover:bg-elevated/70 has-focus-visible:ring-3 has-focus-visible:ring-ring/50',
        disabled && 'cursor-not-allowed opacity-60',
      )}
    >
      <span className="flex min-w-0 flex-col">
        <span className="text-small font-medium text-ink">{label}</span>
        {hint ? <span className="text-xs text-ink-muted">{hint}</span> : null}
      </span>
      <input
        type="checkbox"
        className="sr-only"
        checked={checked}
        disabled={disabled}
        onChange={(e) => onChange(e.target.checked)}
      />
      <span
        aria-hidden
        className={cn(
          'relative h-6 w-10 shrink-0 rounded-full border border-input transition-colors duration-150',
          checked ? 'border-violet bg-violet' : 'bg-surface',
        )}
      >
        <span
          className={cn(
            'absolute top-0.5 left-0.5 size-4 rounded-full bg-ink transition-transform duration-150',
            checked ? 'translate-x-4 bg-primary-foreground' : 'translate-x-0 bg-ink-muted',
          )}
        />
      </span>
    </label>
  )
}
