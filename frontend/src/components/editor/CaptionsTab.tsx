import { useState } from 'react'
import { cn } from 'cn'
import type { ClipInfo } from '@/api/client'
import {
  useFixSpelling,
  useReplaceWords,
  useRomanizeClip,
  useSaveClip,
  useTranscript,
  type SpellingSuggestion,
} from '@/api/studio'
import { ActionButton } from '@/components/common/ActionButton'
import { ChoiceGroup } from '@/components/common/ChoiceGroup'
import { ErrorBox } from '@/components/common/ErrorBox'
import { Panel } from '@/components/common/Panel'
import { showToast } from '@/components/common/Toast'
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
  const fixSpelling = useFixSpelling(clip.id)
  const replaceWords = useReplaceWords(videoId)
  const [edits, setEdits] = useState<Record<string, string>>(clip.caption_edits ?? {})
  const [prevBeforeRomanize, setPrevBeforeRomanize] = useState<Record<string, string> | null>(null)
  const [suggestions, setSuggestions] = useState<SpellingSuggestion[] | null>(null)
  const [ticked, setTicked] = useState<Record<number, boolean>>({})
  const [findText, setFindText] = useState('')
  const [replaceText, setReplaceText] = useState('')
  const [replaceScope, setReplaceScope] = useState<'clip' | 'project'>('clip')
  const [previewResult, setPreviewResult] = useState<{ count: number; clips_affected: number } | null>(null)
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
          showToast('Saved')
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
            busy={fixSpelling.isPending}
            onClick={() => {
              setSavedMsg(false)
              fixSpelling.mutate(undefined, {
                onSuccess: (data) => {
                  setSuggestions(data.changes)
                  const initial: Record<number, boolean> = {}
                  for (const item of data.changes) initial[item.i] = true
                  setTicked(initial)
                },
              })
            }}
          >
            Fix spellings
          </ActionButton>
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
        {fixSpelling.isError ? (
          <div className="mt-3">
            <ErrorBox message={fixSpelling.error.message} />
          </div>
        ) : null}
        {suggestions !== null ? (
          <div className="mt-4 flex flex-col gap-3 rounded-control border border-border bg-elevated/40 p-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h3 className="text-small font-medium text-ink">
                {suggestions.length === 0
                  ? 'No spelling fixes suggested.'
                  : `Suggested spelling fixes (${suggestions.filter((s) => ticked[s.i]).length} selected)`}
              </h3>
              <button
                type="button"
                onClick={() => setSuggestions(null)}
                className="min-h-11 cursor-pointer rounded-control px-3 text-small text-ink-muted hover:text-ink"
              >
                Dismiss
              </button>
            </div>
            {suggestions.length > 0 ? (
              <>
                <div className="flex flex-col gap-2">
                  {suggestions.map((s) => (
                    <label
                      key={s.i}
                      className="flex min-h-11 cursor-pointer items-center gap-3 rounded-control border border-border bg-surface/60 px-3 py-2 text-body text-ink"
                    >
                      <input
                        type="checkbox"
                        className="size-5 shrink-0 accent-violet"
                        checked={Boolean(ticked[s.i])}
                        onChange={(e) =>
                          setTicked((prev) => ({ ...prev, [s.i]: e.target.checked }))
                        }
                      />
                      <span className="text-coral line-through">{s.old}</span>
                      <span className="text-ink-muted">→</span>
                      <span className="font-medium text-lime">{s.new}</span>
                    </label>
                  ))}
                </div>
                <div>
                  <ActionButton
                    tone="secondary"
                    busy={save.isPending}
                    disabled={!suggestions.some((s) => ticked[s.i])}
                    onClick={() => {
                      const next = { ...edits }
                      for (const s of suggestions) {
                        if (ticked[s.i]) next[String(s.i)] = s.new
                      }
                      save.mutate(
                        { clipId: clip.id, changes: { caption_edits: next } },
                        {
                          onSuccess: () => {
                            setEdits(next)
                            setSuggestions(null)
                            onDirtyChange(false)
                            setSavedMsg(true)
                          },
                        },
                      )
                    }}
                  >
                    Save selected fixes
                  </ActionButton>
                </div>
              </>
            ) : null}
          </div>
        ) : null}
      </div>

      <div className="flex flex-col gap-3 rounded-control border border-border bg-elevated/40 p-4">
        <h3 className="text-small font-medium text-ink">Find and replace</h3>
        <div className="grid gap-3 sm:grid-cols-2">
          <div className="flex flex-col gap-1">
            <Label htmlFor="replace-find">Find</Label>
            <Input
              id="replace-find"
              className="h-11"
              placeholder="chitkera"
              value={findText}
              onChange={(e) => {
                setFindText(e.target.value)
                setPreviewResult(null)
              }}
            />
          </div>
          <div className="flex flex-col gap-1">
            <Label htmlFor="replace-with">Replace with</Label>
            <Input
              id="replace-with"
              className="h-11"
              placeholder="Chitkara"
              value={replaceText}
              onChange={(e) => {
                setReplaceText(e.target.value)
                setPreviewResult(null)
              }}
            />
          </div>
        </div>
        <ChoiceGroup
          label="Apply to"
          value={replaceScope}
          options={[
            { value: 'clip', label: 'This clip' },
            { value: 'project', label: 'All clips in project' },
          ]}
          onChange={(v) => {
            setReplaceScope(v)
            setPreviewResult(null)
          }}
        />
        <div className="flex flex-wrap gap-2">
          <ActionButton
            tone="secondary"
            busy={replaceWords.isPending}
            disabled={!findText.trim()}
            onClick={() => {
              setSavedMsg(false)
              replaceWords.mutate(
                {
                  find: findText.trim(),
                  replace: replaceText.trim(),
                  clip_id: replaceScope === 'clip' ? clip.id : null,
                  preview: true,
                },
                {
                  onSuccess: (res) =>
                    setPreviewResult({ count: res.count, clips_affected: res.clips_affected }),
                },
              )
            }}
          >
            Preview changes
          </ActionButton>
          {previewResult && previewResult.count > 0 ? (
            <ActionButton
              tone="secondary"
              busy={replaceWords.isPending}
              onClick={() => {
                replaceWords.mutate(
                  {
                    find: findText.trim(),
                    replace: replaceText.trim(),
                    clip_id: replaceScope === 'clip' ? clip.id : null,
                    preview: false,
                  },
                  {
                    onSuccess: () => {
                      setPreviewResult(null)
                      setFindText('')
                      setReplaceText('')
                      onDirtyChange(false)
                      setSavedMsg(true)
                    },
                  },
                )
              }}
            >
              Replace {previewResult.count} {previewResult.count === 1 ? 'word' : 'words'}
            </ActionButton>
          ) : null}
        </div>
        {previewResult ? (
          <p className="text-small text-ink-muted">
            {previewResult.count === 0
              ? 'No matching words found.'
              : `${previewResult.count} ${previewResult.count === 1 ? 'word' : 'words'} across ${previewResult.clips_affected} ${previewResult.clips_affected === 1 ? 'clip' : 'clips'} will change.`}
          </p>
        ) : null}
        {replaceWords.isError ? <ErrorBox message={replaceWords.error.message} /> : null}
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
