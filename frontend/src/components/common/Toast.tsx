import { useEffect } from 'react'
import { create } from 'zustand'
import { CheckCircle2, X } from 'lucide-react'

interface ToastItem {
  id: number
  message: string
}

interface ToastStore {
  item: ToastItem | null
  show: (message: string) => void
  clear: () => void
}

let nextToastId = 1

export const useToastStore = create<ToastStore>((set) => ({
  item: null,
  show: (message) => set({ item: { id: nextToastId++, message } }),
  clear: () => set({ item: null }),
}))

export function showToast(message: string) {
  useToastStore.getState().show(message)
}

export function Toast({ message, onDismiss }: { message: string; onDismiss?: () => void }) {
  return (
    <div
      role="status"
      aria-live="polite"
      className="flex min-h-11 items-center gap-2.5 rounded-control border border-lime/40 bg-elevated px-4 py-2 text-small font-medium text-ink shadow-lg"
    >
      <CheckCircle2 className="size-4 shrink-0 text-lime" aria-hidden />
      <span>{message}</span>
      {onDismiss ? (
        <button
          type="button"
          onClick={onDismiss}
          aria-label="Dismiss message"
          className="ml-1 flex size-8 items-center justify-center rounded-control text-ink-muted hover:text-ink"
        >
          <X className="size-4" aria-hidden />
        </button>
      ) : null}
    </div>
  )
}

export function ToastHost() {
  const item = useToastStore((s) => s.item)
  const clear = useToastStore((s) => s.clear)

  useEffect(() => {
    if (!item) return
    const timer = window.setTimeout(clear, 3000)
    return () => window.clearTimeout(timer)
  }, [item, clear])

  if (!item) return null
  return (
    <div className="fixed right-4 bottom-20 z-50 md:right-6 md:bottom-6">
      <Toast message={item.message} onDismiss={clear} />
    </div>
  )
}
