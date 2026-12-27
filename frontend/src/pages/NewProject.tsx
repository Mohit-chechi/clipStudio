import { useState, type DragEvent, type FormEvent } from 'react'
import { useMutation } from '@tanstack/react-query'
import { Film, Upload } from 'lucide-react'
import { useNavigate } from 'react-router'
import { cn } from 'cn'
import { apiRequest, uploadFileInChunks } from '@/api/client'
import { ActionButton } from '@/components/common/ActionButton'
import { ChoiceGroup } from '@/components/common/ChoiceGroup'
import { ErrorBox } from '@/components/common/ErrorBox'
import { PageHeader } from '@/components/common/PageHeader'
import { Panel } from '@/components/common/Panel'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Progress } from '@/components/ui/progress'

interface ProjectOptions {
  title: string
  clip_count: number
  length_choice: 'short' | 'medium' | 'long'
  style: 'bold_pop' | 'boxed' | 'clean' | 'neon_lime' | 'minimal'
  language: 'auto' | 'en' | 'hi'
  mode: 'long' | 'short'
  rights_confirmed: boolean
}

function formatFileSize(bytes: number): string {
  if (bytes >= 1024 * 1024 * 1024) {
    return `${(bytes / (1024 * 1024 * 1024)).toFixed(2)} GB`
  }
  if (bytes >= 1024 * 1024) {
    return `${(bytes / (1024 * 1024)).toFixed(1)} MB`
  }
  return `${Math.max(1, Math.round(bytes / 1024))} KB`
}

function useCreateProject(file: File | null, link: string, options: ProjectOptions) {
  const navigate = useNavigate()
  const [percent, setPercent] = useState(0)
  const create = useMutation({
    mutationFn: async () => {
      if (file) {
        setPercent(0)
        const done = await uploadFileInChunks(file, { ...options, onProgress: setPercent })
        return done.video_id
      }
      const made = await apiRequest<{ video: { id: string } }>('/api/videos', {
        method: 'POST',
        body: JSON.stringify({
          ...options,
          title: options.title.trim() || undefined,
          source_url: link.trim(),
        }),
      })
      return made.video.id
    },
    onSuccess: (videoId) => void navigate(`/projects/${videoId}`),
  })
  return { create, percent }
}

const LENGTH_OPTIONS: { value: ProjectOptions['length_choice']; label: string; hint: string }[] = [
  { value: 'short', label: 'Short', hint: '20–40 s' },
  { value: 'medium', label: 'Medium', hint: '30–60 s' },
  { value: 'long', label: 'Long', hint: '60–90 s' },
]

const STYLE_OPTIONS: { value: ProjectOptions['style']; label: string }[] = [
  { value: 'bold_pop', label: 'Bold Pop' },
  { value: 'boxed', label: 'Boxed' },
  { value: 'clean', label: 'Clean' },
  { value: 'neon_lime', label: 'Neon Lime' },
  { value: 'minimal', label: 'Minimal Box' },
]

const MODE_OPTIONS: { value: ProjectOptions['mode']; label: string; hint: string }[] = [
  { value: 'long', label: 'Cut clips from a long video', hint: '2 to 10 clips' },
  { value: 'short', label: 'Polish one short video', hint: '90 seconds or less' },
]

const LANGUAGE_OPTIONS: { value: ProjectOptions['language']; label: string }[] = [
  { value: 'auto', label: 'Auto' },
  { value: 'en', label: 'English' },
  { value: 'hi', label: 'हिन्दी' },
]

