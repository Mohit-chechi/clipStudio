import { useState } from 'react'
import { cn } from 'cn'
import type { ClipInfo } from '@/api/client'
import { useRomanizeClip, useSaveClip, useTranscript } from '@/api/studio'
import { ActionButton } from '@/components/common/ActionButton'
import { ErrorBox } from '@/components/common/ErrorBox'
import { Panel } from '@/components/common/Panel'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Skeleton } from '@/components/ui/skeleton'

function captionEdits(
  old: Record<string, string>,
  wordIndex: number,
  original: string,
  typed: string,
): Record<string, string> {
  const next = { ...old }
  const value = typed.trim()
  if (value === '' || value === original) delete next[String(wordIndex)]
  else next[String(wordIndex)] = value
  return next
}

interface CaptionsTabProps {
  videoId: string
  clip: ClipInfo
  onDirtyChange: (dirty: boolean) => void
}

export function CaptionsTab({ videoId, clip, onDirtyChange }: CaptionsTabProps) {
  const transcript = useTranscript(videoId)
  const save = useSaveClip(videoId)
  const romanize = useRomanizeClip(videoId, clip.id)
  const [edits, setEdits] = useState<Record<string, string>>(clip.caption_edits ?? {})
  const [prevBeforeRomanize, setPrevBeforeRomanize] = useState<Record<string, string> | null>(null)
  const [activeWordIndex, setActiveWordIndex] = useState<number | null>(null)
  const [draftWord, setDraftWord] = useState('')
  const [savedMsg, setSavedMsg] = useState(false)

  const words = (transcript.data?.words ?? []).filter(
    (w) => w.start >= clip.start && w.end <= clip.end,
  )

  function openWord(wordIndex: number, original: string) {
    setActiveWordIndex(wordIndex)
    setDraftWord(edits[String(wordIndex)] ?? original)
  }

  function applyWord(wordIndex: number, original: string) {
    const next = captionEdits(edits, wordIndex, original, draftWord)
    setEdits(next)
    setActiveWordIndex(null)
    setSavedMsg(false)
    onDirtyChange(true)
  }

  function handleSave() {
    save.mutate(
      { clipId: clip.id, changes: { caption_edits: edits } },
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
      <div>
        <h2 className="font-heading text-section font-semibold text-ink">Fix caption words</h2>
        <p className="mt-1 text-small text-ink-muted">
          Click any word to fix spelling. Original transcript timing stays unchanged.
        </p>
        <div className="mt-3 flex flex-wrap gap-2">
          <ActionButton
            tone="secondary"
            busy={romanize.isPending}
            onClick={() => {
              const snapshot = { ...edits }
              romanize.mutate(undefined, {
                onSuccess: (data) => {
                  setPrevBeforeRomanize(snapshot)
                  setEdits(data.clip.caption_edits ?? {})
                  onDirtyChange(false)
                  setSavedMsg(true)
                },
              })
            }}
          >
            Write Hindi in English letters
          </ActionButton>
          {prevBeforeRomanize !== null ? (
            <ActionButton
              tone="secondary"
              busy={save.isPending}
              onClick={() => {
                save.mutate(
                  { clipId: clip.id, changes: { caption_edits: prevBeforeRomanize } },
                  {
                    onSuccess: () => {
                      setEdits(prevBeforeRomanize)
                      setPrevBeforeRomanize(null)
                      onDirtyChange(false)
                      setSavedMsg(true)
                    },
                  },
                )
              }}
            >
              Undo Hinglish
            </ActionButton>
          ) : null}
        </div>
        {romanize.isError ? (
          <div className="mt-3">
            <ErrorBox message={romanize.error.message} />
          </div>
        ) : null}
      </div>

      {transcript.isPending ? (
        <Skeleton className="h-32 w-full rounded-control" />
      ) : transcript.isError ? (
        <ErrorBox message={transcript.error.message} onRetry={() => void transcript.refetch()} />
      ) : words.length === 0 ? (
        <p className="text-ink-muted">No words found in this time range.</p>
      ) : (
        <div className="flex flex-wrap gap-2">
          {words.map((word) => {
            const key = String(word.i)
            const edited = Object.prototype.hasOwnProperty.call(edits, key)
            const display = edited ? edits[key] : word.text
            if (activeWordIndex === word.i) {
              return (
                <div key={word.i} className="flex items-center gap-2">
                  <Label htmlFor={`word-edit-${word.i}`} className="sr-only">
                    Edit word {word.text}
                  </Label>
                  <Input
                    id={`word-edit-${word.i}`}
                    autoFocus
                    value={draftWord}
                    onChange={(e) => setDraftWord(e.target.value)}
                    onKeyDown={(e) => {
                      if (e.key === 'Enter') {
                        e.preventDefault()
                        applyWord(word.i, word.text)
                      } else if (e.key === 'Escape') {
                        setActiveWordIndex(null)
                      }
                    }}
                    className="h-11 w-36 leading-normal"
                  />
                  <ActionButton tone="secondary" onClick={() => applyWord(word.i, word.text)}>
                    Done
                  </ActionButton>
                </div>
              )
            }
            return (
              <button
                key={word.i}
                type="button"
                onClick={() => openWord(word.i, word.text)}
                className={cn(
                  'min-h-11 rounded-control border px-3 py-1.5 text-body leading-normal transition-colors focus-visible:outline-none focus-visible:ring-3 focus-visible:ring-ring/50',
                  edited
                    ? 'border-lime/60 bg-lime/15 text-ink'
                    : 'border-border bg-elevated/50 text-ink hover:border-violet',
                )}
              >
                {display}
              </button>
            )
          })}
        </div>
      )}

      {save.isError ? <ErrorBox message={save.error.message} /> : null}
      {savedMsg ? <p className="text-small text-lime">Caption edits saved.</p> : null}

      <div className="flex flex-col gap-2">
        <ActionButton tone="secondary" busy={save.isPending} onClick={handleSave}>
          Save captions
        </ActionButton>
        <p className="text-small text-ink-muted">
          Press “Apply changes to video” to burn updated words into the clip.
        </p>
      </div>
    </Panel>
  )
}
