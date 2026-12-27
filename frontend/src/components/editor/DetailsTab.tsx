import { useState, type FormEvent } from 'react'
import { Trash2 } from 'lucide-react'
import type { ClipInfo } from '@/api/client'
import {
  useAudioAssets,
  useCreateSavedLook,
  useDeleteSavedLook,
  usePickHighlights,
  useSaveClip,
  useSavedLooks,
  type SavedLookInfo,
} from '@/api/studio'
import { ActionButton } from '@/components/common/ActionButton'
import { ChoiceGroup } from '@/components/common/ChoiceGroup'
import { ErrorBox } from '@/components/common/ErrorBox'
import { Panel } from '@/components/common/Panel'
import { showToast } from '@/components/common/Toast'
import { ToggleRow } from '@/components/common/ToggleRow'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'

interface DetailsTabProps {
  videoId: string
  clip: ClipInfo
  section?: 'all' | 'look' | 'sound'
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

export function DetailsTab({
  videoId,
  clip,
  section = 'all',
  onDirtyChange,
}: DetailsTabProps) {
  const showLook = section === 'all' || section === 'look'
  const showSound = section === 'all' || section === 'sound'
  const save = useSaveClip(videoId)
  const audioAssets = useAudioAssets()
  const savedLooks = useSavedLooks()
  const createLook = useCreateSavedLook()
  const deleteLook = useDeleteSavedLook()
  const pickHighlights = usePickHighlights(videoId, clip.id)
  const [lookName, setLookName] = useState('')
  const [appliedLookMsg, setAppliedLookMsg] = useState<string | null>(null)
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
  const [evenLoudness, setEvenLoudness] = useState(clip.even_loudness ?? true)
  const [denoise, setDenoise] = useState(Boolean(clip.denoise))
  const [highlightImportant, setHighlightImportant] = useState(Boolean(clip.highlight_important))
  const [savedMsg, setSavedMsg] = useState(false)

  const tags = [tag1.trim(), tag2.trim(), tag3.trim()]
  const tagsValid = tags.every((t) => t.length > 0)

  function markDirty() {
    setSavedMsg(false)
    setAppliedLookMsg(null)
    onDirtyChange(true)
  }

  function applyLook(look: SavedLookInfo) {
    setStyle(look.style)
    setPosition(look.caption_position)
    setColorLook(look.color_look)
    setProgressBar(look.progress_bar)
    setPunchIn(look.punch_in)
    setTighten(look.tighten)
    setSfx(look.sfx || 'none')
    setMusic(look.music || 'none')
    setEvenLoudness(look.even_loudness ?? true)
    setDenoise(Boolean(look.denoise))
    setSavedMsg(false)
    setAppliedLookMsg(`Applied "${look.name}". Save details and apply changes to update the video.`)
    onDirtyChange(true)
  }

  function handleSaveLook() {
    const trimmed = lookName.trim()
    if (!trimmed) return
    createLook.mutate(
      {
        name: trimmed,
        style,
        caption_position: position,
        color_look: colorLook,
        progress_bar: progressBar,
        punch_in: punchIn,
        tighten,
        sfx,
        music,
        even_loudness: evenLoudness,
        denoise,
      },
      {
        onSuccess: (data) => {
          setLookName('')
          setAppliedLookMsg(`Saved look "${data.look.name}".`)
        },
      },
    )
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
          even_loudness: evenLoudness,
          denoise,
          highlight_important: highlightImportant,
        },
      },
      {
        onSuccess: () => {
          onDirtyChange(false)
          setSavedMsg(true)
          showToast('Saved')
        },
      },
    )
  }

  return (
    <Panel className="flex flex-col gap-5">
      {showLook ? (
      <div className="flex flex-col gap-3 rounded-control border border-border bg-elevated/40 p-4">
        <div className="flex flex-col gap-1">
          <h3 className="text-small font-medium text-ink">Saved looks</h3>
          <p className="text-small text-ink-muted">
            Reuse your caption style, colour, zoom, pause cut, and audio choices in one click.
          </p>
        </div>

        {(savedLooks.data?.looks.length ?? 0) > 0 ? (
          <div className="flex flex-wrap gap-2">
            {(savedLooks.data?.looks ?? []).map((look) => (
              <div
                key={look.id}
                className="flex min-h-11 items-center overflow-hidden rounded-control border border-input bg-surface"
              >
                <button
                  type="button"
                  onClick={() => applyLook(look)}
                  className="min-h-11 cursor-pointer px-3 text-small font-medium text-ink transition-colors hover:bg-elevated focus-visible:outline-none focus-visible:ring-3 focus-visible:ring-ring/50"
                >
                  {look.name}
                </button>
                <button
                  type="button"
                  aria-label={`Delete look ${look.name}`}
                  disabled={deleteLook.isPending}
                  onClick={() => deleteLook.mutate(look.id)}
                  className="flex size-11 cursor-pointer items-center justify-center border-l border-border text-ink-muted transition-colors hover:bg-coral/15 hover:text-coral focus-visible:outline-none focus-visible:ring-3 focus-visible:ring-ring/50 disabled:opacity-50"
                >
                  <Trash2 className="size-4" aria-hidden />
                </button>
              </div>
            ))}
          </div>
        ) : savedLooks.isPending ? (
          <p className="text-small text-ink-muted">Loading saved looks...</p>
        ) : (
          <p className="text-small text-ink-muted">No saved looks yet.</p>
        )}

        <div className="flex flex-col gap-3 sm:flex-row sm:items-end">
          <div className="flex min-w-0 flex-1 flex-col gap-1">
            <Label htmlFor="saved-look-name">New look name</Label>
            <Input
              id="saved-look-name"
              className="h-11"
              maxLength={60}
              placeholder="Podcast warm"
              value={lookName}
              onChange={(e) => setLookName(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === 'Enter') {
                  e.preventDefault()
                  handleSaveLook()
                }
              }}
            />
          </div>
          <ActionButton
            type="button"
            tone="secondary"
            busy={createLook.isPending}
            disabled={!lookName.trim()}
            onClick={handleSaveLook}
          >
            Save current look
          </ActionButton>
        </div>

        {savedLooks.isError ? (
          <ErrorBox
            message={savedLooks.error.message}
            onRetry={() => void savedLooks.refetch()}
          />
        ) : null}
        {createLook.isError ? <ErrorBox message={createLook.error.message} /> : null}
        {deleteLook.isError ? <ErrorBox message={deleteLook.error.message} /> : null}
        {appliedLookMsg ? <p className="text-small text-lime">{appliedLookMsg}</p> : null}
      </div>
      ) : null}

      <form onSubmit={handleSubmit} className="flex flex-col gap-5">
        {showLook ? (
          <>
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
          <ToggleRow
            label="Add progress bar at the bottom"
            checked={progressBar}
            onChange={(v) => {
              setProgressBar(v)
              markDirty()
            }}
          />
          <ToggleRow
            label="Subtle opening zoom (1 to 2.5 s)"
            checked={punchIn}
            onChange={(v) => {
              setPunchIn(v)
              markDirty()
            }}
          />
          <ToggleRow
            label="Remove long pauses and “um”"
            checked={tighten}
            onChange={(v) => {
              setTighten(v)
              markDirty()
            }}
          />
          <ToggleRow
            label="Highlight important words"
            hint="Colours key words in lime while other words stay white"
            checked={highlightImportant}
            onChange={(v) => {
              setHighlightImportant(v)
              markDirty()
            }}
          />
          <div className="flex flex-wrap items-center gap-2">
            <ActionButton
              type="button"
              tone="secondary"
              busy={pickHighlights.isPending}
              onClick={() =>
                pickHighlights.mutate(undefined, {
                  onSuccess: () => {
                    setHighlightImportant(true)
                    showToast('Important words picked')
                  },
                })
              }
            >
              Pick important words with AI
            </ActionButton>
            {(clip.highlight_words?.length ?? 0) > 0 ? (
              <span className="text-xs text-ink-muted tabular-nums">
                {clip.highlight_words?.length} words selected
              </span>
            ) : null}
          </div>
          {pickHighlights.isError ? (
            <ErrorBox message={pickHighlights.error.message} />
          ) : null}
        </div>
          </>
        ) : null}

        {showSound ? (
          <>
            <ToggleRow
              label="Even loudness (recommended)"
              hint="Balances volume so every clip plays equally loud"
              checked={evenLoudness}
              onChange={(v) => {
                setEvenLoudness(v)
                markDirty()
              }}
            />
            <ToggleRow
              label="Clean noisy sound"
              hint="Reduces hum and hiss before loudness balancing"
              checked={denoise}
              onChange={(v) => {
                setDenoise(v)
                markDirty()
              }}
            />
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
          </>
        ) : null}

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
