import { useState } from 'react'
import { AlertCircle, CheckCircle2, Clock, Loader2 } from 'lucide-react'
import { cn } from 'cn'
import type { JobInfo } from '@/api/client'
import { ActionButton } from '@/components/common/ActionButton'
import { ErrorBox } from '@/components/common/ErrorBox'
import { Panel } from '@/components/common/Panel'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import { Progress } from '@/components/ui/progress'
import { STAGES } from '@/lib/status'

interface ProgressStepsProps {
  job: JobInfo | null
  failed: boolean
  onCancel?: () => void
  cancelling?: boolean
  cancelError?: string | null
}

export function ProgressSteps({
  job,
  failed,
  onCancel,
  cancelling = false,
  cancelError = null,
}: ProgressStepsProps) {
  const [confirmOpen, setConfirmOpen] = useState(false)
  const canCancel = Boolean(onCancel) && !failed && (job?.status === 'queued' || job?.status === 'running')
  const stopping = cancelling || job?.status === 'cancelled'
  const stageKeys = STAGES.map((s) => s.key)
  const rawIdx = job ? stageKeys.indexOf(job.stage as (typeof stageKeys)[number]) : 0
  const activeIdx = job?.stage === 'done' ? STAGES.length : Math.max(0, rawIdx)

  return (
    <Panel className="flex flex-col gap-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h2 className="font-heading text-section font-semibold text-ink">Progress</h2>
        {canCancel ? (
          <ActionButton
            tone="danger"
            busy={stopping}
            onClick={() => setConfirmOpen(true)}
          >
            {stopping ? 'Stopping' : 'Cancel'}
          </ActionButton>
        ) : null}
      </div>
      {cancelError ? <ErrorBox message={cancelError} /> : null}
      <ol className="flex flex-col gap-3">
        {STAGES.map((stage, idx) => {
          const isDone = idx < activeIdx
          const isCurrent = idx === activeIdx && job?.stage !== 'done'
          const isFailed = isCurrent && failed
          const isRunning = isCurrent && !failed && job?.status === 'running'
          const pct = isCurrent ? Math.max(0, Math.min(100, job?.progress ?? 0)) : isDone ? 100 : 0

          return (
            <li
              key={stage.key}
              className={cn(
                'flex flex-col gap-2 rounded-control border px-4 py-3',
                isFailed
                  ? 'border-coral/50 bg-coral/10'
                  : isRunning
                    ? 'border-cyan/40 bg-elevated'
                    : isDone
                      ? 'border-lime/30 bg-elevated/50'
                      : 'border-border bg-elevated/25',
              )}
            >
              <div className="flex items-center justify-between gap-3">
                <div className="flex items-center gap-3">
                  {isDone ? (
                    <CheckCircle2 className="size-5 shrink-0 text-lime" aria-hidden />
                  ) : isFailed ? (
                    <AlertCircle className="size-5 shrink-0 text-coral" aria-hidden />
                  ) : isRunning ? (
                    <Loader2 className="size-5 shrink-0 animate-spin text-cyan" aria-hidden />
                  ) : (
                    <Clock className="size-5 shrink-0 text-ink-muted" aria-hidden />
                  )}
                  <span className={cn('font-medium', isDone || isCurrent ? 'text-ink' : 'text-ink-muted')}>
                    {stage.label}
                  </span>
                </div>
                <span className="text-small text-ink-muted tabular-nums">
                  {isDone ? 'Done' : isFailed ? 'Stopped' : isRunning ? `${pct}%` : 'Waiting'}
                </span>
              </div>
              {isRunning ? <Progress value={pct} aria-label={`${stage.label} ${pct}%`} /> : null}
            </li>
          )
        })}
      </ol>
      <p className="text-small text-ink-muted">
        You can close this page. The work goes on while the app is running.
      </p>

      <Dialog
        open={confirmOpen}
        onOpenChange={(open) => {
          if (!open && !cancelling) setConfirmOpen(false)
        }}
      >
        <DialogContent className="border-border bg-elevated text-ink sm:max-w-md">
          <DialogHeader>
            <DialogTitle className="font-heading text-section text-ink">
              Stop this project?
            </DialogTitle>
            <DialogDescription className="text-body text-ink-muted">
              Processing stops at the next step. You can try again later.
            </DialogDescription>
          </DialogHeader>
          <DialogFooter className="border-border bg-surface/60">
            <ActionButton
              tone="secondary"
              disabled={cancelling}
              onClick={() => setConfirmOpen(false)}
            >
              Keep going
            </ActionButton>
            <ActionButton
              tone="danger"
              busy={cancelling}
              onClick={() => {
                onCancel?.()
                setConfirmOpen(false)
              }}
            >
              Stop project
            </ActionButton>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </Panel>
  )
}
