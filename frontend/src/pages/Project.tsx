import { useEffect, useMemo, useState } from 'react'
import { Film } from 'lucide-react'
import { useNavigate, useParams } from 'react-router'
import type { ClipInfo } from '@/api/client'
import { useCancelVideo, useClips, useRetryVideo, useSaveClip, useVideo } from '@/api/studio'
import { ClipCard } from '@/components/clip/ClipCard'
import { ExportBar } from '@/components/clip/ExportBar'
import { StatusChip } from '@/components/clip/StatusChip'
import { EmptyState } from '@/components/common/EmptyState'
import { ErrorBox } from '@/components/common/ErrorBox'
import { PageHeader } from '@/components/common/PageHeader'
import { ProgressSteps } from '@/components/project/ProgressSteps'
import { ScheduleDialog } from '@/components/schedule/ScheduleDialog'
import { Skeleton } from '@/components/ui/skeleton'
import { videoStatus } from '@/lib/status'

export function Project() {
  const { videoId = '' } = useParams()
  const navigate = useNavigate()
  const query = useVideo(videoId)
  const retry = useRetryVideo(videoId)
  const cancel = useCancelVideo(videoId)
  const isReady = query.data?.video.status === 'ready'
  const clipsQuery = useClips(videoId, isReady)
  const saveClip = useSaveClip(videoId)
  const [activeIndex, setActiveIndex] = useState(0)
  const [scheduleClip, setScheduleClip] = useState<ClipInfo | null>(null)
  const [scheduledNotice, setScheduledNotice] = useState(false)

  const clips = useMemo(() => clipsQuery.data?.clips ?? [], [clipsQuery.data])

  useEffect(() => {
    if (!isReady || clips.length === 0) return

    function handleKey(event: KeyboardEvent) {
      const target = event.target as HTMLElement | null
      const tag = target?.tagName
      if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT' || target?.isContentEditable) {
        return
      }
      const key = event.key.toLowerCase()
      const current = clips[activeIndex]
      if (key === 'j') {
        event.preventDefault()
        setActiveIndex((prev) => Math.min(clips.length - 1, prev + 1))
      } else if (key === 'k') {
        event.preventDefault()
        setActiveIndex((prev) => Math.max(0, prev - 1))
      } else if (key === 'a' && current) {
        event.preventDefault()
        const next = current.decision === 'approved' ? 'pending' : 'approved'
        saveClip.mutate({ clipId: current.id, changes: { decision: next } })
      } else if (key === 'r' && current) {
        event.preventDefault()
        const next = current.decision === 'rejected' ? 'pending' : 'rejected'
        saveClip.mutate({ clipId: current.id, changes: { decision: next } })
      } else if (key === 'e' && current) {
        event.preventDefault()
        void navigate(`/projects/${videoId}/clips/${current.id}`)
      }
    }

    window.addEventListener('keydown', handleKey)
    return () => window.removeEventListener('keydown', handleKey)
  }, [activeIndex, clips, isReady, navigate, saveClip, videoId])

  if (query.isPending) {
    return (
      <>
        <PageHeader title="Project" />
        <Skeleton className="h-64 w-full rounded-card" />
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
    <>
      <PageHeader
        title={video.title}
        subtitle={
          isReady
            ? 'Potential is an estimate, not a promise of views. Keys: J/K move, A approve, R reject, E edit.'
            : undefined
        }
        action={<StatusChip status={chip.status} label={chip.label} />}
      />

      {scheduledNotice ? (
        <p className="mb-4 text-small text-lime">Clip queued for YouTube. Check Schedule for status.</p>
      ) : null}

      {isReady ? (
        clipsQuery.isPending ? (
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4">
            <Skeleton className="h-[520px] w-full rounded-card" />
            <Skeleton className="h-[520px] w-full rounded-card" />
            <Skeleton className="h-[520px] w-full rounded-card" />
          </div>
        ) : clipsQuery.isError ? (
          <ErrorBox message={clipsQuery.error.message} onRetry={() => void clipsQuery.refetch()} />
        ) : clips.length === 0 ? (
          <EmptyState
            icon={Film}
            title="No clips yet"
            text="This video did not produce any clips. Try again with a clearer talking video."
          />
        ) : (
          <div className="pb-24">
            {saveClip.isError ? (
              <div className="mb-4">
                <ErrorBox message={saveClip.error.message} />
              </div>
            ) : null}
            <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4">
              {clips.map((clip, idx) => (
                <ClipCard
                  key={clip.id}
                  videoId={videoId}
                  clip={clip}
                  active={idx === activeIndex}
                  busy={saveClip.isPending}
                  onFocus={() => setActiveIndex(idx)}
                  onDecision={(decision) =>
                    saveClip.mutate({ clipId: clip.id, changes: { decision } })
                  }
                  onSchedule={() => {
                    setScheduledNotice(false)
                    setScheduleClip(clip)
                  }}
                />
              ))}
            </div>
            <ExportBar videoId={videoId} approvedCount={approvedCount} />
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
    </>
  )
}
