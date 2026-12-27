import { useState, type DragEvent, type FormEvent } from 'react'
import { Film, Link2, Search, Trash2, Upload } from 'lucide-react'
import { motion } from 'motion/react'
import { Link } from 'react-router'
import { cn } from 'cn'
import type { VideoInfo } from '@/api/client'
import { useDeleteVideo, useStorage, useVideos } from '@/api/studio'
import { StatusChip } from '@/components/clip/StatusChip'
import { ActionButton } from '@/components/common/ActionButton'
import { ChoiceGroup } from '@/components/common/ChoiceGroup'
import { ConfirmDialog } from '@/components/common/ConfirmDialog'
import { EmptyState } from '@/components/common/EmptyState'
import { ErrorBox } from '@/components/common/ErrorBox'
import { PageHeader } from '@/components/common/PageHeader'
import { Panel } from '@/components/common/Panel'
import { Stat } from '@/components/common/Stat'
import { showToast } from '@/components/common/Toast'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Progress } from '@/components/ui/progress'
import { Skeleton } from '@/components/ui/skeleton'
import {
  LANGUAGE_OPTIONS,
  LENGTH_OPTIONS,
  MODE_OPTIONS,
  STYLE_OPTIONS,
  VIDEO_TYPE_OPTIONS,
  formatFileSize,
  loadSavedChoices,
  persistStartChoices,
  useCreateProject,
  type SavedStartChoices,
} from '@/hooks/useCreateProject'
import { formatDate } from '@/lib/format'
import { videoStatus } from '@/lib/status'

type ChipKey = 'language' | 'video_type' | 'mode' | 'count' | 'length' | 'style' | 'focus' | null

function clipCountLabel(count: number): string {
  return count === 1 ? '1 clip' : `${count} clips`
}

