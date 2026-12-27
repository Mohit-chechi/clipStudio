import { useEffect, useRef, useState } from 'react'
import { cn } from 'cn'
import type { ClipInfo } from '@/api/client'
import { useSaveClip, useTranscript } from '@/api/studio'
import { ActionButton } from '@/components/common/ActionButton'
import { ErrorBox } from '@/components/common/ErrorBox'
import { Panel } from '@/components/common/Panel'
import { Skeleton } from '@/components/ui/skeleton'
import { formatTime } from '@/lib/format'

interface CutTabProps {
  videoId: string
  clip: ClipInfo
  minSeconds?: number
  onDirtyChange: (dirty: boolean) => void
}

export function CutTab({ videoId, clip, minSeconds = 20, onDirtyChange }: CutTabProps) {
  const transcript = useTranscript(videoId)
  const save = useSaveClip(videoId)
  const videoRef = useRef<HTMLVideoElement | null>(null)
  const [start, setStart] = useState(clip.start)
  const [end, setEnd] = useState(clip.end)
  const [savedMsg, setSavedMsg] = useState(false)

  const length = end - start
  const valid = length >= minSeconds && length <= 90

  useEffect(() => {
    const el = videoRef.current
    if (el && el.readyState >= 1) {
      el.currentTime = start
    }
  }, [start])

  function pickStart(nextStart: number) {
    setStart(nextStart)
    setSavedMsg(false)
    onDirtyChange(true)
  }

  function pickEnd(nextEnd: number) {
    setEnd(nextEnd)
    setSavedMsg(false)
    onDirtyChange(true)
  }

  function handleSave() {
    if (!valid) return
    save.mutate(
      { clipId: clip.id, changes: { start, end } },
      {
        onSuccess: () => {
          onDirtyChange(false)
          setSavedMsg(true)
        },
      },
    )
  }

  const sentences = (transcript.data?.sentences ?? []).filter(
    (s) => s.end >= clip.start - 30 && s.start <= clip.end + 30,
  )

  return (
    <Panel className="flex flex-col gap-5">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="font-heading text-section font-semibold text-ink">Trim by sentence</h2>
        <span
          className={cn(
            'text-small font-medium tabular-nums',
            valid ? 'text-lime' : 'text-coral',
          )}
        >
          Length: {formatTime(length)} ({length.toFixed(1)} s)
        </span>
      </div>

      <div className="overflow-hidden rounded-card bg-black">
        <video
          ref={videoRef}
          src={`/api/videos/${videoId}/preview`}
          controls
          playsInline
          preload="metadata"
          className="aspect-video w-full bg-black"
          onLoadedMetadata={(e) => {
            e.currentTarget.currentTime = start
          }}
          onTimeUpdate={(e) => {
            if (e.currentTarget.currentTime >= end) e.currentTarget.pause()
          }}
        />
      </div>

      {transcript.isPending ? (
        <div className="flex flex-col gap-2">
          <Skeleton className="h-16 w-full rounded-control" />
          <Skeleton className="h-16 w-full rounded-control" />
          <Skeleton className="h-16 w-full rounded-control" />
        </div>
      ) : transcript.isError ? (
        <ErrorBox message={transcript.error.message} onRetry={() => void transcript.refetch()} />
      ) : sentences.length === 0 ? (
        <p className="text-ink-muted">No sentences found near this clip.</p>
      ) : (
        <div className="flex max-h-96 flex-col gap-2 overflow-y-auto pr-1">
          {sentences.map((s) => {
            const inside = s.end > start && s.start < end
            return (
              <div
                key={s.id}
                className={cn(
                  'flex flex-col gap-2 rounded-control border p-3',
                  inside
                    ? 'border-violet/60 bg-violet/15'
                    : 'border-border bg-elevated/40',
                )}
              >
                <p className="leading-relaxed text-ink">{s.text}</p>
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="text-small text-ink-muted tabular-nums">
                    {formatTime(s.start)} – {formatTime(s.end)}
                  </span>
                  <div className="flex flex-wrap gap-2">
                    <ActionButton
                      tone="secondary"
                      onClick={() => pickStart(s.start)}
                      className="px-3 text-small"
                    >
                      Start here
                    </ActionButton>
                    <ActionButton
                      tone="secondary"
                      onClick={() => pickEnd(s.end)}
                      className="px-3 text-small"
                    >
                      End here
                    </ActionButton>
                  </div>
                </div>
              </div>
            )
          })}
        </div>
      )}

      {!valid ? (
        <p className="text-small text-coral">
          Clips must be between {minSeconds} and 90 seconds long.
        </p>
      ) : null}
      {save.isError ? <ErrorBox message={save.error.message} /> : null}
      {savedMsg ? <p className="text-small text-lime">Cut saved.</p> : null}

      <div className="flex flex-col gap-2">
        <ActionButton tone="secondary" disabled={!valid} busy={save.isPending} onClick={handleSave}>
          Save cut
        </ActionButton>
        <p className="text-small text-ink-muted">
          Press “Apply changes to video” to cut the new clip and refresh its thumbnail.
        </p>
      </div>
    </Panel>
  )
}
