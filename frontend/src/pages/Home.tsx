import { useState } from 'react'
import { Film, Trash2 } from 'lucide-react'
import { Link, useNavigate } from 'react-router'
import type { VideoInfo } from '@/api/client'
import { useDeleteVideo, useVideos } from '@/api/studio'
import { StatusChip } from '@/components/clip/StatusChip'
import { ActionButton } from '@/components/common/ActionButton'
import { EmptyState } from '@/components/common/EmptyState'
import { ErrorBox } from '@/components/common/ErrorBox'
import { PageHeader } from '@/components/common/PageHeader'
import { Panel } from '@/components/common/Panel'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import { Skeleton } from '@/components/ui/skeleton'
import { formatDate } from '@/lib/format'
import { videoStatus } from '@/lib/status'

function clipCountLabel(count: number): string {
  return count === 1 ? '1 clip' : `${count} clips`
}

export function Home() {
  const navigate = useNavigate()
  const query = useVideos()
  const remove = useDeleteVideo()
  const [target, setTarget] = useState<VideoInfo | null>(null)

  function openDelete(video: VideoInfo) {
    remove.reset()
    setTarget(video)
  }

  function confirmDelete() {
    if (!target) return
    remove.mutate(target.id, {
      onSuccess: () => setTarget(null),
    })
  }

  return (
    <>
      <PageHeader
        title="Your projects"
        subtitle="Turn one long video into short clips."
        action={
          <ActionButton onClick={() => void navigate('/new')}>
            New project
          </ActionButton>
        }
      />

      {query.isPending ? (
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3" aria-label="Loading projects">
          <Skeleton className="h-44 w-full rounded-card" />
          <Skeleton className="h-44 w-full rounded-card" />
          <Skeleton className="h-44 w-full rounded-card" />
        </div>
      ) : query.isError ? (
        <ErrorBox message={query.error.message} onRetry={() => void query.refetch()} />
      ) : query.data.videos.length === 0 ? (
        <EmptyState
          icon={Film}
          title="No projects yet"
          text="Add a video file or a YouTube link to get your first clips."
          action={
            <ActionButton tone="secondary" onClick={() => void navigate('/new')}>
              New project
            </ActionButton>
          }
        />
      ) : (
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {query.data.videos.map((video) => {
            const chip = videoStatus(video)
            return (
              <div key={video.id} className="relative flex flex-col">
                <Link
                  to={`/projects/${video.id}`}
                  className="block flex-1 rounded-card focus-visible:outline-none focus-visible:ring-3 focus-visible:ring-ring/50"
                >
                  <Panel interactive className="flex h-full flex-col gap-3">
                    <div className="relative h-44 w-full overflow-hidden rounded-control border border-border bg-black">
                      {video.cover_clip_id ? (
                        <img
                          src={`/api/clips/${video.cover_clip_id}/thumbnail`}
                          alt={video.title}
                          className="h-full w-full object-cover object-top"
                        />
                      ) : (
                        <div className="grid h-full w-full place-items-center bg-elevated/40 text-cyan">
                          <Film className="size-8" aria-hidden />
                        </div>
                      )}
                    </div>
                    <div className="flex items-start justify-between gap-2">
                      <StatusChip status={chip.status} label={chip.label} />
                    </div>
                    <h2 className="font-heading line-clamp-2 min-w-0 text-section leading-snug font-semibold break-words text-ink">
                      {video.title}
                    </h2>
                    <div className="mt-auto flex flex-wrap items-center justify-between gap-2 pt-2 text-small text-ink-muted">
                      <span>{clipCountLabel(video.clip_count_ready)}</span>
                      <span className="tabular-nums">{formatDate(video.created_at)}</span>
                    </div>
                  </Panel>
                </Link>
                <button
                  type="button"
                  onClick={() => openDelete(video)}
                  aria-label={`Delete ${video.title}`}
                  className="absolute top-6 right-6 inline-flex size-11 items-center justify-center rounded-control border border-border bg-surface/85 text-ink-muted backdrop-blur-sm transition-colors hover:border-coral/40 hover:bg-coral/15 hover:text-coral focus-visible:outline-none focus-visible:ring-3 focus-visible:ring-ring/50"
                >
                  <Trash2 className="size-4" aria-hidden />
                </button>
              </div>
            )
          })}
        </div>
      )}

      <Dialog
        open={target !== null}
        onOpenChange={(open) => {
          if (!open && !remove.isPending) {
            remove.reset()
            setTarget(null)
          }
        }}
      >
        <DialogContent className="border-border bg-elevated text-ink sm:max-w-md">
          <DialogHeader>
            <DialogTitle className="font-heading text-section leading-snug text-ink">
              Delete this project?
            </DialogTitle>
            <DialogDescription className="text-body leading-relaxed text-ink-muted">
              {target
                ? `“${target.title}” and all of its clips will be removed from this laptop.`
                : ''}
            </DialogDescription>
          </DialogHeader>
          {remove.isError ? <ErrorBox message={remove.error.message} /> : null}
          <DialogFooter className="border-border bg-surface/60">
            <ActionButton
              tone="secondary"
              disabled={remove.isPending}
              onClick={() => {
                remove.reset()
                setTarget(null)
              }}
            >
              Cancel
            </ActionButton>
            <ActionButton
              tone="danger"
              busy={remove.isPending}
              onClick={confirmDelete}
            >
              Delete project
            </ActionButton>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </>
  )
}
