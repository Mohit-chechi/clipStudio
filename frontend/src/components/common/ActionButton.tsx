import type { ComponentProps } from 'react'
import { Loader2 } from 'lucide-react'
import { cn } from 'cn'

type Tone = 'primary' | 'secondary' | 'danger'

interface ActionButtonProps extends ComponentProps<'button'> {
  tone?: Tone
  busy?: boolean
}

const TONES: Record<Tone, string> = {
  primary: 'ss-btn-primary border-transparent',
  secondary: 'border-input bg-elevated/60 text-ink hover:bg-elevated',
  danger: 'border-coral/50 bg-coral/10 text-coral hover:bg-coral/20',
}

export function ActionButton({
  tone = 'primary',
  busy = false,
  disabled,
  className,
  children,
  type = 'button',
  ...props
}: ActionButtonProps) {
  return (
    <button
      type={type}
      disabled={disabled || busy}
      aria-busy={busy}
      className={cn(
        'inline-flex min-h-11 items-center justify-center gap-2 rounded-control border px-4',
        'font-medium transition-all disabled:cursor-not-allowed disabled:opacity-50',
        TONES[tone],
        className,
      )}
      {...props}
    >
      {busy ? <Loader2 className="size-4 animate-spin" aria-hidden /> : null}
      {children}
    </button>
  )
}
