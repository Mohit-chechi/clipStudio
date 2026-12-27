import { useRef, useState, type FormEvent } from 'react'
import { Camera, Download } from 'lucide-react'
import { cn } from 'cn'
import type { ClipInfo } from '@/api/client'
import { useCaptureClipFrame, useClipFrames, useGenerateThumbnail } from '@/api/studio'
import { ActionButton } from '@/components/common/ActionButton'
import { ChoiceGroup } from '@/components/common/ChoiceGroup'
import { ErrorBox } from '@/components/common/ErrorBox'
import { Panel } from '@/components/common/Panel'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Skeleton } from '@/components/ui/skeleton'

// Colours for the generated thumbnail image (kept in one place, not UI theme colours).
const THUMB_SWATCHES = [
  { label: 'White', value: '#FFFFFF' },
  { label: 'Yellow', value: '#FFD60A' },
  { label: 'Lime', value: '#B8D96A' },
  { label: 'Cyan', value: '#32B8C8' },
] as const

const POSITION_OPTIONS: { value: 'top' | 'middle' | 'bottom'; label: string }[] = [
  { value: 'top', label: 'Top' },
  { value: 'middle', label: 'Middle' },
  { value: 'bottom', label: 'Bottom' },
]

interface ThumbnailTabProps {
  videoId: string
  clip: ClipInfo
  onDirtyChange: (dirty: boolean) => void
}