export function Home() {
  const query = useVideos()
  const storage = useStorage()
  const remove = useDeleteVideo()
  const [target, setTarget] = useState<VideoInfo | null>(null)
  const [search, setSearch] = useState('')

  // Quick-start box state (remembers last choices in localStorage).
  const [choices, setChoices] = useState<SavedStartChoices>(() => loadSavedChoices())
  const [file, setFile] = useState<File | null>(null)
  const [link, setLink] = useState('')
  const [focus, setFocus] = useState('')
  const [rightsConfirmed, setRightsConfirmed] = useState(false)
  const [openChip, setOpenChip] = useState<ChipKey>(null)
  const [draggingPage, setDraggingPage] = useState(false)

  const { create, percent } = useCreateProject(file, link, {
    title: '',
    ...choices,
    focus,
    range_start: null,
    range_end: null,
    rights_confirmed: rightsConfirmed,
  })

  function updateChoices(patch: Partial<SavedStartChoices>) {
    setChoices((prev) => {
      const next = { ...prev, ...patch }
      persistStartChoices(next)
      return next
    })
  }

  function chooseFile(picked: File | null) {
    if (!picked) return
    setFile(picked)
    setLink('')
    create.reset()
  }

  function handlePageDrop(event: DragEvent<HTMLDivElement>) {
    event.preventDefault()
    setDraggingPage(false)
    const dropped = event.dataTransfer.files?.[0]
    if (dropped) chooseFile(dropped)
  }

  const canSubmit = (Boolean(file) || link.trim().length > 0) && rightsConfirmed && !create.isPending

  function handleStart(event: FormEvent) {
    event.preventDefault()
    if (!canSubmit) return
    create.mutate()
  }

  function openDelete(video: VideoInfo) {
    remove.reset()
    setTarget(video)
  }

  function confirmDelete() {
    if (!target) return
    remove.mutate(target.id, {
      onSuccess: () => {
        setTarget(null)
        showToast('Project deleted')
      },
    })
  }

  const allVideos = query.data?.videos ?? []
  const filteredVideos = search.trim()
    ? allVideos.filter((v) => v.title.toLowerCase().includes(search.trim().toLowerCase()))
    : allVideos
  const totalClips = allVideos.reduce((acc, v) => acc + v.clip_count_ready, 0)
  const readyCount = allVideos.filter((v) => v.status === 'ready').length

  const languageLabel =
    LANGUAGE_OPTIONS.find((o) => o.value === choices.language)?.label ?? 'Auto'
  const videoTypeLabel =
    VIDEO_TYPE_OPTIONS.find((o) => o.value === choices.video_type)?.label ?? 'Auto'
  const lengthLabel = LENGTH_OPTIONS.find((o) => o.value === choices.length_choice)?.hint ?? '30–60 s'
  const styleLabel = STYLE_OPTIONS.find((o) => o.value === choices.style)?.label ?? 'Bold Pop'

  return (
    <div
      className={cn(
        'flex flex-col gap-6 rounded-card transition-colors',
        draggingPage && 'ring-2 ring-violet ring-offset-4 ring-offset-canvas',
      )}
      onDragOver={(e) => {
        e.preventDefault()
        if (!draggingPage) setDraggingPage(true)
      }}
      onDragLeave={(e) => {
        if (e.currentTarget === e.target) setDraggingPage(false)
      }}
      onDrop={handlePageDrop}
    >
      <PageHeader
        title="Studio"
        subtitle="Turn one long video into short clips."
        action={
          <div className="relative w-full sm:w-72">
            <Label htmlFor="studio-search" className="sr-only">
              Search projects
            </Label>
            <Search
              className="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-ink-muted"
              aria-hidden
            />
            <Input
              id="studio-search"
              type="search"
              placeholder="Search projects"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              className="h-11 pl-9"
            />
          </div>
        }
      />

      {/* Hero start box */}
      <Panel className="flex flex-col gap-4 px-5 py-6 text-center sm:px-8">
        <h2 className="font-heading text-page font-medium text-ink">
          One long video in. <span className="ss-gradient-text">Ready shorts out.</span>
        </h2>

        <form onSubmit={handleStart} className="mx-auto flex w-full max-w-[780px] flex-col gap-3">
          <div className="flex flex-col gap-2 rounded-card border border-dashed border-input bg-stage/60 p-2 sm:flex-row sm:items-center">
            {file ? (
              <div className="flex min-h-11 flex-1 items-center gap-2.5 px-2 text-left">
                <Film className="size-5 shrink-0 text-cyan" aria-hidden />
                <div className="min-w-0 flex-1">
                  <p className="truncate text-small font-medium text-ink">{file.name}</p>
                  <p className="text-xs text-ink-muted tabular-nums">{formatFileSize(file.size)}</p>
                </div>
                <ActionButton
                  type="button"
                  tone="secondary"
                  disabled={create.isPending}
                  onClick={() => setFile(null)}
                >
                  Remove
                </ActionButton>
              </div>
            ) : (
              <div className="flex min-h-11 flex-1 items-center gap-2 px-2">
                <Link2 className="size-4 shrink-0 text-ink-muted" aria-hidden />
                <Label htmlFor="home-youtube-link" className="sr-only">
                  YouTube link
                </Label>
                <Input
                  id="home-youtube-link"
                  type="url"
                  placeholder="Paste a YouTube link, or drop a video anywhere"
                  value={link}
                  disabled={create.isPending}
                  onChange={(e) => {
                    setLink(e.target.value)
                    if (e.target.value.trim()) setFile(null)
                    create.reset()
                  }}
                  className="h-11 border-0 bg-transparent px-1 shadow-none focus-visible:ring-0"
                />
              </div>
            )}

            <div className="flex flex-wrap justify-end gap-2 sm:flex-nowrap">
              {!file ? (
                <label className="inline-flex min-h-11 cursor-pointer items-center justify-center gap-2 rounded-control border border-input bg-elevated/60 px-4 text-small font-medium whitespace-nowrap text-ink transition-colors hover:bg-elevated has-focus-visible:ring-3 has-focus-visible:ring-ring/50">
                  <input
                    type="file"
                    accept=".mp4,.mov,.mkv,.webm,.m4v,.avi"
                    className="sr-only"
                    onChange={(e) => chooseFile(e.target.files?.[0] ?? null)}
                  />
                  <Upload className="size-4" aria-hidden />
                  Choose file
                </label>
              ) : null}
              <ActionButton type="submit" disabled={!canSubmit} busy={create.isPending}>
                {create.isPending ? 'Starting' : 'Make clips'}
              </ActionButton>
            </div>
          </div>

          {/* Option chips */}
          <div className="flex flex-wrap items-center justify-center gap-2">
            {(
              [
                ['language', `${languageLabel} language`],
                ['video_type', videoTypeLabel === 'Auto' ? 'Any type' : videoTypeLabel],
                ['mode', choices.mode === 'short' ? 'Short video' : 'Long video'],
                ...(choices.mode === 'long'
                  ? ([
                      ['count', clipCountLabel(choices.clip_count)],
                      ['length', lengthLabel],
                    ] as [ChipKey, string][])
                  : []),
                ['style', `Look: ${styleLabel}`],
                ['focus', focus.trim() ? `About: ${focus.trim()}` : 'Find moments about...'],
              ] as [ChipKey, string][]
            ).map(([key, label]) => (
              <button
                key={key}
                type="button"
                aria-expanded={openChip === key}
                onClick={() => setOpenChip((prev) => (prev === key ? null : key))}
                className={cn(
                  'min-h-11 rounded-full border px-3.5 text-small font-medium transition-colors focus-visible:outline-none focus-visible:ring-3 focus-visible:ring-ring/50',
                  openChip === key
                    ? 'border-violet bg-violet/20 text-ink'
                    : 'border-border bg-elevated/40 text-ink-muted hover:text-ink',
                )}
              >
                {label}
              </button>
            ))}
          </div>

          {openChip ? (
            <div className="rounded-control border border-border bg-elevated/40 p-4 text-left">
              {openChip === 'language' ? (
                <ChoiceGroup
                  label="Video language"
                  value={choices.language}
                  options={LANGUAGE_OPTIONS}
                  onChange={(language) => updateChoices({ language })}
                />
              ) : openChip === 'video_type' ? (
                <ChoiceGroup
                  label="Video type"
                  value={choices.video_type}
                  options={VIDEO_TYPE_OPTIONS}
                  onChange={(video_type) => updateChoices({ video_type })}
                />
              ) : openChip === 'mode' ? (
                <ChoiceGroup
                  label="What are you making?"
                  value={choices.mode}
                  options={MODE_OPTIONS}
                  onChange={(mode) => updateChoices({ mode })}
                />
              ) : openChip === 'count' ? (
                <div className="flex flex-col gap-2">
                  <div className="flex items-center justify-between text-small">
                    <Label htmlFor="home-clip-count">Number of clips</Label>
                    <span className="font-heading text-section text-ink tabular-nums">
                      {choices.clip_count}
                    </span>
                  </div>
                  <input
                    id="home-clip-count"
                    type="range"
                    min={2}
                    max={10}
                    step={1}
                    value={choices.clip_count}
                    onChange={(e) => updateChoices({ clip_count: Number(e.target.value) })}
                    className="h-11 w-full cursor-pointer accent-violet"
                  />
                </div>
              ) : openChip === 'length' ? (
                <ChoiceGroup
                  label="Clip length"
                  value={choices.length_choice}
                  options={LENGTH_OPTIONS}
                  onChange={(length_choice) => updateChoices({ length_choice })}
                />
              ) : openChip === 'focus' ? (
                <div className="flex flex-col gap-2">
                  <Label htmlFor="home-focus">Find moments about (optional)</Label>
                  <Input
                    id="home-focus"
                    className="h-11"
                    maxLength={200}
                    placeholder="money habits, study tips, career advice"
                    value={focus}
                    onChange={(e) => setFocus(e.target.value)}
                  />
                </div>
              ) : (
                <ChoiceGroup
                  label="Caption style"
                  value={choices.style}
                  options={STYLE_OPTIONS}
                  onChange={(style) => updateChoices({ style })}
                />
              )}
            </div>
          ) : null}

          <label className="mx-auto flex min-h-11 cursor-pointer items-center gap-2.5 text-small text-ink-muted">
            <input
              type="checkbox"
              checked={rightsConfirmed}
              disabled={create.isPending}
              onChange={(e) => setRightsConfirmed(e.target.checked)}
              className="size-4 shrink-0 accent-violet"
            />
            <span>This is my video or I have permission to use it.</span>
          </label>

          {create.isPending && file ? (
            <div className="flex flex-col gap-1.5 text-left">
              <div className="flex justify-between text-small text-ink-muted">
                <span>Uploading video</span>
                <span className="tabular-nums">{percent}%</span>
              </div>
              <Progress value={percent} />
            </div>
          ) : null}
          {create.isError ? <ErrorBox message={create.error.message} /> : null}
        </form>
      </Panel>

      {/* Stats row */}
      {!query.isPending && !query.isError ? (
        <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
          <Stat label="Projects" value={allVideos.length} />
          <Stat label="Clips made" value={totalClips} tone="cyan" />
          <Stat label="Projects ready" value={readyCount} tone="lime" />
          <Stat
            label="Space used"
            value={storage.data ? formatFileSize(storage.data.total_bytes) : '—'}
          />
        </div>
      ) : null}

      {query.isPending ? (
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3" aria-label="Loading projects">
          <Skeleton className="h-56 w-full rounded-card lg:col-span-2" />
          <Skeleton className="h-56 w-full rounded-card" />
          <Skeleton className="h-56 w-full rounded-card" />
        </div>
      ) : query.isError ? (
        <ErrorBox message={query.error.message} onRetry={() => void query.refetch()} />
      ) : filteredVideos.length === 0 ? (
        <EmptyState
          icon={Film}
          title={allVideos.length === 0 ? 'No projects yet' : 'No matching projects'}
          text={
            allVideos.length === 0
              ? 'Paste a YouTube link or drop a video file in the box above to begin.'
              : 'Try a different search word.'
          }
        />
      ) : (
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {filteredVideos.map((video, index) => {
            const chip = videoStatus(video)
            const isNewest = index === 0 && !search.trim()
            return (
              <motion.div
                key={video.id}
                initial={{ opacity: 0, y: 8 }}
                animate={{ opacity: 1, y: 0 }}
                transition={{ duration: 0.2, delay: Math.min(index, 7) * 0.04 }}
                className={cn('relative flex flex-col', isNewest && 'lg:col-span-2')}
              >
                <Link
                  to={`/projects/${video.id}`}
                  className="block flex-1 rounded-card focus-visible:outline-none focus-visible:ring-3 focus-visible:ring-ring/50"
                >
                  <Panel interactive className="flex h-full flex-col gap-3">
                    <div className="relative h-52 w-full overflow-hidden rounded-control border border-border bg-stage">
                      {video.cover_clip_id ? (
                        <>
                          <img
                            src={`/api/clips/${video.cover_clip_id}/thumbnail`}
                            alt=""
                            aria-hidden
                            className="absolute inset-0 h-full w-full scale-110 object-cover opacity-35 blur-xl"
                          />
                          <img
                            src={`/api/clips/${video.cover_clip_id}/thumbnail`}
                            alt={video.title}
                            className="relative z-10 mx-auto h-full w-auto object-contain"
                          />
                        </>
                      ) : (
                        <div className="grid h-full w-full place-items-center text-cyan">
                          <Film className="size-8" aria-hidden />
                        </div>
                      )}
                    </div>
                    <div className="flex items-start justify-between gap-2">
                      <StatusChip status={chip.status} label={chip.label} />
                    </div>
                    <h3 className="font-heading line-clamp-2 min-w-0 text-section leading-snug font-semibold break-words text-ink">
                      {video.title}
                    </h3>
                    <div className="mt-auto flex flex-wrap items-center justify-between gap-2 pt-1 text-small text-ink-muted">
                      <span>{clipCountLabel(video.clip_count_ready)}</span>
                      <span className="tabular-nums">{formatDate(video.created_at)}</span>
                    </div>
                  </Panel>
                </Link>
                <button
                  type="button"
                  onClick={() => openDelete(video)}
                  aria-label={`Delete ${video.title}`}
                  title={`Delete ${video.title}`}
                  className="absolute top-6 right-6 z-20 inline-flex size-11 items-center justify-center rounded-control border border-border bg-surface/85 text-ink-muted backdrop-blur-sm transition-colors hover:border-coral/40 hover:bg-coral/15 hover:text-coral focus-visible:outline-none focus-visible:ring-3 focus-visible:ring-ring/50"
                >
                  <Trash2 className="size-4" aria-hidden />
                </button>
              </motion.div>
            )
          })}
        </div>
      )}

      <ConfirmDialog
        open={target !== null}
        title="Delete project?"
        description={
          target
            ? `“${target.title}” and all of its clips will be removed from this laptop.`
            : ''
        }
        confirmLabel="Delete project"
        busy={remove.isPending}
        error={remove.isError ? remove.error.message : null}
        onCancel={() => {
          remove.reset()
          setTarget(null)
        }}
        onConfirm={confirmDelete}
      />
    </div>
  )
}
