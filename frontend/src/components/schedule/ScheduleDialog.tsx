import { useState, type FormEvent } from 'react'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import type { ClipInfo } from '@/api/client'
import { schedulePost, useYouTubeAccount } from '@/api/studio'
import { ActionButton } from '@/components/common/ActionButton'
import { ChoiceGroup } from '@/components/common/ChoiceGroup'
import { ErrorBox } from '@/components/common/ErrorBox'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'

interface ScheduleDialogProps {
  clip: ClipInfo | null
  onClose: () => void
  onScheduled?: () => void
}

const KIDS_OPTIONS: { value: 'yes' | 'no'; label: string }[] = [
  { value: 'no', label: 'No, it is not made for kids' },
  { value: 'yes', label: 'Yes, it is made for kids' },
]

export function ScheduleDialog({ clip, onClose, onScheduled }: ScheduleDialogProps) {
  const queryClient = useQueryClient()
  const account = useYouTubeAccount()
  const [title, setTitle] = useState('')
  const [description, setDescription] = useState('')
  const [kidsChoice, setKidsChoice] = useState<'yes' | 'no' | ''>('')
  const [localTime, setLocalTime] = useState('')

  const [prevClipId, setPrevClipId] = useState<string | null>(null)
  if (clip && clip.id !== prevClipId) {
    setPrevClipId(clip.id)
    setTitle(clip.headline.slice(0, 100))
    const tags = clip.hashtags.join(' ')
    setDescription(tags ? `${clip.description}\n\n${tags}` : clip.description)
    setKidsChoice('')
    setLocalTime('')
  } else if (!clip && prevClipId !== null) {
    setPrevClipId(null)
  }

  const send = useMutation({
    mutationFn: () => {
      if (!clip || kidsChoice === '') {
        throw new Error('Please choose whether this video is made for kids.')
      }
      return schedulePost(
        clip.id,
        title.trim(),
        description,
        kidsChoice === 'yes',
        localTime,
      )
    },
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ['posts'] })
      onScheduled?.()
      onClose()
    },
  })

  const connected = Boolean(account.data?.connected)
  const canSend =
    connected &&
    Boolean(title.trim()) &&
    kidsChoice !== '' &&
    Boolean(localTime) &&
    !send.isPending

  function handleSubmit(event: FormEvent) {
    event.preventDefault()
    if (!canSend) return
    send.mutate()
  }

  return (
    <Dialog
      open={clip !== null}
      onOpenChange={(open) => {
        if (!open && !send.isPending) {
          send.reset()
          onClose()
        }
      }}
    >
      <DialogContent className="border-border bg-elevated text-ink sm:max-w-lg">
        <DialogHeader>
          <DialogTitle className="font-heading text-section text-ink">
            Schedule to YouTube
          </DialogTitle>
          <DialogDescription className="text-body text-ink-muted">
            {connected && account.data?.channel_name
              ? `Publishing to ${account.data.channel_name}.`
              : 'Connect YouTube in Settings first.'}
          </DialogDescription>
        </DialogHeader>

        <form onSubmit={handleSubmit} className="flex flex-col gap-4">
          {!connected ? (
            <ErrorBox message="Connect YouTube in Settings first." />
          ) : null}

          <div className="flex flex-col gap-2">
            <div className="flex items-center justify-between gap-2">
              <Label htmlFor="post-title">Title</Label>
              <span className="text-small text-ink-muted tabular-nums">{title.length}/100</span>
            </div>
            <Input
              id="post-title"
              className="h-11 leading-normal"
              maxLength={100}
              required
              value={title}
              onChange={(e) => setTitle(e.target.value)}
            />
          </div>

          <div className="flex flex-col gap-2">
            <Label htmlFor="post-description">Description</Label>
            <textarea
              id="post-description"
              rows={3}
              maxLength={5000}
              value={description}
              onChange={(e) => setDescription(e.target.value)}
              className="w-full rounded-control border border-input bg-transparent px-3 py-2.5 text-body leading-relaxed text-ink focus-visible:border-ring focus-visible:outline-none focus-visible:ring-3 focus-visible:ring-ring/50"
            />
          </div>

          <ChoiceGroup
            label="Made for kids?"
            value={kidsChoice}
            options={KIDS_OPTIONS}
            onChange={(value) => setKidsChoice(value)}
          />

          <div className="flex flex-col gap-2">
            <Label htmlFor="post-time">Publish date and time</Label>
            <Input
              id="post-time"
              type="datetime-local"
              className="h-11"
              required
              value={localTime}
              onChange={(e) => setLocalTime(e.target.value)}
            />
            <p className="text-small text-ink-muted">
              Choose a time at least 15 minutes from now.
            </p>
          </div>

          {send.isError ? <ErrorBox message={send.error.message} /> : null}

          <DialogFooter className="border-border bg-surface/60">
            <ActionButton
              tone="secondary"
              disabled={send.isPending}
              onClick={() => {
                send.reset()
                onClose()
              }}
            >
              Cancel
            </ActionButton>
            <ActionButton type="submit" disabled={!canSend} busy={send.isPending}>
              Schedule clip
            </ActionButton>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  )
}
