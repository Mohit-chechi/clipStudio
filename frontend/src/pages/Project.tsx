import { useEffect, useMemo, useRef, useState } from 'react'
import { useQueryClient } from '@tanstack/react-query'
import {
  Bell,
  CalendarPlus,
  Check,
  Copy,
  Download,
  Film,
  HelpCircle,
  Pencil,
  Plus,
  Sparkles,
  X,
} from 'lucide-react'
import { useNavigate, useParams } from 'react-router'
import { cn } from 'cn'
import type { ClipInfo } from '@/api/client'
import {
  downloadZip,
  useCancelVideo,
  useClips,
  useJob,
  useMoreClips,
  usePostKit,
  useRetryVideo,
  useSaveClip,
  useSuggestTitles,
  useVideo,
  type PostKitInfo,
} from '@/api/studio'
import { StatusChip } from '@/components/clip/StatusChip'
import { ActionButton } from '@/components/common/ActionButton'
import { EmptyState } from '@/components/common/EmptyState'
import { ErrorBox } from '@/components/common/ErrorBox'
import { PageHeader } from '@/components/common/PageHeader'
import { Panel } from '@/components/common/Panel'
import { PhoneFrame } from '@/components/common/PhoneFrame'
import { ScoreBar } from '@/components/common/ScoreBar'
import { showToast } from '@/components/common/Toast'
import { ManualClipDialog } from '@/components/project/ManualClipDialog'
import { ProgressSteps } from '@/components/project/ProgressSteps'
import { ScheduleDialog } from '@/components/schedule/ScheduleDialog'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import { Skeleton } from '@/components/ui/skeleton'
import { formatTime } from '@/lib/format'
import { videoStatus } from '@/lib/status'

function scoreToneClass(score: number): string {
  if (score >= 75) return 'text-lime'
  if (score >= 50) return 'text-cyan'
  return 'text-coral'
}

function decisionLabel(decision: ClipInfo['decision']): string {
  if (decision === 'approved') return 'approved'
  if (decision === 'rejected') return 'rejected'
  return 'new'
}

