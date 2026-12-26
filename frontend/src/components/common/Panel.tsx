import type { ComponentProps } from 'react'
import { cn } from 'cn'

interface PanelProps extends ComponentProps<'div'> {
  interactive?: boolean
}

/** The only card style in the app. */
export function Panel({ interactive = false, className, ...props }: PanelProps) {
  return (
    <div
      className={cn('ss-glass p-4 sm:p-5', interactive && 'ss-glass-hover', className)}
      {...props}
    />
  )
}
