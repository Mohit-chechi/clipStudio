import { useState, type FormEvent } from 'react'
import type { ClipInfo } from '@/api/client'
import { useSaveClip } from '@/api/studio'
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

const STYLE_OPTIONS: { value: 'bold_pop' | 'boxed' | 'clean'; label: string }[] = [
  { value: 'bold_pop', label: 'Bold Pop' },
  { value: 'boxed', label: 'Boxed' },
  { value: 'clean', label: 'Clean' },
]

const POSITION_OPTIONS: { value: 'lower' | 'middle'; label: string }[] = [
  { value: 'lower', label: 'Lower' },
  { value: 'middle', label: 'Middle' },
]

export function DetailsTab({ videoId, clip, onDirtyChange }: DetailsTabProps) {
  const save = useSaveClip(videoId)
  const [headline, setHeadline] = useState(clip.headline)
  const [description, setDescription] = useState(clip.description)
  const [tag1, setTag1] = useState(clip.hashtags[0] ?? '')
  const [tag2, setTag2] = useState(clip.hashtags[1] ?? '')
  const [tag3, setTag3] = useState(clip.hashtags[2] ?? '')
  const [style, setStyle] = useState<'bold_pop' | 'boxed' | 'clean'>(
    (clip.style as 'bold_pop' | 'boxed' | 'clean') || 'bold_pop',
  )
  const [position, setPosition] = useState<'lower' | 'middle'>(
    (clip.caption_position as 'lower' | 'middle') || 'lower',
  )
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
