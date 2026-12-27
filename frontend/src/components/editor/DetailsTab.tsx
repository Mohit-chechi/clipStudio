import { useState, type FormEvent } from 'react'
import type { ClipInfo } from '@/api/client'
import { useAudioAssets, useSaveClip } from '@/api/studio'
import { ActionButton } from '@/components/common/ActionButton'
import { ChoiceGroup } from '@/components/common/ChoiceGroup'
import { ErrorBox } from '@/components/common/ErrorBox'
import { Panel } from '@/components/common/Panel'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'

interface DetailsTabProps {
  videoId: string
  clip: ClipInfo
  onDirtyChange: (dirty: boolean) => void
}

type StyleValue = 'bold_pop' | 'boxed' | 'clean' | 'neon_lime' | 'minimal'
type ColorLookValue = 'none' | 'bright' | 'warm' | 'mono'

const STYLE_OPTIONS: { value: StyleValue; label: string }[] = [
  { value: 'bold_pop', label: 'Bold Pop' },
  { value: 'boxed', label: 'Boxed' },
  { value: 'clean', label: 'Clean' },
  { value: 'neon_lime', label: 'Neon Lime' },
  { value: 'minimal', label: 'Minimal Box' },
]

const COLOR_LOOK_OPTIONS: { value: ColorLookValue; label: string }[] = [
  { value: 'none', label: 'Original' },
  { value: 'bright', label: 'Bright' },
  { value: 'warm', label: 'Warm' },
  { value: 'mono', label: 'Black & white' },
]

const POSITION_OPTIONS: { value: 'lower' | 'middle'; label: string }[] = [
  { value: 'lower', label: 'Lower' },
  { value: 'middle', label: 'Middle' },
]