export function Project() {
  const queryClient = useQueryClient()
  const { videoId = '' } = useParams()
  const navigate = useNavigate()
  const query = useVideo(videoId)
  const retry = useRetryVideo(videoId)
  const cancel = useCancelVideo(videoId)
  const moreClips = useMoreClips(videoId)
  const isReady = query.data?.video.status === 'ready'
  const clipsQuery = useClips(videoId, isReady)
  const saveClip = useSaveClip(videoId)

  const [activeIndex, setActiveIndex] = useState(0)
  const [scheduleClip, setScheduleClip] = useState<ClipInfo | null>(null)
  const [scheduledNotice, setScheduledNotice] = useState(false)
  const [manualOpen, setManualOpen] = useState(false)
  const [watchJobId, setWatchJobId] = useState<string | null>(null)
  const [titleChoices, setTitleChoices] = useState<{ clipId: string; titles: string[] } | null>(null)
  const [postKitData, setPostKitData] = useState<PostKitInfo | null>(null)
  const [notifyEnabled, setNotifyEnabled] = useState(false)
  const prevStatusRef = useRef<string | null>(null)
  const [zipBusy, setZipBusy] = useState(false)
  const [zipError, setZipError] = useState<string | null>(null)
  const [helpOpen, setHelpOpen] = useState(false)
  const videoRef = useRef<HTMLVideoElement | null>(null)

  const videoStatusNow = query.data?.video.status ?? null
  useEffect(() => {
    const prev = prevStatusRef.current
    prevStatusRef.current = videoStatusNow
    if (
      notifyEnabled &&
      prev &&
      (prev === 'waiting' || prev === 'working') &&
      (videoStatusNow === 'ready' || videoStatusNow === 'failed') &&
      typeof Notification !== 'undefined' &&
      Notification.permission === 'granted'
    ) {
      new Notification('ClipStudio', {
        body:
          videoStatusNow === 'ready'
            ? `"${query.data?.video.title ?? 'Project'}" is ready!`
            : `"${query.data?.video.title ?? 'Project'}" failed to process.`,
      })
    }
  }, [notifyEnabled, videoStatusNow, query.data?.video.title])

  const watchedJob = useJob(watchJobId)
  const watchState = watchedJob.data?.job.status
  const watchBusy = watchJobId !== null && watchState !== 'done' && watchState !== 'failed'

  useEffect(() => {
    if (watchState === 'done') {
      void queryClient.invalidateQueries({ queryKey: ['clips', videoId] })
      showToast('Clips updated')
      setWatchJobId(null)
    }
  }, [watchState, queryClient, videoId])

  const clips = useMemo(() => clipsQuery.data?.clips ?? [], [clipsQuery.data])
  const safeIndex = clips.length === 0 ? 0 : Math.min(activeIndex, clips.length - 1)
  const current = clips[safeIndex] ?? null
  const suggestTitles = useSuggestTitles(current?.id ?? '')
  const postKit = usePostKit(current?.id ?? '')

  function setDecisionAndAdvance(clip: ClipInfo, next: ClipInfo['decision']) {
    const toggled: ClipInfo['decision'] = clip.decision === next ? 'pending' : next
    saveClip.mutate(
      { clipId: clip.id, changes: { decision: toggled } },
      {
        onSuccess: () => {
          showToast(
            toggled === 'approved'
              ? 'Clip approved'
              : toggled === 'rejected'
                ? 'Clip rejected'
                : 'Clip reset to new',
          )
          if (toggled === 'approved' || toggled === 'rejected') {
            const nextNew = clips.findIndex(
              (c, idx) => idx > safeIndex && c.decision === 'pending',
            )
            if (nextNew !== -1) setActiveIndex(nextNew)
          }
        },
      },
    )
  }

  async function handleCopyPost(clip: ClipInfo) {
    try {
      await navigator.clipboard.writeText(
        `${clip.headline}\n\n${clip.description}\n\n${clip.hashtags.join(' ')}`,
      )
      showToast('Copied')
    } catch {
      setZipError('Could not copy to clipboard. Please copy manually.')
    }
  }

  async function handleDownloadZip() {
    setZipBusy(true)
    setZipError(null)
    try {
      await downloadZip(videoId)
      showToast('ZIP download started')
    } catch (err) {
      setZipError(err instanceof Error ? err.message : 'Could not make the ZIP file.')
    } finally {
      setZipBusy(false)
    }
  }

  useEffect(() => {
    if (!isReady || clips.length === 0) return

    function handleKey(event: KeyboardEvent) {
      const target = event.target as HTMLElement | null
      const tag = target?.tagName
      if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT' || target?.isContentEditable) {
        return
      }
      if (event.ctrlKey || event.metaKey || event.altKey) return

      const key = event.key.toLowerCase()
      const active = clips[safeIndex]
      if (key === 'j') {
        event.preventDefault()
        setActiveIndex((prev) => Math.min(clips.length - 1, prev + 1))
      } else if (key === 'k') {
        event.preventDefault()
        setActiveIndex((prev) => Math.max(0, prev - 1))
      } else if (key === 'a' && active) {
        event.preventDefault()
        setDecisionAndAdvance(active, 'approved')
      } else if (key === 'r' && active) {
        event.preventDefault()
        setDecisionAndAdvance(active, 'rejected')
      } else if (key === 'e' && active) {
        event.preventDefault()
        void navigate(`/projects/${videoId}/clips/${active.id}`)
      } else if (event.code === 'Space' && videoRef.current) {
        event.preventDefault()
        if (videoRef.current.paused) void videoRef.current.play()
        else videoRef.current.pause()
      } else if (event.key === '?') {
        event.preventDefault()
        setHelpOpen((prev) => !prev)
      }
    }

    window.addEventListener('keydown', handleKey)
    return () => window.removeEventListener('keydown', handleKey)
  })

  if (query.isPending) {
    return (
      <>
        <PageHeader title="Project" />
        <Skeleton className="h-96 w-full rounded-card" />
      </>
    )
  }

  if (query.isError) {
    return (
      <>
        <PageHeader title="Project" />
        <ErrorBox message={query.error.message} onRetry={() => void query.refetch()} />
      </>
    )
  }

  const { video, job } = query.data
  const chip = videoStatus(video)
  const approvedCount = clips.filter((c) => c.decision === 'approved').length

  return (
    <div className="flex flex-col gap-4 xl:h-[calc(100svh-3.5rem)]">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex min-w-0 flex-wrap items-center gap-3">
          <h1 className="font-heading min-w-0 text-section font-semibold break-words text-ink md:text-page">
            {video.title}
          </h1>
          <StatusChip status={chip.status} label={chip.label} />
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {!isReady && video.status !== 'failed' && typeof Notification !== 'undefined' ? (
            <ActionButton
              tone="secondary"
              onClick={async () => {
                if (Notification.permission === 'granted') {
                  setNotifyEnabled(true)
                  showToast('We will notify you when it finishes')
                  return
                }
                const perm = await Notification.requestPermission()
                if (perm === 'granted') {
                  setNotifyEnabled(true)
                  showToast('We will notify you when it finishes')
                }
              }}
            >
              <Bell className="size-4" aria-hidden />
              {notifyEnabled ? 'Notifications on' : 'Notify me'}
            </ActionButton>
          ) : null}
          {isReady ? (
            <>
              <ActionButton
                tone="secondary"
                busy={moreClips.isPending || watchBusy}
                onClick={() =>
                  moreClips.mutate(undefined, {
                    onSuccess: (data) => {
                      setWatchJobId(data.job.id)
                      showToast('Finding more clips...')
                    },
                  })
                }
              >
                <Sparkles className="size-4" aria-hidden />
                Find more clips
              </ActionButton>
              <ActionButton tone="secondary" onClick={() => setManualOpen(true)}>
                <Plus className="size-4" aria-hidden />
                Make a clip myself
              </ActionButton>
            </>
          ) : null}
          {isReady && clips.length > 0 ? (
            <button
              type="button"
              onClick={() => setHelpOpen(true)}
              aria-label="Keyboard shortcuts"
              title="Keyboard shortcuts (?)"
              className="inline-flex size-11 items-center justify-center rounded-control border border-input bg-elevated/60 text-ink-muted transition-colors hover:bg-elevated hover:text-ink focus-visible:outline-none focus-visible:ring-3 focus-visible:ring-ring/50"
            >
              <HelpCircle className="size-5" aria-hidden />
            </button>
          ) : null}
          {isReady && approvedCount > 0 ? (
            <ActionButton busy={zipBusy} onClick={() => void handleDownloadZip()}>
              <Download className="size-4" aria-hidden />
              Download {approvedCount} approved
            </ActionButton>
          ) : null}
        </div>
      </div>

      {scheduledNotice ? (
        <p className="text-small text-lime">Clip queued for YouTube. Check Schedule for status.</p>
      ) : null}
      {zipError ? <ErrorBox message={zipError} /> : null}
      {saveClip.isError ? <ErrorBox message={saveClip.error.message} /> : null}
      {moreClips.isError ? <ErrorBox message={moreClips.error.message} /> : null}
      {watchState === 'failed' ? (
        <ErrorBox message={watchedJob.data?.job.error ?? 'Could not finish that job.'} />
      ) : null}

      {isReady ? (
        clipsQuery.isPending ? (
          <div className="grid gap-4 xl:grid-cols-[300px_1fr_340px]">
            <Skeleton className="h-96 w-full rounded-card" />
            <Skeleton className="h-96 w-full rounded-card" />
            <Skeleton className="h-96 w-full rounded-card" />
          </div>
        ) : clipsQuery.isError ? (
          <ErrorBox message={clipsQuery.error.message} onRetry={() => void clipsQuery.refetch()} />
        ) : clips.length === 0 || !current ? (
          <EmptyState
            icon={Film}
            title="No clips yet"
            text="This video did not produce any clips. Try again with a clearer talking video."
          />
        ) : (
          <div className="grid min-h-0 flex-1 gap-4 xl:grid-cols-[300px_1fr_340px]">
            {/* Middle stage comes first on phones (< 1280 px) */}
            <div className="order-1 flex min-h-0 flex-col items-center justify-center gap-4 rounded-card border border-border bg-stage p-4 xl:order-2">
              <div className="flex min-h-0 flex-1 items-center justify-center">
                <PhoneFrame className="max-h-[58svh] w-auto xl:max-h-[68svh]">
                  <video
                    ref={videoRef}
                    key={`${current.id}-${current.version}`}
                    src={`/api/clips/${current.id}/file?v=${current.version}`}
                    poster={
                      current.has_thumb
                        ? `/api/clips/${current.id}/thumbnail?v=${current.version}`
                        : undefined
                    }
                    controls
                    playsInline
                    preload="metadata"
                    className="h-full w-full bg-black object-contain"
                  />
                </PhoneFrame>
              </div>
              <div className="flex flex-wrap items-center justify-center gap-2">
                <button
                  type="button"
                  disabled={saveClip.isPending}
                  onClick={() => setDecisionAndAdvance(current, 'rejected')}
                  className={cn(
                    'inline-flex min-h-11 items-center gap-2 rounded-control border px-4 text-small font-medium transition-colors active:translate-y-px focus-visible:outline-none focus-visible:ring-3 focus-visible:ring-ring/50 disabled:opacity-50',
                    current.decision === 'rejected'
                      ? 'border-coral bg-coral/25 text-ink'
                      : 'border-coral/50 bg-coral/10 text-coral hover:bg-coral/20',
                  )}
                >
                  <X className="size-4" aria-hidden />
                  Reject
                  <span className="hidden rounded border border-border px-1.5 text-xs text-ink-muted sm:inline">
                    R
                  </span>
                </button>
                <ActionButton
                  tone="secondary"
                  onClick={() => void navigate(`/projects/${videoId}/clips/${current.id}`)}
                >
                  <Pencil className="size-4" aria-hidden />
                  Edit
                  <span className="hidden rounded border border-border px-1.5 text-xs text-ink-muted sm:inline">
                    E
                  </span>
                </ActionButton>
                <button
                  type="button"
                  disabled={saveClip.isPending}
                  onClick={() => setDecisionAndAdvance(current, 'approved')}
                  className={cn(
                    'inline-flex min-h-11 items-center gap-2 rounded-control border px-4 text-small font-medium transition-colors active:translate-y-px focus-visible:outline-none focus-visible:ring-3 focus-visible:ring-ring/50 disabled:opacity-50',
                    current.decision === 'approved'
                      ? 'border-lime bg-lime/25 text-ink'
                      : 'border-lime/50 bg-lime/10 text-lime hover:bg-lime/20',
                  )}
                >
                  <Check className="size-4" aria-hidden />
                  Approve
                  <span className="hidden rounded border border-border px-1.5 text-xs text-ink-muted sm:inline">
                    A
                  </span>
                </button>
              </div>
            </div>

            {/* Left clip selector: horizontal strip on phone, scrollable column on xl */}
            <Panel className="order-2 flex min-h-0 flex-row gap-2 overflow-x-auto p-3 xl:order-1 xl:flex-col xl:overflow-x-hidden xl:overflow-y-auto">
              {clips.map((clip, idx) => {
                const selected = idx === safeIndex
                return (
                  <button
                    key={clip.id}
                    type="button"
                    onClick={() => setActiveIndex(idx)}
                    className={cn(
                      'flex w-52 shrink-0 items-center gap-3 rounded-control border p-2 text-left transition-colors duration-200 focus-visible:outline-none focus-visible:ring-3 focus-visible:ring-ring/50 xl:w-full',
                      selected
                        ? 'border-violet bg-elevated text-ink'
                        : 'border-transparent hover:bg-elevated/50',
                      clip.decision === 'rejected' && !selected && 'opacity-65',
                    )}
                  >
                    <div className="h-[88px] w-[52px] shrink-0 overflow-hidden rounded-[8px] border border-border bg-stage">
                      {clip.has_thumb ? (
                        <img
                          src={`/api/clips/${clip.id}/thumbnail?v=${clip.version}`}
                          alt=""
                          className="h-full w-full object-cover object-top"
                        />
                      ) : (
                        <div className="grid h-full w-full place-items-center text-cyan">
                          <Film className="size-4" aria-hidden />
                        </div>
                      )}
                    </div>
                    <div className="min-w-0 flex-1">
                      <p className="line-clamp-2 text-small font-semibold leading-snug text-ink">
                        {clip.headline}
                      </p>
                      <p className="mt-1 text-xs text-ink-muted tabular-nums">
                        {formatTime(clip.duration)}, {decisionLabel(clip.decision)}
                      </p>
                    </div>
                    <span
                      className={cn(
                        'font-heading text-body font-medium tabular-nums',
                        clip.is_manual ? 'text-cyan text-xs' : scoreToneClass(clip.score),
                      )}
                    >
                      {clip.is_manual ? 'Hand made' : Math.round(clip.score)}
                    </span>
                  </button>
                )
              })}
            </Panel>

            {/* Right score and actions panel */}
            <Panel className="order-3 flex min-h-0 flex-col gap-5 overflow-y-auto">
              {current.is_manual ? (
                <div className="flex flex-col gap-1">
                  <span className="inline-flex w-fit rounded-full border border-cyan/50 bg-cyan/15 px-3 py-1 text-small font-medium text-cyan">
                    Hand made
                  </span>
                  <p className="text-small text-ink-muted">
                    Chosen by you directly from the transcript.
                  </p>
                </div>
              ) : (
                <>
                  <div className="flex items-center gap-4">
                    <span
                      className={cn(
                        'font-heading text-[44px] leading-none font-medium tabular-nums',
                        scoreToneClass(current.score),
                      )}
                    >
                      {Math.round(current.score)}
                    </span>
                    <div className="min-w-0">
                      <h2 className="font-heading text-section font-semibold text-ink">Potential</h2>
                      <p className="text-small text-ink-muted">
                        A guess to help you sort, not a promise.
                      </p>
                    </div>
                  </div>

                  <div className="flex flex-col gap-3">
                    <ScoreBar label="Hook" value={current.hook} tone="lime" />
                    <ScoreBar label="Pacing" value={current.pacing} tone="cyan" />
                    <ScoreBar label="Engagement" value={current.engagement} tone="violet" />
                  </div>
                </>
              )}

              <div className="flex flex-col gap-1.5">
                <h3 className="font-heading text-body font-semibold text-ink">Why this clip</h3>
                <p className="text-small leading-relaxed text-ink-muted">
                  {current.reason || 'Selected as a strong standalone moment.'}
                </p>
              </div>

              <div className="flex flex-col gap-2">
                <div className="flex items-center justify-between gap-2">
                  <h3 className="font-heading text-body font-semibold text-ink">Pick a title</h3>
                  <ActionButton
                    tone="secondary"
                    busy={suggestTitles.isPending}
                    onClick={() =>
                      suggestTitles.mutate(undefined, {
                        onSuccess: (data) =>
                          setTitleChoices({ clipId: current.id, titles: data.titles }),
                      })
                    }
                  >
                    Suggest titles
                  </ActionButton>
                </div>
                {suggestTitles.isError ? (
                  <ErrorBox message={suggestTitles.error.message} />
                ) : null}
                {titleChoices && titleChoices.clipId === current.id ? (
                  <div className="flex flex-col gap-1.5">
                    {titleChoices.titles.map((t) => (
                      <button
                        key={t}
                        type="button"
                        onClick={() =>
                          saveClip.mutate(
                            { clipId: current.id, changes: { headline: t } },
                            { onSuccess: () => showToast('Title saved') },
                          )
                        }
                        className={cn(
                          'min-h-11 rounded-control border px-3 py-2 text-left text-small transition-colors',
                          current.headline === t
                            ? 'border-violet bg-violet/20 text-ink'
                            : 'border-border bg-elevated/40 text-ink-muted hover:text-ink',
                        )}
                      >
                        {t}
                      </button>
                    ))}
                  </div>
                ) : null}
              </div>

              <div className="flex flex-col gap-1.5">
                <h3 className="font-heading text-body font-semibold text-ink">Post caption</h3>
                <p className="text-small leading-relaxed text-ink-muted">
                  {current.hashtags.join(' ')}
                </p>
              </div>

              <div className="mt-auto flex flex-col gap-2">
                <div className="flex flex-col gap-1.5">
                  <span className="text-xs font-medium text-ink-muted">Download as</span>
                  <div className="grid grid-cols-3 gap-2">
                    {(['9:16', '1:1', '16:9'] as const).map((ratio) => (
                      <a
                        key={ratio}
                        href={`/api/clips/${current.id}/export?aspect=${encodeURIComponent(ratio)}`}
                        download
                        className="inline-flex min-h-11 items-center justify-center rounded-control border border-input bg-elevated/60 px-2 text-xs font-medium text-ink transition-colors hover:bg-elevated focus-visible:outline-none focus-visible:ring-3 focus-visible:ring-ring/50"
                      >
                        {ratio}
                      </a>
                    ))}
                  </div>
                </div>
                {current.decision === 'approved' ? (
                  <ActionButton
                    tone="secondary"
                    onClick={() => {
                      setScheduledNotice(false)
                      setScheduleClip(current)
                    }}
                  >
                    <CalendarPlus className="size-4" aria-hidden />
                    Schedule on YouTube
                  </ActionButton>
                ) : null}
                <ActionButton
                  tone="secondary"
                  busy={postKit.isPending}
                  onClick={() =>
                    postKit.mutate(undefined, {
                      onSuccess: (data) => setPostKitData(data),
                    })
                  }
                >
                  <Sparkles className="size-4" aria-hidden />
                  Post kit
                </ActionButton>
                {postKit.isError ? <ErrorBox message={postKit.error.message} /> : null}
                <ActionButton tone="secondary" onClick={() => void handleCopyPost(current)}>
                  <Copy className="size-4" aria-hidden />
                  Copy post text
                </ActionButton>
              </div>
            </Panel>
          </div>
        )
      ) : (
        <div className="flex flex-col gap-4">
          {video.status === 'failed' ? (
            <ErrorBox
              message={job?.error ?? 'Could not finish processing this video.'}
              onRetry={() => retry.mutate()}
            />
          ) : null}
          {retry.isError ? <ErrorBox message={retry.error.message} /> : null}
          <ProgressSteps
            job={job}
            failed={video.status === 'failed'}
            onCancel={() => cancel.mutate()}
            cancelling={cancel.isPending}
            cancelError={cancel.isError ? cancel.error.message : null}
          />
        </div>
      )}

      <ScheduleDialog
        clip={scheduleClip}
        onClose={() => setScheduleClip(null)}
        onScheduled={() => setScheduledNotice(true)}
      />

      <ManualClipDialog
        open={manualOpen}
        videoId={videoId}
        minSeconds={video.mode === 'short' ? 3 : 20}
        onClose={() => setManualOpen(false)}
        onCreated={(jobId) => setWatchJobId(jobId)}
      />

      <Dialog open={postKitData !== null} onOpenChange={(o) => { if (!o) setPostKitData(null) }}>
        <DialogContent className="border-border bg-elevated text-ink sm:max-w-xl">
          <DialogHeader>
            <DialogTitle className="font-heading text-section text-ink">Post kit</DialogTitle>
            <DialogDescription className="text-small text-ink-muted">
              Ready-to-paste text for YouTube, Instagram, and LinkedIn.
            </DialogDescription>
          </DialogHeader>
          {postKitData ? (
            <div className="flex max-h-[65svh] flex-col gap-3 overflow-y-auto pr-1">
              {(
                [
                  ['YouTube title', postKitData.youtube_title],
                  ['YouTube description', postKitData.youtube_description],
                  ['Instagram caption', postKitData.instagram_caption],
                  ['LinkedIn post', postKitData.linkedin_post],
                ] as const
              ).map(([label, text]) => (
                <div
                  key={label}
                  className="flex flex-col gap-2 rounded-control border border-border bg-surface/60 p-3"
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-small font-medium text-ink">{label}</span>
                    <button
                      type="button"
                      onClick={() => {
                        void navigator.clipboard.writeText(text).then(() => showToast('Copied'))
                      }}
                      className="inline-flex min-h-11 items-center gap-1.5 rounded-control border border-input bg-elevated px-3 text-xs font-medium text-ink hover:bg-elevated/80"
                    >
                      <Copy className="size-3.5" aria-hidden />
                      Copy
                    </button>
                  </div>
                  <p className="whitespace-pre-wrap text-small leading-relaxed text-ink-muted">
                    {text}
                  </p>
                </div>
              ))}
            </div>
          ) : null}
        </DialogContent>
      </Dialog>

      <Dialog open={helpOpen} onOpenChange={setHelpOpen}>
        <DialogContent className="border-border bg-elevated text-ink sm:max-w-sm">
          <DialogHeader>
            <DialogTitle className="font-heading text-section text-ink">
              Keyboard shortcuts
            </DialogTitle>
            <DialogDescription className="text-small text-ink-muted">
              Review clips without touching the mouse.
            </DialogDescription>
          </DialogHeader>
          <ul className="flex flex-col gap-2 text-small text-ink">
            {[
              ['J', 'Next clip'],
              ['K', 'Previous clip'],
              ['A', 'Approve clip'],
              ['R', 'Reject clip'],
              ['E', 'Open editor'],
              ['Space', 'Play or pause video'],
              ['?', 'Show this list'],
            ].map(([key, label]) => (
              <li
                key={key}
                className="flex items-center justify-between rounded-control border border-border bg-surface/60 px-3 py-2"
              >
                <span>{label}</span>
                <kbd className="rounded border border-input px-2 py-0.5 text-xs text-ink-muted">
                  {key}
                </kbd>
              </li>
            ))}
          </ul>
        </DialogContent>
      </Dialog>
    </div>
  )
}
