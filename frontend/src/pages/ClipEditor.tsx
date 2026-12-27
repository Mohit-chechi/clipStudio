import { useEffect, useState } from 'react'
import { ArrowLeft, Film } from 'lucide-react'
import { Link, useParams } from 'react-router'
import { useClips, useVideo } from '@/api/studio'
import { ActionButton } from '@/components/common/ActionButton'
import { ChoiceGroup } from '@/components/common/ChoiceGroup'
import { EmptyState } from '@/components/common/EmptyState'
import { ErrorBox } from '@/components/common/ErrorBox'
import { PageHeader } from '@/components/common/PageHeader'
import { CaptionsTab } from '@/components/editor/CaptionsTab'
import { CutTab } from '@/components/editor/CutTab'
import { DetailsTab } from '@/components/editor/DetailsTab'
import { FramingTab } from '@/components/editor/FramingTab'
import { RemakeButton } from '@/components/editor/RemakeButton'
import { ThumbnailTab } from '@/components/editor/ThumbnailTab'
import { Skeleton } from '@/components/ui/skeleton'

type EditorTab = 'cut' | 'captions' | 'framing' | 'thumbnail' | 'details'

const TAB_OPTIONS: { value: EditorTab; label: string }[] = [
  { value: 'cut', label: 'Cut' },
  { value: 'captions', label: 'Captions' },
  { value: 'framing', label: 'Framing' },
  { value: 'thumbnail', label: 'Thumbnail' },
  { value: 'details', label: 'Details' },
]

export function ClipEditor() {
  const { videoId = '', clipId = '' } = useParams()
  const videoQuery = useVideo(videoId)
  const clips = useClips(videoId)
  const [tab, setTab] = useState<EditorTab>('details')
  const [dirty, setDirty] = useState(false)
  const [showOriginal, setShowOriginal] = useState(false)

  const clip = clips.data?.clips.find((item) => item.id === clipId)
  const isShortMode = videoQuery.data?.video.mode === 'short'

  useEffect(() => {
    if (!dirty) return
    function warn(event: BeforeUnloadEvent) {
      event.preventDefault()
    }
    window.addEventListener('beforeunload', warn)
    return () => window.removeEventListener('beforeunload', warn)
  }, [dirty])

  if (clips.isPending) {
    return (
      <>
        <PageHeader title="Edit clip" />
        <div className="grid gap-6 lg:grid-cols-[320px_1fr]">
          <Skeleton className="aspect-[9/16] w-full rounded-card" />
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

  return (
    <>
      <PageHeader
        title={clip.headline}
        subtitle={dirty ? 'You have unsaved changes.' : 'Edit this clip, then apply changes to video.'}
        action={
          <Link
            to={`/projects/${videoId}`}
            className="inline-flex min-h-11 items-center gap-2 rounded-control border border-input bg-elevated/60 px-4 font-medium text-ink transition-colors hover:bg-elevated focus-visible:outline-none focus-visible:ring-3 focus-visible:ring-ring/50"
          >
            <ArrowLeft className="size-4" aria-hidden />
            Back
          </Link>
        }
      />

      <div className="grid gap-6 lg:grid-cols-[320px_1fr]">
        <div className="flex flex-col gap-4">
          <video
            key={clip.version}
            src={`/api/clips/${clip.id}/file?v=${clip.version}`}
            poster={clip.has_thumb ? `/api/clips/${clip.id}/thumbnail?v=${clip.version}` : undefined}
            controls
            playsInline
            preload="metadata"
            className="aspect-[9/16] w-full rounded-card bg-black"
          />
          <ActionButton
            tone="secondary"
            aria-pressed={showOriginal}
            onClick={() => setShowOriginal((prev) => !prev)}
          >
            {showOriginal ? 'Hide original' : 'Show original'}
          </ActionButton>
          {showOriginal ? (
            <div className="flex flex-col gap-2">
              <p className="text-small text-ink-muted">Original video</p>
              <video
                src={`/api/videos/${videoId}/preview`}
                controls
                playsInline
                muted
                preload="metadata"
                className="aspect-video w-full rounded-card bg-black"
                onLoadedMetadata={(e) => {
                  e.currentTarget.currentTime = clip.start
                }}
                onTimeUpdate={(e) => {
                  if (e.currentTarget.currentTime >= clip.end) e.currentTarget.pause()
                }}
              />
            </div>
          ) : null}
          <RemakeButton videoId={videoId} clip={clip} />
        </div>

        <div className="flex min-w-0 flex-col gap-5">
          <ChoiceGroup
            label="Tools"
            value={tab}
            options={TAB_OPTIONS}
            onChange={(next) => setTab(next)}
          />

          {tab === 'cut' ? (
            <CutTab
              key={clip.version}
              videoId={videoId}
              clip={clip}
              minSeconds={isShortMode ? 3 : 20}
              onDirtyChange={setDirty}
            />
          ) : tab === 'captions' ? (
            <CaptionsTab key={clip.version} videoId={videoId} clip={clip} onDirtyChange={setDirty} />
          ) : tab === 'framing' ? (
            <FramingTab key={clip.version} videoId={videoId} clip={clip} onDirtyChange={setDirty} />
          ) : tab === 'thumbnail' ? (
            <ThumbnailTab key={clip.version} videoId={videoId} clip={clip} onDirtyChange={setDirty} />
          ) : (
            <DetailsTab key={clip.version} videoId={videoId} clip={clip} onDirtyChange={setDirty} />
          )}
        </div>
      </div>
    </>
  )
}
