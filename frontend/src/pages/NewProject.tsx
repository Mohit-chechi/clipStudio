import { useState, type DragEvent, type FormEvent } from 'react'
import { Film, Upload } from 'lucide-react'
import { useNavigate } from 'react-router'
import { cn } from 'cn'
import { apiRequest } from '@/api/client'
import { ActionButton } from '@/components/common/ActionButton'
import { ChoiceGroup } from '@/components/common/ChoiceGroup'
import { ErrorBox } from '@/components/common/ErrorBox'
import { PageHeader } from '@/components/common/PageHeader'
import { Panel } from '@/components/common/Panel'
import { showToast } from '@/components/common/Toast'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Progress } from '@/components/ui/progress'
import {
  LANGUAGE_OPTIONS,
  LENGTH_OPTIONS,
  MODE_OPTIONS,
  STYLE_OPTIONS,
  VIDEO_TYPE_OPTIONS,
  formatFileSize,
  loadSavedChoices,
  parseTimeInput,
  persistStartChoices,
  useCreateProject,
  type SavedStartChoices,
} from '@/hooks/useCreateProject'

export function NewProject() {
  const navigate = useNavigate()
  const [file, setFile] = useState<File | null>(null)
  const [link, setLink] = useState('')
  const [batchBusy, setBatchBusy] = useState(false)
  const [batchError, setBatchError] = useState<string | null>(null)
  const [title, setTitle] = useState('')
  const [focus, setFocus] = useState('')
  const [fromTime, setFromTime] = useState('')
  const [toTime, setToTime] = useState('')
  const [choices, setChoices] = useState<SavedStartChoices>(() => loadSavedChoices())
  const [rightsConfirmed, setRightsConfirmed] = useState(false)
  const [dragging, setDragging] = useState(false)

  const { create, percent } = useCreateProject(file, link, {
    title,
    ...choices,
    focus,
    range_start: parseTimeInput(fromTime),
    range_end: parseTimeInput(toTime),
    rights_confirmed: rightsConfirmed,
  })

  function updateChoices(patch: Partial<SavedStartChoices>) {
    setChoices((prev) => {
      const next = { ...prev, ...patch }
      persistStartChoices(next)
      return next
    })
  }

  const linkLines = link
    .split('\n')
    .map((l) => l.trim())
    .filter(Boolean)
  const tooManyLinks = linkLines.length > 10
  const canSubmit =
    (Boolean(file) || (linkLines.length > 0 && !tooManyLinks)) &&
    rightsConfirmed &&
    !create.isPending &&
    !batchBusy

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

  async function handleSubmit(event: FormEvent) {
    event.preventDefault()
    if (!canSubmit) return
    setBatchError(null)
    if (!file && linkLines.length > 1) {
      setBatchBusy(true)
      try {
        for (const url of linkLines) {
          await apiRequest('/api/videos', {
            method: 'POST',
            body: JSON.stringify({
              ...choices,
              title: undefined,
              focus,
              range_start: parseTimeInput(fromTime),
              range_end: parseTimeInput(toTime),
              source_url: url,
              rights_confirmed: true,
            }),
          })
        }
        showToast(`Queued ${linkLines.length} videos`)
        void navigate('/')
      } catch (err) {
        setBatchError(err instanceof Error ? err.message : 'Could not queue all links.')
      } finally {
        setBatchBusy(false)
      }
      return
    }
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
          <h2 className="font-heading text-section font-semibold text-ink">Choose a video</h2>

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
                  : 'border-input bg-stage/60 text-ink-muted hover:border-violet/70 hover:text-ink',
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
            <Label htmlFor="youtube-link">
              YouTube link (1 to 10 links, one per line)
            </Label>
            <textarea
              id="youtube-link"
              rows={3}
              className="w-full rounded-control border border-input bg-transparent px-3 py-2.5 text-body leading-relaxed text-ink placeholder:text-ink-muted focus-visible:border-ring focus-visible:outline-none focus-visible:ring-3 focus-visible:ring-ring/50"
              placeholder="https://www.youtube.com/watch?v=..."
              value={link}
              disabled={create.isPending || batchBusy}
              onChange={(e) => {
                const value = e.target.value
                setLink(value)
                if (value.trim()) setFile(null)
                setBatchError(null)
                create.reset()
              }}
            />
            {tooManyLinks ? (
              <p className="text-small text-coral">Enter 10 links or fewer at once.</p>
            ) : linkLines.length > 1 ? (
              <p className="text-small text-ink-muted">
                {linkLines.length} links will be queued one after another.
              </p>
            ) : null}
          </div>
        </Panel>

        <Panel className="flex flex-col gap-5">
          <h2 className="font-heading text-section font-semibold text-ink">Clip settings</h2>

          <ChoiceGroup
            label="What are you making?"
            value={choices.mode}
            options={MODE_OPTIONS}
            onChange={(mode) => updateChoices({ mode })}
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

          {choices.mode === 'long' ? (
            <>
              <div className="flex flex-col gap-2">
                <div className="flex items-center justify-between gap-2">
                  <Label htmlFor="clip-count">Number of clips</Label>
                  <span className="font-heading text-section font-semibold text-ink tabular-nums">
                    {choices.clip_count}
                  </span>
                </div>
                <input
                  id="clip-count"
                  type="range"
                  min={2}
                  max={10}
                  step={1}
                  value={choices.clip_count}
                  disabled={create.isPending}
                  onChange={(e) => updateChoices({ clip_count: Number(e.target.value) })}
                  className="h-11 w-full cursor-pointer accent-violet focus-visible:outline-none focus-visible:ring-3 focus-visible:ring-ring/50"
                />
                <div className="flex justify-between text-small text-ink-muted tabular-nums">
                  <span>2</span>
                  <span>10</span>
                </div>
              </div>

              <ChoiceGroup
                label="Clip length"
                value={choices.length_choice}
                options={LENGTH_OPTIONS}
                onChange={(length_choice) => updateChoices({ length_choice })}
              />
            </>
          ) : null}

          <ChoiceGroup
            label="Caption style"
            value={choices.style}
            options={STYLE_OPTIONS}
            onChange={(style) => updateChoices({ style })}
          />

          <ChoiceGroup
            label="Video language"
            value={choices.language}
            options={LANGUAGE_OPTIONS}
            onChange={(language) => updateChoices({ language })}
          />

          <ChoiceGroup
            label="Video type"
            value={choices.video_type}
            options={VIDEO_TYPE_OPTIONS}
            onChange={(video_type) => updateChoices({ video_type })}
          />

          <div className="flex flex-col gap-2">
            <Label htmlFor="project-focus">Find moments about (optional)</Label>
            <Input
              id="project-focus"
              className="h-11"
              maxLength={200}
              placeholder="money habits, study tips, career advice"
              value={focus}
              disabled={create.isPending}
              onChange={(e) => setFocus(e.target.value)}
            />
          </div>

          {choices.mode === 'long' ? (
            <div className="grid gap-3 sm:grid-cols-2">
              <div className="flex flex-col gap-2">
                <Label htmlFor="range-start">Only from (optional, e.g. 10:00)</Label>
                <Input
                  id="range-start"
                  className="h-11"
                  placeholder="0:00"
                  value={fromTime}
                  disabled={create.isPending}
                  onChange={(e) => setFromTime(e.target.value)}
                />
              </div>
              <div className="flex flex-col gap-2">
                <Label htmlFor="range-end">To (optional, e.g. 40:00)</Label>
                <Input
                  id="range-end"
                  className="h-11"
                  placeholder="40:00"
                  value={toTime}
                  disabled={create.isPending}
                  onChange={(e) => setToTime(e.target.value)}
                />
              </div>
            </div>
          ) : null}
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

          {batchError ? <ErrorBox message={batchError} /> : null}
          {create.isError ? <ErrorBox message={create.error.message} /> : null}

          <div className="flex flex-col gap-2">
            <ActionButton
              type="submit"
              disabled={!canSubmit}
              busy={create.isPending || batchBusy}
            >
              {create.isPending || batchBusy ? 'Starting project' : 'Make clips'}
            </ActionButton>
            <p className="text-small text-ink-muted">Videos up to 2 hours and 4 GB.</p>
          </div>
        </div>
      </form>
    </div>
  )
}