export function DetailsTab({ videoId, clip, onDirtyChange }: DetailsTabProps) {
  const save = useSaveClip(videoId)
  const audioAssets = useAudioAssets()
  const [headline, setHeadline] = useState(clip.headline)
  const [description, setDescription] = useState(clip.description)
  const [tag1, setTag1] = useState(clip.hashtags[0] ?? '')
  const [tag2, setTag2] = useState(clip.hashtags[1] ?? '')
  const [tag3, setTag3] = useState(clip.hashtags[2] ?? '')
  const [style, setStyle] = useState<StyleValue>(
    (clip.style as StyleValue) || 'bold_pop',
  )
  const [position, setPosition] = useState<'lower' | 'middle'>(
    (clip.caption_position as 'lower' | 'middle') || 'lower',
  )
  const [colorLook, setColorLook] = useState<ColorLookValue>(clip.color_look ?? 'none')
  const [progressBar, setProgressBar] = useState(Boolean(clip.progress_bar))
  const [punchIn, setPunchIn] = useState(Boolean(clip.punch_in))
  const [tighten, setTighten] = useState(Boolean(clip.tighten))
  const [sfx, setSfx] = useState(clip.sfx ?? 'none')
  const [music, setMusic] = useState(clip.music ?? 'none')
  const [savedMsg, setSavedMsg] = useState(false)

  const tags = [tag1.trim(), tag2.trim(), tag3.trim()]
  const tagsValid = tags.every((t) => t.length > 0)

  function markDirty() {
    setSavedMsg(false)
    onDirtyChange(true)
  }

  function handleSubmit(event: FormEvent) {
    event.preventDefault()
    if (!tagsValid) return
    save.mutate(
      {
        clipId: clip.id,
        changes: {
          headline: headline.trim(),
          description,
          hashtags: tags,
          style,
          caption_position: position,
          color_look: colorLook,
          progress_bar: progressBar,
          punch_in: punchIn,
          tighten,
          sfx,
          music,
        },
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
        <div className="flex flex-col gap-2">
          <div className="flex items-center justify-between gap-2">
            <Label htmlFor="clip-headline">Headline</Label>
            <span className="text-small text-ink-muted tabular-nums">{headline.length}/120</span>
          </div>
          <Input
            id="clip-headline"
            className="h-11 leading-normal"
            maxLength={120}
            required
            value={headline}
            onChange={(e) => {
              setHeadline(e.target.value)
              markDirty()
            }}
          />
        </div>

        <div className="flex flex-col gap-2">
          <div className="flex items-center justify-between gap-2">
            <Label htmlFor="clip-description">Description</Label>
            <span className="text-small text-ink-muted tabular-nums">{description.length}/5000</span>
          </div>
          <textarea
            id="clip-description"
            rows={4}
            maxLength={5000}
            value={description}
            onChange={(e) => {
              setDescription(e.target.value)
              markDirty()
            }}
            className="w-full rounded-control border border-input bg-transparent px-3 py-2.5 text-body leading-relaxed text-ink placeholder:text-ink-muted focus-visible:border-ring focus-visible:outline-none focus-visible:ring-3 focus-visible:ring-ring/50"
          />
        </div>

        <fieldset className="flex flex-col gap-2">
          <legend className="mb-1 text-small font-medium text-ink">Hashtags (3 required)</legend>
          <div className="grid gap-2 sm:grid-cols-3">
            <div className="flex flex-col gap-1">
              <Label htmlFor="clip-tag-1" className="text-ink-muted">
                First
              </Label>
              <Input
                id="clip-tag-1"
                className="h-11"
                required
                value={tag1}
                onChange={(e) => {
                  setTag1(e.target.value)
                  markDirty()
                }}
              />
            </div>
            <div className="flex flex-col gap-1">
              <Label htmlFor="clip-tag-2" className="text-ink-muted">
                Second
              </Label>
              <Input
                id="clip-tag-2"
                className="h-11"
                required
                value={tag2}
                onChange={(e) => {
                  setTag2(e.target.value)
                  markDirty()
                }}
              />
            </div>
            <div className="flex flex-col gap-1">
              <Label htmlFor="clip-tag-3" className="text-ink-muted">
                Third
              </Label>
              <Input
                id="clip-tag-3"
                className="h-11"
                required
                value={tag3}
                onChange={(e) => {
                  setTag3(e.target.value)
                  markDirty()
                }}
              />
            </div>
          </div>
        </fieldset>

        <ChoiceGroup
          label="Caption style"
          value={style}
          options={STYLE_OPTIONS}
          onChange={(v) => {
            setStyle(v)
            markDirty()
          }}
        />

        <ChoiceGroup
          label="Caption position"
          value={position}
          options={POSITION_OPTIONS}
          onChange={(v) => {
            setPosition(v)
            markDirty()
          }}
        />

        <ChoiceGroup
          label="Colour look"
          value={colorLook}
          options={COLOR_LOOK_OPTIONS}
          onChange={(v) => {
            setColorLook(v)
            markDirty()
          }}
        />

        <div className="flex flex-col gap-2">
          <label className="flex min-h-11 cursor-pointer items-center gap-3 rounded-control border border-border bg-elevated/40 px-4 py-2 text-ink">
            <input
              type="checkbox"
              checked={progressBar}
              onChange={(e) => {
                setProgressBar(e.target.checked)
                markDirty()
              }}
              className="size-5 shrink-0 accent-violet"
            />
            <span>Add progress bar at the bottom</span>
          </label>
          <label className="flex min-h-11 cursor-pointer items-center gap-3 rounded-control border border-border bg-elevated/40 px-4 py-2 text-ink">
            <input
              type="checkbox"
              checked={punchIn}
              onChange={(e) => {
                setPunchIn(e.target.checked)
                markDirty()
              }}
              className="size-5 shrink-0 accent-violet"
            />
            <span>Subtle opening zoom (1 to 2.5 s)</span>
          </label>
          <label className="flex min-h-11 cursor-pointer items-center gap-3 rounded-control border border-border bg-elevated/40 px-4 py-2 text-ink">
            <input
              type="checkbox"
              checked={tighten}
              onChange={(e) => {
                setTighten(e.target.checked)
                markDirty()
              }}
              className="size-5 shrink-0 accent-violet"
            />
            <span>Remove long pauses and “um”</span>
          </label>
        </div>

        <div className="grid gap-4 sm:grid-cols-2">
          <div className="flex flex-col gap-2">
            <Label htmlFor="clip-sfx">Sound effect</Label>
            <select
              id="clip-sfx"
              value={sfx}
              onChange={(e) => {
                setSfx(e.target.value)
                markDirty()
              }}
              className="h-11 rounded-control border border-input bg-surface px-3 text-ink focus-visible:border-ring focus-visible:outline-none focus-visible:ring-3 focus-visible:ring-ring/50"
            >
              <option value="none">None</option>
              {(audioAssets.data?.sfx ?? []).map((name) => (
                <option key={name} value={name}>
                  {name}
                </option>
              ))}
            </select>
            {(audioAssets.data?.sfx.length ?? 0) === 0 ? (
              <p className="text-small text-ink-muted">
                Add licensed .wav/.mp3 files to backend/assets/sfx to use sound effects.
              </p>
            ) : null}
          </div>

          <div className="flex flex-col gap-2">
            <Label htmlFor="clip-music">Background music</Label>
            <select
              id="clip-music"
              value={music}
              onChange={(e) => {
                setMusic(e.target.value)
                markDirty()
              }}
              className="h-11 rounded-control border border-input bg-surface px-3 text-ink focus-visible:border-ring focus-visible:outline-none focus-visible:ring-3 focus-visible:ring-ring/50"
            >
              <option value="none">None</option>
              {(audioAssets.data?.music ?? []).map((name) => (
                <option key={name} value={name}>
                  {name}
                </option>
              ))}
            </select>
            {(audioAssets.data?.music.length ?? 0) === 0 ? (
              <p className="text-small text-ink-muted">
                Add licensed .wav/.mp3 files to backend/assets/music to add music.
              </p>
            ) : null}
          </div>
        </div>

        {save.isError ? <ErrorBox message={save.error.message} /> : null}
        {savedMsg ? <p className="text-small text-lime">Details saved.</p> : null}

        <div className="flex flex-col gap-2">
          <ActionButton type="submit" tone="secondary" disabled={!tagsValid} busy={save.isPending}>
            Save details
          </ActionButton>
          <p className="text-small text-ink-muted">
            Headline and style appear in the video after you apply changes.
          </p>
        </div>
      </form>
    </Panel>
  )
}
