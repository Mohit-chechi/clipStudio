import { useState } from 'react'
import type { ClipInfo } from '@/api/client'
import { useSaveClip } from '@/api/studio'
import { ActionButton } from '@/components/common/ActionButton'
import { ChoiceGroup } from '@/components/common/ChoiceGroup'
import { ErrorBox } from '@/components/common/ErrorBox'
import { Panel } from '@/components/common/Panel'
import { Label } from '@/components/ui/label'

interface FramingTabProps {
  videoId: string
  clip: ClipInfo
  onDirtyChange: (dirty: boolean) => void
}

const MODE_OPTIONS: {
  value: 'auto' | 'manual' | 'full' | 'dual'
  label: string
  hint: string
}[] = [
  { value: 'auto', label: 'Follow the face', hint: 'Automatic' },
  { value: 'dual', label: 'Show both speakers', hint: 'Top and bottom' },
  { value: 'manual', label: 'I choose', hint: 'Left to right' },
  { value: 'full', label: 'Show whole picture', hint: 'Blurred background' },
]

export function FramingTab({ videoId, clip, onDirtyChange }: FramingTabProps) {
  const save = useSaveClip(videoId)
  const [cropMode, setCropMode] = useState<'auto' | 'manual' | 'full' | 'dual'>(
    (clip.crop_mode as 'auto' | 'manual' | 'full' | 'dual') || 'auto',
  )
  const [cropX, setCropX] = useState(clip.crop_x ?? 0.5)
  const [aspect, setAspect] = useState(16 / 9)
  const [savedMsg, setSavedMsg] = useState(false)

  const boxWidthRatio = Math.min(1, 9 / 16 / aspect)
  const leftRatio = cropX * (1 - boxWidthRatio)

  function handleSave() {
    save.mutate(
      { clipId: clip.id, changes: { crop_mode: cropMode, crop_x: cropX } },
      {
        onSuccess: () => {
          onDirtyChange(false)
          setSavedMsg(true)
        },
      },
    )
  }

  return (
    <Panel className="flex flex-col gap-5">
      <h2 className="font-heading text-section font-semibold text-ink">Framing</h2>

      <ChoiceGroup
        label="How should the vertical clip frame the video?"
        value={cropMode}
        options={MODE_OPTIONS}
        onChange={(next) => {
          setCropMode(next)
          setSavedMsg(false)
          onDirtyChange(true)
        }}
      />

      {cropMode === 'manual' ? (
        <div className="flex flex-col gap-4">
          <div className="relative overflow-hidden rounded-card bg-black">
            <video
              src={`/api/videos/${videoId}/preview`}
              playsInline
              muted
              controls
              preload="metadata"
              className="block w-full bg-black"
              onLoadedMetadata={(e) => {
                const { videoWidth, videoHeight } = e.currentTarget
                if (videoWidth > 0 && videoHeight > 0) {
                  setAspect(videoWidth / videoHeight)
                }
                e.currentTarget.currentTime = clip.start
              }}
            />
            <div
              aria-hidden
              className="pointer-events-none absolute inset-y-0 border-2 border-cyan bg-cyan/10"
              style={{
                width: `${boxWidthRatio * 100}%`,
                left: `${leftRatio * 100}%`,
              }}
            />
          </div>

          <div className="flex flex-col gap-2">
            <div className="flex items-center justify-between gap-2">
              <Label htmlFor="crop-x-slider">Horizontal position</Label>
              <span className="text-small text-ink-muted tabular-nums">
                {Math.round(cropX * 100)}%
              </span>
            </div>
            <input
              id="crop-x-slider"
              type="range"
              min={0}
              max={1}
              step={0.01}
              value={cropX}
              onChange={(e) => {
                setCropX(Number(e.target.value))
                setSavedMsg(false)
                onDirtyChange(true)
              }}
              className="h-11 w-full cursor-pointer accent-violet focus-visible:outline-none focus-visible:ring-3 focus-visible:ring-ring/50"
            />
            <div className="flex justify-between text-small text-ink-muted">
              <span>Left</span>
              <span>Right</span>
            </div>
          </div>
        </div>
      ) : null}

      {save.isError ? <ErrorBox message={save.error.message} /> : null}
      {savedMsg ? <p className="text-small text-lime">Framing saved.</p> : null}

      <div className="flex flex-col gap-2">
        <ActionButton tone="secondary" busy={save.isPending} onClick={handleSave}>
          Save framing
        </ActionButton>
        <p className="text-small text-ink-muted">
          Press “Apply changes to video” to render the new framing.
        </p>
      </div>
    </Panel>
  )
}
