import { useState } from 'react'
import { Search } from 'lucide-react'
import { cn } from 'cn'
import { useCreateManualClip, useTranscript } from '@/api/studio'
import { ActionButton } from '@/components/common/ActionButton'
import { ErrorBox } from '@/components/common/ErrorBox'
import { showToast } from '@/components/common/Toast'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Skeleton } from '@/components/ui/skeleton'
import { formatTime } from '@/lib/format'

interface ManualClipDialogProps {
  open: boolean
  videoId: string
  minSeconds: number
  onClose: () => void
  onCreated: (jobId: string) => void
}

export function ManualClipDialog({
  open,
  videoId,
  minSeconds,
  onClose,
  onCreated,
}: ManualClipDialogProps) {
  const transcript = useTranscript(videoId, open)
  const createManual = useCreateManualClip(videoId)
  const [search, setSearch] = useState('')
  const [headline, setHeadline] = useState('')
  const [startSec, setStartSec] = useState<number | null>(null)
  const [endSec, setEndSec] = useState<number | null>(null)

  const term = search.trim().toLowerCase()
  const sentences = (transcript.data?.sentences ?? []).filter(
    (s) => !term || s.text.toLowerCase().includes(term),
  )

  const length = startSec !== null && endSec !== null ? Math.max(0, endSec - startSec) : 0
  const valid =
    startSec !== null && endSec !== null && length >= minSeconds && length <= 90

  function handleSubmit() {
    if (!valid || startSec === null || endSec === null) return
    createManual.mutate(
      {
        start: startSec,
        end: endSec,
        headline: headline.trim() || 'Custom clip',
      },
      {
        onSuccess: (data) => {
          showToast('Making your clip...')
          setStartSec(null)
          setEndSec(null)
          setHeadline('')
          onCreated(data.job.id)
          onClose()
        },
      },
    )
  }

  return (
    <Dialog
      open={open}
      onOpenChange={(next) => {
        if (!next && !createManual.isPending) onClose()
      }}
    >
      <DialogContent className="border-border bg-elevated text-ink sm:max-w-2xl">
        <DialogHeader>
          <DialogTitle className="font-heading text-section text-ink">
            Make a clip myself
          </DialogTitle>
          <DialogDescription className="text-small text-ink-muted">
            Pick a start and end sentence ({minSeconds} to 90 seconds). ClipStudio renders it for you.
          </DialogDescription>
        </DialogHeader>

        <div className="flex flex-col gap-3">
          <div className="grid gap-3 sm:grid-cols-2">
            <div className="relative">
              <Label htmlFor="manual-search" className="sr-only">
                Search transcript
              </Label>
              <Search
                className="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-ink-muted"
                aria-hidden
              />
              <Input
                id="manual-search"
                className="h-11 pl-9"
                placeholder="Search transcript"
                value={search}
                onChange={(e) => setSearch(e.target.value)}
              />
            </div>
            <div>
              <Label htmlFor="manual-headline" className="sr-only">
                Clip title
              </Label>
              <Input
                id="manual-headline"
                className="h-11"
                maxLength={120}
                placeholder="Clip title (optional)"
                value={headline}
                onChange={(e) => setHeadline(e.target.value)}
              />
            </div>
          </div>

          <div className="flex flex-wrap items-center justify-between gap-2 text-small">
            <span className="text-ink-muted tabular-nums">
              {startSec !== null ? formatTime(startSec) : '--:--'} to{' '}
              {endSec !== null ? formatTime(endSec) : '--:--'}
            </span>
            <span className={cn('font-medium tabular-nums', valid ? 'text-lime' : 'text-coral')}>
              {length > 0 ? `${formatTime(length)} (${minSeconds}–90 s)` : 'Pick start and end'}
            </span>
          </div>

          {transcript.isPending ? (
            <Skeleton className="h-64 w-full rounded-control" />
          ) : transcript.isError ? (
            <ErrorBox
              message={transcript.error.message}
              onRetry={() => void transcript.refetch()}
            />
          ) : (
            <div className="flex max-h-72 flex-col gap-2 overflow-y-auto pr-1">
              {sentences.map((s) => {
                const inside =
                  startSec !== null && endSec !== null && s.end >= startSec && s.start <= endSec
                return (
                  <div
                    key={s.id}
                    className={cn(
                      'flex flex-col gap-2 rounded-control border p-2.5',
                      inside
                        ? 'border-violet bg-violet/15 text-ink'
                        : 'border-border bg-surface/60 text-ink-muted',
                    )}
                  >
                    <p className="text-small leading-relaxed text-ink">{s.text}</p>
                    <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
                      <span className="tabular-nums">
                        {formatTime(s.start)} – {formatTime(s.end)}
                      </span>
                      <div className="flex gap-1.5">
                        <button
                          type="button"
                          onClick={() => setStartSec(s.start)}
                          className="min-h-11 rounded-control border border-input bg-elevated px-2.5 text-xs font-medium text-ink"
                        >
                          Start here
                        </button>
                        <button
                          type="button"
                          onClick={() => setEndSec(s.end)}
                          className="min-h-11 rounded-control border border-input bg-elevated px-2.5 text-xs font-medium text-ink"
                        >
                          End here
                        </button>
                      </div>
                    </div>
                  </div>
                )
              })}
            </div>
          )}

          {createManual.isError ? <ErrorBox message={createManual.error.message} /> : null}
        </div>

        <DialogFooter className="border-border bg-surface/60">
          <ActionButton tone="secondary" disabled={createManual.isPending} onClick={onClose}>
            Cancel
          </ActionButton>
          <ActionButton disabled={!valid} busy={createManual.isPending} onClick={handleSubmit}>
            Create clip
          </ActionButton>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
