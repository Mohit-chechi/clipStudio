import type { ReactNode } from 'react'
import { cn } from 'cn'

interface PhoneFrameProps {
  children: ReactNode
  safeBox?: boolean
  className?: string
}

/** 9:16 portrait preview frame with optional dashed caption safe area. */
export function PhoneFrame({ children, safeBox = false, className }: PhoneFrameProps) {
  return (
    <div
      className={cn(
        'relative aspect-[9/16] max-h-full w-full max-w-[340px] overflow-hidden rounded-[26px] border-[6px] border-stage bg-black',
        className,
      )}
    >
      {children}
      {safeBox ? (
        <div
          aria-hidden
          className="pointer-events-none absolute inset-x-[12%] top-[5%] bottom-[17%] rounded-[10px] border border-dashed border-cyan/55"
        />
      ) : null}
    </div>
  )
}
