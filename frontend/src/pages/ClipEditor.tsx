import { useEffect, useRef, useState } from 'react'
import { ArrowLeft, Film, Pause, Play } from 'lucide-react'
import { Link, useParams } from 'react-router'
import { cn } from 'cn'
import { useClips, useSaveClip, useTranscript, useVideo, useWaveform } from '@/api/studio'
import { ActionButton } from '@/components/common/ActionButton'
import { ChoiceGroup } from '@/components/common/ChoiceGroup'
import { EmptyState } from '@/components/common/EmptyState'
import { ErrorBox } from '@/components/common/ErrorBox'
import { PageHeader } from '@/components/common/PageHeader'
import { Panel } from '@/components/common/Panel'
import { PhoneFrame } from '@/components/common/PhoneFrame'
import { showToast } from '@/components/common/Toast'
import { CaptionsTab } from '@/components/editor/CaptionsTab'
import { DetailsTab } from '@/components/editor/DetailsTab'
import { FramingTab } from '@/components/editor/FramingTab'
import { RemakeButton } from '@/components/editor/RemakeButton'
import { ThumbnailTab } from '@/components/editor/ThumbnailTab'
import { Skeleton } from '@/components/ui/skeleton'
import { formatTime } from '@/lib/format'

type EditorTab = 'look' | 'frame' | 'sound' | 'words' | 'cover'

const TAB_OPTIONS: { value: EditorTab; label: string }[] = [
  { value: 'look', label: 'Look' },
  { value: 'frame', label: 'Frame' },
  { value: 'sound', label: 'Sound' },
  { value: 'words', label: 'Words' },
  { value: 'cover', label: 'Cover' },
]