export function ThumbnailTab({ videoId, clip, onDirtyChange }: ThumbnailTabProps) {
  const frames = useClipFrames(clip.id)
  const captureFrame = useCaptureClipFrame(clip.id)
  const generate = useGenerateThumbnail(videoId, clip.id)
  const previewRef = useRef<HTMLVideoElement | null>(null)

  const initialText = clip.thumb_text ?? {}
  const [frameName, setFrameName] = useState(clip.thumb_choice || 'frame_1.jpg')
  const [line1, setLine1] = useState(initialText.line1 || clip.headline.slice(0, 60))
  const [line2, setLine2] = useState(initialText.line2 || '')
  const [line1Color, setLine1Color] = useState(initialText.line1_color || THUMB_SWATCHES[0].value)
  const [line2Color, setLine2Color] = useState(initialText.line2_color || THUMB_SWATCHES[1].value)
  const [position, setPosition] = useState<'top' | 'middle' | 'bottom'>(
    initialText.position || 'top',
  )
  const [savedMsg, setSavedMsg] = useState(false)

  const activeFrame =
    frames.data?.frames.some((f) => f.name === frameName)
      ? frameName
      : (frames.data?.frames[0]?.name ?? frameName)

  function handleSubmit(event: FormEvent) {
    event.preventDefault()
    if (!line1.trim()) return
    generate.mutate(
      {
        frame_name: activeFrame,
        line1: line1.trim(),
        line2: line2.trim(),
        line1_color: line1Color,
        line2_color: line2Color,
        position,
      },
      {
        onSuccess: () => {
          onDirtyChange(false)
          setSavedMsg(true)
        },
      },
    )
  }

  return (
    <Panel>
      <form onSubmit={handleSubmit} className="flex flex-col gap-5">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="font-heading text-section font-semibold text-ink">Thumbnail</h2>
          {clip.has_thumb ? (
            <a
              href={`/api/clips/${clip.id}/thumbnail?v=${clip.version}&download=1`}
              download
              className="inline-flex min-h-11 items-center gap-2 rounded-control border border-input bg-elevated/60 px-4 text-small font-medium text-ink transition-colors hover:bg-elevated focus-visible:outline-none focus-visible:ring-3 focus-visible:ring-ring/50"
            >
              <Download className="size-4" aria-hidden />
              Download thumbnail
            </a>
          ) : null}
        </div>

        <fieldset>
          <legend className="mb-2 text-small font-medium text-ink">Choose a frame</legend>
          <div className="mb-4 flex flex-col gap-3 rounded-control border border-border bg-elevated/40 p-3 sm:max-w-sm">
            <video
              ref={previewRef}
              src={`/api/videos/${videoId}/preview`}
              controls
              playsInline
              muted
              preload="metadata"
              className="aspect-video w-full rounded-control bg-black"
              onLoadedMetadata={(e) => {
                e.currentTarget.currentTime = clip.start
              }}
              onTimeUpdate={(e) => {
                if (e.currentTarget.currentTime > clip.end) {
                  e.currentTarget.pause()
                  e.currentTarget.currentTime = clip.end
                }
              }}
            />
            <ActionButton
              tone="secondary"
              busy={captureFrame.isPending}
              onClick={() => {
                const rawTime = (previewRef.current?.currentTime ?? clip.start) - clip.start
                const inside = Math.max(0, Math.min(clip.duration, rawTime))
                captureFrame.mutate(inside, {
                  onSuccess: (data) => {
                    setFrameName(data.frame.name)
                    setSavedMsg(false)
                    onDirtyChange(true)
                  },
                })
              }}
            >
              <Camera className="size-4" aria-hidden />
              Use this moment
            </ActionButton>
            {captureFrame.isError ? <ErrorBox message={captureFrame.error.message} /> : null}
          </div>
          {frames.isPending ? (
            <div className="grid grid-cols-3 gap-2">
              <Skeleton className="aspect-[9/16] w-full rounded-control" />
              <Skeleton className="aspect-[9/16] w-full rounded-control" />
              <Skeleton className="aspect-[9/16] w-full rounded-control" />
            </div>
          ) : frames.isError ? (
            <ErrorBox message={frames.error.message} onRetry={() => void frames.refetch()} />
          ) : frames.data.frames.length === 0 ? (
            <p className="text-ink-muted">No preview frames are available yet.</p>
          ) : (
            <div className="grid grid-cols-3 gap-3">
              {frames.data.frames.map((frame, index) => {
                const selected = activeFrame === frame.name
                return (
                  <button
                    key={frame.name}
                    type="button"
                    aria-pressed={selected}
                    aria-label={`Choose frame ${index + 1}`}
                    onClick={() => {
                      setFrameName(frame.name)
                      setSavedMsg(false)
                      onDirtyChange(true)
                    }}
                    className={cn(
                      'overflow-hidden rounded-control border-2 transition-colors focus-visible:outline-none focus-visible:ring-3 focus-visible:ring-ring/50',
                      selected ? 'border-violet' : 'border-border hover:border-input',
                    )}
                  >
                    <img
                      src={frame.url}
                      alt={`Frame option ${index + 1}`}
                      className="aspect-[9/16] w-full bg-black object-cover"
                    />
                  </button>
                )
              })}
            </div>
          )}
        </fieldset>

        <div className="grid gap-4 sm:grid-cols-2">
          <div className="flex flex-col gap-2">
            <div className="flex items-center justify-between gap-2">
              <Label htmlFor="thumb-line1">Line 1</Label>
              <span className="text-small text-ink-muted tabular-nums">{line1.length}/60</span>
            </div>
            <Input
              id="thumb-line1"
              className="h-11 leading-normal"
              maxLength={60}
              required
              value={line1}
              onChange={(e) => {
                setLine1(e.target.value)
                setSavedMsg(false)
                onDirtyChange(true)
              }}
            />
            <div className="flex flex-wrap gap-2" role="group" aria-label="Line 1 colour">
              {THUMB_SWATCHES.map((swatch) => (
                <button
                  key={swatch.value}
                  type="button"
                  onClick={() => {
                    setLine1Color(swatch.value)
                    setSavedMsg(false)
                    onDirtyChange(true)
                  }}
                  aria-pressed={line1Color === swatch.value}
                  className={cn(
                    'flex min-h-11 items-center gap-2 rounded-control border px-3 text-small transition-colors focus-visible:outline-none focus-visible:ring-3 focus-visible:ring-ring/50',
                    line1Color === swatch.value
                      ? 'border-violet bg-violet/20 text-ink'
                      : 'border-input text-ink-muted hover:text-ink',
                  )}
                >
                  <span
                    aria-hidden
                    className="size-4 rounded-full border border-border"
                    style={{ backgroundColor: swatch.value }}
                  />
                  {swatch.label}
                </button>
              ))}
            </div>
          </div>

          <div className="flex flex-col gap-2">
            <div className="flex items-center justify-between gap-2">
              <Label htmlFor="thumb-line2">Line 2 (optional)</Label>
              <span className="text-small text-ink-muted tabular-nums">{line2.length}/60</span>
            </div>
            <Input
              id="thumb-line2"
              className="h-11 leading-normal"
              maxLength={60}
              value={line2}
              onChange={(e) => {
                setLine2(e.target.value)
                setSavedMsg(false)
                onDirtyChange(true)
              }}
            />
            <div className="flex flex-wrap gap-2" role="group" aria-label="Line 2 colour">
              {THUMB_SWATCHES.map((swatch) => (
                <button
                  key={swatch.value}
                  type="button"
                  onClick={() => {
                    setLine2Color(swatch.value)
                    setSavedMsg(false)
                    onDirtyChange(true)
                  }}
                  aria-pressed={line2Color === swatch.value}
                  className={cn(
                    'flex min-h-11 items-center gap-2 rounded-control border px-3 text-small transition-colors focus-visible:outline-none focus-visible:ring-3 focus-visible:ring-ring/50',
                    line2Color === swatch.value
                      ? 'border-violet bg-violet/20 text-ink'
                      : 'border-input text-ink-muted hover:text-ink',
                  )}
                >
                  <span
                    aria-hidden
                    className="size-4 rounded-full border border-border"
                    style={{ backgroundColor: swatch.value }}
                  />
                  {swatch.label}
                </button>
              ))}
            </div>
          </div>
        </div>

        <ChoiceGroup
          label="Text position"
          value={position}
          options={POSITION_OPTIONS}
          onChange={(v) => {
            setPosition(v)
            setSavedMsg(false)
            onDirtyChange(true)
          }}
        />

        {clip.has_thumb ? (
          <div className="max-w-52">
            <p className="mb-2 text-small text-ink-muted">Current thumbnail</p>
            <img
              key={clip.version}
              src={`/api/clips/${clip.id}/thumbnail?v=${clip.version}`}
              alt={clip.headline}
              className="aspect-[9/16] w-full rounded-card border border-border bg-black object-cover"
            />
          </div>
        ) : null}

        {generate.isError ? <ErrorBox message={generate.error.message} /> : null}
        {savedMsg ? <p className="text-small text-lime">Thumbnail updated.</p> : null}

        <ActionButton
          type="submit"
          tone="secondary"
          disabled={!line1.trim() || !activeFrame}
          busy={generate.isPending}
        >
          Save thumbnail
        </ActionButton>
      </form>
    </Panel>
  )
}