export function NewProject() {
  const [file, setFile] = useState<File | null>(null)
  const [link, setLink] = useState('')
  const [title, setTitle] = useState('')
  const [clipCount, setClipCount] = useState(5)
  const [lengthChoice, setLengthChoice] = useState<ProjectOptions['length_choice']>('medium')
  const [style, setStyle] = useState<ProjectOptions['style']>('bold_pop')
  const [language, setLanguage] = useState<ProjectOptions['language']>('auto')
  const [mode, setMode] = useState<ProjectOptions['mode']>('long')
  const [rightsConfirmed, setRightsConfirmed] = useState(false)
  const [dragging, setDragging] = useState(false)

  const { create, percent } = useCreateProject(file, link, {
    title,
    clip_count: clipCount,
    length_choice: lengthChoice,
    style,
    language,
    mode,
    rights_confirmed: rightsConfirmed,
  })

  const canSubmit = (Boolean(file) || link.trim().length > 0) && rightsConfirmed && !create.isPending

  function chooseFile(picked: File | null) {
    if (!picked) return
    setFile(picked)
    setLink('')
    create.reset()
  }

  function handleDrop(event: DragEvent<HTMLLabelElement>) {
    event.preventDefault()
    setDragging(false)
    chooseFile(event.dataTransfer.files?.[0] ?? null)
  }

  function handleSubmit(event: FormEvent) {
    event.preventDefault()
    if (!canSubmit) return
    create.mutate()
  }

  return (
    <div className="max-w-[720px]">
      <PageHeader
        title="New project"
        subtitle="Upload a video file or paste a YouTube link."
      />

      <form onSubmit={handleSubmit} className="flex flex-col gap-6">
        <Panel className="flex flex-col gap-4">
          <h2 className="font-heading text-section font-semibold text-ink">
            Choose a video
          </h2>

          {file ? (
            <div className="flex flex-wrap items-center justify-between gap-3 rounded-control border border-violet/50 bg-elevated p-4">
              <div className="flex min-w-0 items-center gap-3">
                <Film className="size-6 shrink-0 text-cyan" aria-hidden />
                <div className="min-w-0">
                  <p className="truncate font-medium text-ink">{file.name}</p>
                  <p className="text-small text-ink-muted tabular-nums">
                    {formatFileSize(file.size)}
                  </p>
                </div>
              </div>
              <ActionButton
                tone="secondary"
                disabled={create.isPending}
                onClick={() => setFile(null)}
              >
                Remove
              </ActionButton>
            </div>
          ) : (
            <label
              onDragOver={(e) => {
                e.preventDefault()
                setDragging(true)
              }}
              onDragLeave={() => setDragging(false)}
              onDrop={handleDrop}
              className={cn(
                'flex min-h-36 cursor-pointer flex-col items-center justify-center gap-2 rounded-card border border-dashed p-6 text-center transition-colors',
                'has-focus-visible:ring-3 has-focus-visible:ring-ring/50',
                dragging
                  ? 'border-violet bg-violet/15 text-ink'
                  : 'border-input bg-elevated/40 text-ink-muted hover:border-violet/70 hover:text-ink',
              )}
            >
              <input
                type="file"
                accept=".mp4,.mov,.mkv,.webm,.m4v,.avi"
                className="sr-only"
                onChange={(e) => chooseFile(e.target.files?.[0] ?? null)}
              />
              <Upload className="size-8 text-cyan" aria-hidden />
              <span className="font-medium text-ink">Drop a video file here, or click to choose</span>
              <span className="text-small text-ink-muted">MP4, MOV, MKV, WEBM, M4V, or AVI</span>
            </label>
          )}

          <div className="flex items-center gap-3 text-small text-ink-muted" aria-hidden>
            <span className="h-px flex-1 bg-border" />
            <span>or paste a YouTube link</span>
            <span className="h-px flex-1 bg-border" />
          </div>

          <div className="flex flex-col gap-2">
            <Label htmlFor="youtube-link">YouTube link</Label>
            <Input
              id="youtube-link"
              type="url"
              className="h-11"
              placeholder="https://www.youtube.com/watch?v=..."
              value={link}
              disabled={create.isPending}
              onChange={(e) => {
                const value = e.target.value
                setLink(value)
                if (value.trim()) setFile(null)
                create.reset()
              }}
            />
          </div>
        </Panel>

        <Panel className="flex flex-col gap-5">
          <h2 className="font-heading text-section font-semibold text-ink">
            Clip settings
          </h2>

          <ChoiceGroup
            label="What are you making?"
            value={mode}
            options={MODE_OPTIONS}
            onChange={setMode}
          />

          <div className="flex flex-col gap-2">
            <Label htmlFor="project-title">Title (optional)</Label>
            <Input
              id="project-title"
              className="h-11"
              maxLength={300}
              value={title}
              disabled={create.isPending}
              onChange={(e) => setTitle(e.target.value)}
            />
          </div>

          {mode === 'long' ? (
            <>
              <div className="flex flex-col gap-2">
                <div className="flex items-center justify-between gap-2">
                  <Label htmlFor="clip-count">Number of clips</Label>
                  <span className="font-heading text-section font-semibold text-ink tabular-nums">
                    {clipCount}
                  </span>
                </div>
                <input
                  id="clip-count"
                  type="range"
                  min={2}
                  max={10}
                  step={1}
                  value={clipCount}
                  disabled={create.isPending}
                  onChange={(e) => setClipCount(Number(e.target.value))}
                  className="h-11 w-full cursor-pointer accent-violet focus-visible:outline-none focus-visible:ring-3 focus-visible:ring-ring/50"
                />
                <div className="flex justify-between text-small text-ink-muted tabular-nums">
                  <span>2</span>
                  <span>10</span>
                </div>
              </div>

              <ChoiceGroup
                label="Clip length"
                value={lengthChoice}
                options={LENGTH_OPTIONS}
                onChange={setLengthChoice}
              />
            </>
          ) : null}

          <ChoiceGroup
            label="Caption style"
            value={style}
            options={STYLE_OPTIONS}
            onChange={setStyle}
          />

          <ChoiceGroup
            label="Video language"
            value={language}
            options={LANGUAGE_OPTIONS}
            onChange={setLanguage}
          />
        </Panel>

        <div className="flex flex-col gap-4">
          <label className="flex min-h-11 cursor-pointer items-center gap-3 rounded-control border border-border bg-surface/60 px-4 py-2 text-ink has-focus-visible:ring-3 has-focus-visible:ring-ring/50">
            <input
              type="checkbox"
              checked={rightsConfirmed}
              disabled={create.isPending}
              onChange={(e) => setRightsConfirmed(e.target.checked)}
              className="size-5 shrink-0 accent-violet"
            />
            <span>This is my video or I have permission to use it.</span>
          </label>

          {create.isPending && file ? (
            <div className="flex flex-col gap-2">
              <div className="flex justify-between text-small text-ink-muted">
                <span>Uploading video</span>
                <span className="tabular-nums">{percent}%</span>
              </div>
              <Progress value={percent} />
            </div>
          ) : null}

          {create.isError ? <ErrorBox message={create.error.message} /> : null}

          <div className="flex flex-col gap-2">
            <ActionButton type="submit" disabled={!canSubmit} busy={create.isPending}>
              {create.isPending ? 'Starting project' : 'Make clips'}
            </ActionButton>
            <p className="text-small text-ink-muted">Videos up to 2 hours and 4 GB.</p>
          </div>
        </div>
      </form>
    </div>
  )
}