export function ClipEditor() {
  const { videoId = '', clipId = '' } = useParams()
  const videoQuery = useVideo(videoId)
  const clips = useClips(videoId)
  const transcript = useTranscript(videoId)
  const waveform = useWaveform(videoId)
  const saveCut = useSaveClip(videoId)

  const [tab, setTab] = useState<EditorTab>('look')
  const [dirty, setDirty] = useState(false)
  const [showOriginal, setShowOriginal] = useState(false)
  const [playing, setPlaying] = useState(false)
  const [currentTime, setCurrentTime] = useState(0)
  const [draftStart, setDraftStart] = useState<number | null>(null)
  const [draftEnd, setDraftEnd] = useState<number | null>(null)
  const videoRef = useRef<HTMLVideoElement | null>(null)

  const clip = clips.data?.clips.find((item) => item.id === clipId)
  const isShortMode = videoQuery.data?.video.mode === 'short'
  const minSeconds = isShortMode ? 3 : 20
  const maxSeconds = 90

  const activeStart = draftStart ?? clip?.start ?? 0
  const activeEnd = draftEnd ?? clip?.end ?? 0
  const cutLength = Math.max(0, activeEnd - activeStart)
  const cutValid = cutLength >= minSeconds && cutLength <= maxSeconds
  const cutChanged =
    clip !== undefined &&
    (Math.abs(activeStart - clip.start) > 0.01 || Math.abs(activeEnd - clip.end) > 0.01)

  useEffect(() => {
    if (!dirty && !cutChanged) return
    function warn(event: BeforeUnloadEvent) {
      event.preventDefault()
    }
    window.addEventListener('beforeunload', warn)
    return () => window.removeEventListener('beforeunload', warn)
  }, [dirty, cutChanged])

  if (clips.isPending) {
    return (
      <>
        <PageHeader title="Edit clip" />
        <div className="grid gap-4 xl:grid-cols-[330px_1fr_360px]">
          <Skeleton className="h-96 w-full rounded-card" />
          <Skeleton className="aspect-[9/16] w-full max-w-[320px] justify-self-center rounded-card" />
          <Skeleton className="h-96 w-full rounded-card" />
        </div>
      </>
    )
  }

  if (clips.isError) {
    return (
      <>
        <PageHeader title="Edit clip" />
        <ErrorBox message={clips.error.message} onRetry={() => void clips.refetch()} />
      </>
    )
  }

  if (!clip) {
    return (
      <>
        <PageHeader title="Edit clip" />
        <EmptyState
          icon={Film}
          title="Clip not found"
          text="This clip may have been deleted."
          action={
            <Link
              to={`/projects/${videoId}`}
              className="inline-flex min-h-11 items-center gap-2 rounded-control border border-input bg-elevated/60 px-4 font-medium text-ink"
            >
              <ArrowLeft className="size-4" aria-hidden />
              Back to project
            </Link>
          }
        />
      </>
    )
  }

  const nearbySentences = (transcript.data?.sentences ?? []).filter(
    (s) => s.end >= clip.start - 30 && s.start <= clip.end + 30,
  )

  function togglePlayback() {
    const el = videoRef.current
    if (!el) return
    if (el.paused) void el.play()
    else el.pause()
  }

  function handleSaveCut() {
    if (!clip || !cutValid) return
    saveCut.mutate(
      { clipId: clip.id, changes: { start: activeStart, end: activeEnd } },
      {
        onSuccess: () => {
          setDraftStart(null)
          setDraftEnd(null)
          setDirty(false)
          showToast('Cut saved')
        },
      },
    )
  }

  return (
    <div className="flex flex-col gap-4 xl:h-[calc(100svh-3.5rem)]">
      {/* Studio top bar */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex min-w-0 flex-wrap items-center gap-2.5">
          <Link
            to={`/projects/${videoId}`}
            className="inline-flex min-h-11 items-center gap-1.5 rounded-control border border-input bg-elevated/60 px-3 text-small font-medium text-ink transition-colors hover:bg-elevated focus-visible:outline-none focus-visible:ring-3 focus-visible:ring-ring/50"
          >
            <ArrowLeft className="size-4" aria-hidden />
            <span className="max-w-[180px] truncate">
              {videoQuery.data?.video.title ?? 'Project'}
            </span>
          </Link>
          <span className="text-ink-muted" aria-hidden>
            /
          </span>
          <h1 className="font-heading min-w-0 truncate text-section font-semibold text-ink">
            {clip.headline}
          </h1>
          <span
            className={cn(
              'rounded-full border px-2.5 py-0.5 text-xs font-medium',
              dirty || cutChanged
                ? 'border-cyan/50 bg-cyan/15 text-cyan'
                : 'border-border bg-elevated/40 text-ink-muted',
            )}
          >
            {dirty || cutChanged ? 'Unsaved changes' : 'Saved'}
          </span>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <ActionButton
            tone="secondary"
            aria-pressed={showOriginal}
            onClick={() => setShowOriginal((prev) => !prev)}
          >
            {showOriginal ? 'Hide original' : 'Show original'}
          </ActionButton>
          <RemakeButton videoId={videoId} clip={clip} />
        </div>
      </div>

      {/* Main 3-column workspace */}
      <div className="grid min-h-0 flex-1 gap-4 xl:grid-cols-[330px_1fr_360px]">
        {/* Middle video stage appears first on phone (< 1280 px) */}
        <div className="order-1 flex min-h-0 flex-col items-center justify-center gap-3 rounded-card border border-border bg-stage p-4 xl:order-2">
          <div className="flex min-h-0 w-full flex-1 flex-wrap items-center justify-center gap-4">
            <PhoneFrame safeBox className="max-h-[54svh] w-auto xl:max-h-[56svh]">
              <video
                ref={videoRef}
                key={clip.version}
                src={`/api/clips/${clip.id}/file?v=${clip.version}`}
                poster={
                  clip.has_thumb
                    ? `/api/clips/${clip.id}/thumbnail?v=${clip.version}`
                    : undefined
                }
                controls
                playsInline
                preload="metadata"
                onPlay={() => setPlaying(true)}
                onPause={() => setPlaying(false)}
                onTimeUpdate={(e) => setCurrentTime(e.currentTarget.currentTime)}
                className="h-full w-full bg-black object-contain"
              />
            </PhoneFrame>
            {showOriginal ? (
              <div className="flex w-full max-w-[300px] flex-col gap-1.5">
                <p className="text-xs text-ink-muted">Original video</p>
                <video
                  src={`/api/videos/${videoId}/preview`}
                  controls
                  playsInline
                  muted
                  preload="metadata"
                  className="aspect-video w-full rounded-control border border-border bg-black"
                  onLoadedMetadata={(e) => {
                    e.currentTarget.currentTime = activeStart
                  }}
                  onTimeUpdate={(e) => {
                    if (e.currentTarget.currentTime >= activeEnd) e.currentTarget.pause()
                  }}
                />
              </div>
            ) : null}
          </div>
          <p className="text-xs text-ink-muted">Dashed box: keep words inside it</p>
        </div>

        {/* Right tools panel */}
        <div className="order-2 flex min-h-0 flex-col gap-3 xl:order-3 xl:overflow-y-auto">
          <ChoiceGroup
            label="Tools"
            value={tab}
            options={TAB_OPTIONS}
            onChange={(next) => setTab(next)}
          />
          {tab === 'look' ? (
            <DetailsTab
              key={`look-${clip.version}`}
              videoId={videoId}
              clip={clip}
              section="look"
              onDirtyChange={setDirty}
            />
          ) : tab === 'frame' ? (
            <FramingTab
              key={`frame-${clip.version}`}
              videoId={videoId}
              clip={clip}
              onDirtyChange={setDirty}
            />
          ) : tab === 'sound' ? (
            <DetailsTab
              key={`sound-${clip.version}`}
              videoId={videoId}
              clip={clip}
              section="sound"
              onDirtyChange={setDirty}
            />
          ) : tab === 'words' ? (
            <CaptionsTab
              key={`words-${clip.version}`}
              videoId={videoId}
              clip={clip}
              onDirtyChange={setDirty}
            />
          ) : (
            <ThumbnailTab
              key={`cover-${clip.version}`}
              videoId={videoId}
              clip={clip}
              onDirtyChange={setDirty}
            />
          )}
        </div>

        {/* Left transcript + sentence trimming panel */}
        <Panel className="order-3 flex min-h-0 flex-col gap-3 xl:order-1 xl:overflow-y-auto">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="font-heading text-section font-semibold text-ink">Transcript</h2>
            <span
              className={cn(
                'text-xs font-medium tabular-nums',
                cutValid ? 'text-lime' : 'text-coral',
              )}
            >
              {formatTime(cutLength)} ({minSeconds}–{maxSeconds} s)
            </span>
          </div>

          {cutChanged ? (
            <div className="flex flex-wrap items-center gap-2 rounded-control border border-violet/50 bg-elevated/50 p-2.5">
              <ActionButton
                tone="secondary"
                disabled={!cutValid}
                busy={saveCut.isPending}
                onClick={handleSaveCut}
              >
                Save cut
              </ActionButton>
              <ActionButton
                tone="secondary"
                disabled={saveCut.isPending}
                onClick={() => {
                  setDraftStart(null)
                  setDraftEnd(null)
                }}
              >
                Reset
              </ActionButton>
            </div>
          ) : null}
          {saveCut.isError ? <ErrorBox message={saveCut.error.message} /> : null}

          {transcript.isPending ? (
            <Skeleton className="h-48 w-full rounded-control" />
          ) : transcript.isError ? (
            <ErrorBox
              message={transcript.error.message}
              onRetry={() => void transcript.refetch()}
            />
          ) : nearbySentences.length === 0 ? (
            <p className="text-small text-ink-muted">No transcript sentences near this clip.</p>
          ) : (
            <div className="flex flex-col gap-2">
              {nearbySentences.map((s) => {
                const inside = s.end >= activeStart && s.start <= activeEnd
                return (
                  <div
                    key={s.id}
                    className={cn(
                      'flex flex-col gap-2 rounded-control border p-2.5 transition-colors',
                      inside
                        ? 'border-violet/45 bg-elevated text-ink'
                        : 'border-transparent bg-surface/30 text-ink-muted',
                    )}
                  >
                    <p className="text-small leading-relaxed">{s.text}</p>
                    <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
                      <span className="tabular-nums text-ink-muted">
                        {formatTime(s.start)} – {formatTime(s.end)}
                      </span>
                      <div className="flex gap-1.5">
                        <button
                          type="button"
                          onClick={() => setDraftStart(s.start)}
                          className="min-h-11 rounded-control border border-input bg-surface/80 px-2.5 text-xs font-medium text-ink hover:bg-elevated focus-visible:outline-none focus-visible:ring-3 focus-visible:ring-ring/50"
                        >
                          Start here
                        </button>
                        <button
                          type="button"
                          onClick={() => setDraftEnd(s.end)}
                          className="min-h-11 rounded-control border border-input bg-surface/80 px-2.5 text-xs font-medium text-ink hover:bg-elevated focus-visible:outline-none focus-visible:ring-3 focus-visible:ring-ring/50"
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
        </Panel>
      </div>

      {/* Bottom sentence-block timeline (desktop / tablet) */}
      <Panel className="hidden flex-col gap-2.5 p-3 md:flex">
        <div className="flex items-center justify-between gap-3">
          <div className="flex items-center gap-3">
            <ActionButton tone="secondary" onClick={togglePlayback}>
              {playing ? (
                <Pause className="size-4" aria-hidden />
              ) : (
                <Play className="size-4" aria-hidden />
              )}
              {playing ? 'Pause' : 'Play'}
            </ActionButton>
            <span className="text-small text-ink tabular-nums">
              {formatTime(currentTime)} of {formatTime(clip.duration)}
            </span>
          </div>
          <span className="text-xs text-ink-muted">
            Arrow keys adjust start/end; buttons snap to sentences
          </span>
        </div>

        {(waveform.data?.peaks.length ?? 0) > 0 ? (
          <div className="flex flex-col gap-2">
            <div className="relative flex h-14 items-center gap-0.5 rounded-control bg-stage px-2">
              {(waveform.data?.peaks ?? []).map((h, i, arr) => {
                const totalDur = waveform.data?.duration || videoQuery.data?.video.duration || 1
                const barTime = (i / Math.max(1, arr.length)) * totalDur
                const inClip = barTime >= activeStart && barTime <= activeEnd
                return (
                  <div
                    key={i}
                    style={{ height: `${Math.max(12, Math.round(h * 100))}%` }}
                    className={cn(
                      'flex-1 rounded-full transition-colors',
                      inClip ? 'bg-violet' : 'bg-ink-muted/35',
                    )}
                  />
                )
              })}
            </div>
            <div className="grid grid-cols-2 gap-3 text-xs text-ink-muted">
              <label className="flex items-center gap-2">
                <span className="shrink-0 tabular-nums">Start {formatTime(activeStart)}</span>
                <input
                  type="range"
                  aria-label="Clip start time"
                  min={0}
                  max={Math.max(1, videoQuery.data?.video.duration ?? clip.end + 30)}
                  step={0.5}
                  value={activeStart}
                  onChange={(e) => {
                    const v = Number(e.target.value)
                    const snapped = nearbySentences.reduce(
                      (best, s) => (Math.abs(s.start - v) < 1.2 ? s.start : best),
                      v,
                    )
                    setDraftStart(snapped)
                  }}
                  className="h-6 flex-1 accent-lime"
                />
              </label>
              <label className="flex items-center gap-2">
                <span className="shrink-0 tabular-nums">End {formatTime(activeEnd)}</span>
                <input
                  type="range"
                  aria-label="Clip end time"
                  min={0}
                  max={Math.max(1, videoQuery.data?.video.duration ?? clip.end + 30)}
                  step={0.5}
                  value={activeEnd}
                  onChange={(e) => {
                    const v = Number(e.target.value)
                    const snapped = nearbySentences.reduce(
                      (best, s) => (Math.abs(s.end - v) < 1.2 ? s.end : best),
                      v,
                    )
                    setDraftEnd(snapped)
                  }}
                  className="h-6 flex-1 accent-lime"
                />
              </label>
            </div>
          </div>
        ) : null}

        <div className="flex gap-1 overflow-hidden">
          {nearbySentences.slice(0, 12).map((s) => {
            const inside = s.end >= activeStart && s.start <= activeEnd
            const weight = Math.max(1, Math.round(s.end - s.start))
            return (
              <button
                key={s.id}
                type="button"
                title={s.text}
                onClick={() => setDraftStart(s.start)}
                style={{ flexGrow: weight }}
                className={cn(
                  'min-h-11 min-w-0 truncate rounded-control border px-2 text-xs transition-colors focus-visible:outline-none focus-visible:ring-3 focus-visible:ring-ring/50',
                  inside
                    ? 'border-violet bg-violet/25 text-ink'
                    : 'border-border bg-elevated/40 text-ink-muted hover:text-ink',
                )}
              >
                {s.text}
              </button>
            )
          })}
        </div>
      </Panel>
    </div>
  )
}
