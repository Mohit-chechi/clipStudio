import { useState } from 'react'
import { CalendarPlus, Check, Copy, Pencil, X } from 'lucide-react'
import { Link } from 'react-router'
import { cn } from 'cn'
import type { ClipInfo } from '@/api/client'
import { ScoreRing } from '@/components/clip/ScoreRing'
import { StatusChip } from '@/components/clip/StatusChip'
import { ActionButton } from '@/components/common/ActionButton'
import { Panel } from '@/components/common/Panel'
import { formatTime } from '@/lib/format'

interface ClipCardProps {
  videoId: string
  clip: ClipInfo
  active?: boolean
  busy?: boolean
  onDecision: (decision: 'pending' | 'approved' | 'rejected') => void
  onSchedule?: () => void
  onFocus?: () => void
}

function PartBar({ label, value }: { label: string; value: number }) {
  const clamped = Math.max(0, Math.min(100, Math.round(value)))
  return (
    <div className="flex flex-col gap-1">
      <div className="flex justify-between text-small text-ink-muted">
        <span>{label}</span>
        <span className="tabular-nums">{clamped}</span>
      </div>
      <div className="h-1.5 w-full overflow-hidden rounded-full bg-elevated">
        <div
          className={cn(
            'h-full rounded-full transition-all',
            clamped >= 75 ? 'bg-lime' : clamped >= 50 ? 'bg-cyan' : 'bg-coral',
          )}
          style={{ width: `${clamped}%` }}
        />
      </div>
    </div>
  )
}

export function ClipCard({
  videoId,
  clip,
  active = false,
  busy = false,
  onDecision,
  onSchedule,
  onFocus,
}: ClipCardProps) {
  const [copied, setCopied] = useState(false)
  const approved = clip.decision === 'approved'
  const rejected = clip.decision === 'rejected'

  async function copyPostText() {
    const text = `${clip.headline}\n\n${clip.description}\n\n${clip.hashtags.join(' ')}`
    await navigator.clipboard.writeText(text)
    setCopied(true)
    window.setTimeout(() => setCopied(false), 2000)
  }

  return (
    <Panel
      onClick={onFocus}
      className={cn(
        'flex flex-col gap-4 transition-opacity',
        approved && 'border-lime/70',
        rejected && 'opacity-60',
        active && 'ring-2 ring-cyan',
      )}
    >
      <video
        key={clip.version}
        src={`/api/clips/${clip.id}/file?v=${clip.version}`}
        poster={clip.has_thumb ? `/api/clips/${clip.id}/thumbnail?v=${clip.version}` : undefined}
        controls
        playsInline
        preload="metadata"
        className="aspect-[9/16] w-full rounded-card bg-black"
        onPlay={(event) =>
          document.querySelectorAll('video').forEach((other) => {
            if (other !== event.currentTarget) other.pause()
          })
        }
      />

      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0 flex-1">
          <div className="mb-1 flex flex-wrap items-center gap-2">
            <span className="text-small text-ink-muted tabular-nums">
              {formatTime(clip.duration)}
            </span>
            {approved ? <StatusChip status="approved" label="Approved" /> : null}
            {rejected ? <StatusChip status="rejected" label="Rejected" /> : null}
          </div>
          <h2 className="font-heading text-section leading-snug font-semibold break-words text-ink">
            {clip.headline}
          </h2>
        </div>
        <ScoreRing value={clip.score} label="Potential" size={68} />
      </div>

      <div className="flex flex-col gap-2">
        <PartBar label="Hook" value={clip.hook} />
        <PartBar label="Pacing" value={clip.pacing} />
        <PartBar label="Engagement" value={clip.engagement} />
      </div>

      <details className="rounded-control bg-elevated/60 px-3 py-2 text-small">
        <summary className="flex min-h-8 cursor-pointer items-center font-medium text-ink">
          Why this clip
        </summary>
        <p className="pt-2 leading-relaxed text-ink-muted">{clip.reason}</p>
      </details>

      <div className="mt-auto flex flex-wrap gap-2">
        <ActionButton
          tone={approved ? 'primary' : 'secondary'}
          disabled={busy}
          aria-pressed={approved}
          onClick={() => onDecision(approved ? 'pending' : 'approved')}
          className="flex-1"
        >
          <Check className="size-4" aria-hidden />
          Approve
        </ActionButton>
        <ActionButton
          tone={rejected ? 'danger' : 'secondary'}
          disabled={busy}
          aria-pressed={rejected}
          onClick={() => onDecision(rejected ? 'pending' : 'rejected')}
          className="flex-1"
        >
          <X className="size-4" aria-hidden />
          Reject
        </ActionButton>
      </div>

      <div className="flex flex-wrap gap-2">
        <Link
          to={`/projects/${videoId}/clips/${clip.id}`}
          className="inline-flex min-h-11 flex-1 items-center justify-center gap-2 rounded-control border border-input bg-elevated/60 px-4 font-medium text-ink transition-colors hover:bg-elevated focus-visible:outline-none focus-visible:ring-3 focus-visible:ring-ring/50"
        >
          <Pencil className="size-4" aria-hidden />
          Edit
        </Link>
        {approved && onSchedule ? (
          <ActionButton tone="secondary" onClick={onSchedule} className="flex-1">
            <CalendarPlus className="size-4" aria-hidden />
            Schedule
          </ActionButton>
        ) : null}
      </div>

      <ActionButton
        tone="secondary"
        onClick={() => void copyPostText()}
        className="w-full"
      >
        <Copy className="size-4" aria-hidden />
        {copied ? 'Copied' : 'Copy post text'}
      </ActionButton>
    </Panel>
  )
}
