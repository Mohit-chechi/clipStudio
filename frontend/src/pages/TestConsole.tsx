import { useEffect, useState, type FormEvent } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import {
  ApiError,
  CSRF_HEADER,
  apiRequest,
  uploadFileInChunks,
  type ClipInfo,
  type PostInfo,
  type UserInfo,
  type VideoInfo,
  type YouTubeAccountInfo,
} from '@/api/client'

export function TestConsole() {
  const qc = useQueryClient()
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [authError, setAuthError] = useState<string | null>(null)
  const [actionMsg, setActionMsg] = useState<string | null>(null)
  const [selectedVideoId, setSelectedVideoId] = useState<string | null>(null)

  // New project state
  const [mode, setMode] = useState<'youtube' | 'upload'>('youtube')
  const [ytUrl, setYtUrl] = useState('')
  const [title, setTitle] = useState('')
  const [clipCount, setClipCount] = useState(5)
  const [lengthChoice, setLengthChoice] = useState<'short' | 'medium' | 'long'>('medium')
  const [style, setStyle] = useState<'bold_pop' | 'boxed' | 'clean'>('bold_pop')
  const [rights, setRights] = useState(false)
  const [file, setFile] = useState<File | null>(null)
  const [uploadPct, setUploadPct] = useState<number | null>(null)
  const [submitting, setSubmitting] = useState(false)

  const health = useQuery({
    queryKey: ['health'],
    queryFn: () => apiRequest<{ status: string }>('/api/health'),
    refetchInterval: 15000,
  })

  const me = useQuery({
    queryKey: ['me'],
    queryFn: async () => {
      try {
        const res = await apiRequest<{ user: UserInfo }>('/api/me')
        return res.user
      } catch (err) {
        if (err instanceof ApiError && err.status === 401) return null
        throw err
      }
    },
    retry: false,
  })

  const user = me.data ?? null

  const videos = useQuery({
    queryKey: ['videos'],
    queryFn: () => apiRequest<{ videos: VideoInfo[] }>('/api/videos'),
    enabled: Boolean(user),
    refetchInterval: (query) => {
      const list = query.state.data?.videos ?? []
      return list.some((v) => v.status === 'waiting' || v.status === 'working')
        ? 3000
        : false
    },
  })

  const ytAccount = useQuery({
    queryKey: ['youtube-account'],
    queryFn: () => apiRequest<YouTubeAccountInfo>('/api/youtube/account'),
    enabled: Boolean(user),
  })

  const posts = useQuery({
    queryKey: ['posts'],
    queryFn: () => apiRequest<{ posts: PostInfo[] }>('/api/posts'),
    enabled: Boolean(user),
  })

  const clips = useQuery({
    queryKey: ['clips', selectedVideoId],
    queryFn: () =>
      apiRequest<{ clips: ClipInfo[] }>(`/api/videos/${selectedVideoId}/clips`),
    enabled: Boolean(user && selectedVideoId),
  })

  useEffect(() => {
    const list = videos.data?.videos ?? []
    if (!selectedVideoId && list.length > 0) {
      setSelectedVideoId(list[0].id)
    } else if (selectedVideoId && !list.some((v) => v.id === selectedVideoId)) {
      setSelectedVideoId(list[0]?.id ?? null)
    }
  }, [videos.data, selectedVideoId])

  const selectedVideo =
    videos.data?.videos.find((v) => v.id === selectedVideoId) ?? null

  async function handleLogin(e: FormEvent) {
    e.preventDefault()
    setAuthError(null)
    try {
      await apiRequest('/api/login', {
        method: 'POST',
        body: JSON.stringify({ username, password }),
      })
      setPassword('')
      await qc.invalidateQueries()
    } catch (err) {
      setAuthError(err instanceof Error ? err.message : 'Sign-in failed.')
    }
  }

  async function handleLogout() {
    await apiRequest('/api/logout', { method: 'POST' })
    setSelectedVideoId(null)
    await qc.invalidateQueries()
  }

  async function handleCreateProject(e: FormEvent) {
    e.preventDefault()
    setActionMsg(null)
    setSubmitting(true)
    try {
      if (mode === 'youtube') {
        const res = await apiRequest<{ video: VideoInfo }>('/api/videos', {
          method: 'POST',
          body: JSON.stringify({
            source_url: ytUrl,
            title: title || undefined,
            clip_count: clipCount,
            length_choice: lengthChoice,
            style,
            rights_confirmed: rights,
          }),
        })
        setSelectedVideoId(res.video.id)
        setYtUrl('')
        setTitle('')
        setActionMsg(`Queued YouTube project "${res.video.title}".`)
      } else if (file) {
        setUploadPct(0)
        const res = await uploadFileInChunks(file, {
          title,
          clip_count: clipCount,
          length_choice: lengthChoice,
          style,
          rights_confirmed: rights,
          onProgress: setUploadPct,
        })
        setSelectedVideoId(res.video_id)
        setFile(null)
        setTitle('')
        setUploadPct(null)
        setActionMsg(`Uploaded "${res.title}" and queued processing.`)
      }
      await qc.invalidateQueries({ queryKey: ['videos'] })
    } catch (err) {
      setUploadPct(null)
      setActionMsg(err instanceof Error ? err.message : 'Failed to create project.')
    } finally {
      setSubmitting(false)
    }
  }

  async function handleRetry(videoId: string) {
    setActionMsg(null)
    try {
      await apiRequest(`/api/videos/${videoId}/retry`, { method: 'POST' })
      setActionMsg('Project re-queued.')
      await qc.invalidateQueries({ queryKey: ['videos'] })
    } catch (err) {
      setActionMsg(err instanceof Error ? err.message : 'Retry failed.')
    }
  }

  async function handleDeleteVideo(videoId: string, videoTitle: string) {
    if (!window.confirm(`Delete "${videoTitle}" and all its clips?`)) return
    setActionMsg(null)
    try {
      await apiRequest(`/api/videos/${videoId}`, { method: 'DELETE' })
      setActionMsg(`Deleted "${videoTitle}".`)
      await qc.invalidateQueries({ queryKey: ['videos'] })
    } catch (err) {
      setActionMsg(err instanceof Error ? err.message : 'Delete failed.')
    }
  }

  async function handleDecision(clip: ClipInfo, decision: 'approved' | 'rejected') {
    try {
      await apiRequest(`/api/clips/${clip.id}`, {
        method: 'PATCH',
        body: JSON.stringify({ decision }),
      })
      await qc.invalidateQueries({ queryKey: ['clips', clip.video_id] })
    } catch (err) {
      setActionMsg(err instanceof Error ? err.message : 'Could not update clip.')
    }
  }

  async function handleExportZip(videoId: string) {
    setActionMsg(null)
    const res = await fetch(`/api/videos/${videoId}/export`, {
      method: 'POST',
      headers: { [CSRF_HEADER]: '1', 'Content-Type': 'application/json' },
      credentials: 'same-origin',
      body: JSON.stringify({}),
    })
    if (!res.ok) {
      let msg = 'Export failed.'
      try {
        const body = await res.json()
        msg = body?.error?.message ?? msg
      } catch {
        // keep default
      }
      setActionMsg(msg)
      return
    }
    const blob = await res.blob()
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = `clips-${videoId.slice(0, 8)}.zip`
    a.click()
    URL.revokeObjectURL(url)
  }

  const inputClass =
    'w-full rounded-md border border-slate-700 bg-slate-900 px-3 py-2 text-sm text-slate-100 placeholder:text-slate-500 focus:border-sky-400 focus:outline-none'
  const btnClass =
    'rounded-md bg-slate-100 px-3 py-2 text-sm font-medium text-slate-950 hover:bg-white disabled:opacity-40 cursor-pointer'
  const btnGhostClass =
    'rounded-md border border-slate-700 bg-slate-900 px-3 py-1.5 text-xs font-medium text-slate-200 hover:bg-slate-800 cursor-pointer'

  return (
    <div className="min-h-screen bg-slate-950 text-slate-100">
      <header className="border-b border-slate-800 px-6 py-3">
        <div className="mx-auto flex max-w-6xl items-center justify-between gap-4">
          <div className="flex items-center gap-3">
            <span className="text-base font-semibold tracking-tight">ClipStudio</span>
            <span className="rounded border border-slate-700 px-2 py-0.5 text-xs text-slate-400">
              Temporary Backend Test Console
            </span>
          </div>
          <div className="flex items-center gap-4 text-xs">
            <span
              className={
                health.data?.status === 'ok' ? 'text-emerald-400' : 'text-rose-400'
              }
            >
              API: {health.data?.status === 'ok' ? 'ok' : health.isLoading ? 'checking...' : 'offline'}
            </span>
            <a href="http://127.0.0.1:8000/docs" target="_blank" rel="noreferrer" className="text-sky-400 hover:underline">
              /docs
            </a>
            {user && (
              <>
                <span className="text-slate-300">Signed in as <strong>{user.username}</strong></span>
                <button type="button" onClick={handleLogout} className={btnGhostClass}>
                  Sign out
                </button>
              </>
            )}
          </div>
        </div>
      </header>

      <main className="mx-auto max-w-6xl space-y-6 px-6 py-8">
        {actionMsg && (
          <div className="flex items-center justify-between rounded-md border border-slate-700 bg-slate-900 px-4 py-2 text-sm text-slate-200">
            <span>{actionMsg}</span>
            <button type="button" onClick={() => setActionMsg(null)} className="text-xs text-slate-400 hover:text-white">
              Dismiss
            </button>
          </div>
        )}

        {me.isLoading ? (
          <p className="text-sm text-slate-400">Checking session…</p>
        ) : !user ? (
          <section className="mx-auto max-w-md rounded-lg border border-slate-800 bg-slate-900/60 p-6">
            <h1 className="text-lg font-semibold">Sign in to test the backend</h1>
            <p className="mt-1 text-xs text-slate-400">
              No public sign-up. Create an account in PowerShell:
            </p>
            <pre className="mt-2 overflow-x-auto rounded bg-slate-950 p-2 text-xs text-sky-300">
              cd M:\clipstudio\backend{'\n'}uv run python -m app.cli create-user yourname
            </pre>
            <form onSubmit={handleLogin} className="mt-4 space-y-3">
              <div>
                <label className="mb-1 block text-xs text-slate-400">Username</label>
                <input
                  className={inputClass}
                  value={username}
                  onChange={(e) => setUsername(e.target.value)}
                  required
                />
              </div>
              <div>
                <label className="mb-1 block text-xs text-slate-400">Password</label>
                <input
                  className={inputClass}
                  type="password"
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  required
                />
              </div>
              {authError && <p className="text-xs text-rose-400">{authError}</p>}
              <button type="submit" className={`${btnClass} w-full`}>
                Sign in
              </button>
            </form>
          </section>
        ) : (
          <div className="grid gap-6 lg:grid-cols-3">
            {/* Left column: New project + Projects list */}
            <div className="space-y-6">
              <section className="rounded-lg border border-slate-800 bg-slate-900/50 p-4">
                <h2 className="text-sm font-semibold">New Project</h2>
                <div className="mt-3 flex gap-2">
                  <button
                    type="button"
                    onClick={() => setMode('youtube')}
                    className={mode === 'youtube' ? btnClass : btnGhostClass}
                  >
                    YouTube link
                  </button>
                  <button
                    type="button"
                    onClick={() => setMode('upload')}
                    className={mode === 'upload' ? btnClass : btnGhostClass}
                  >
                    Upload file
                  </button>
                </div>

                <form onSubmit={handleCreateProject} className="mt-3 space-y-3">
                  {mode === 'youtube' ? (
                    <input
                      className={inputClass}
                      placeholder="https://www.youtube.com/watch?v=..."
                      value={ytUrl}
                      onChange={(e) => setYtUrl(e.target.value)}
                      required
                    />
                  ) : (
                    <input
                      type="file"
                      accept="video/*"
                      className="block w-full text-xs text-slate-300 file:mr-3 file:rounded file:border-0 file:bg-slate-800 file:px-3 file:py-1.5 file:text-xs file:text-slate-100"
                      onChange={(e) => setFile(e.target.files?.[0] ?? null)}
                      required
                    />
                  )}
                  <input
                    className={inputClass}
                    placeholder="Title (optional)"
                    value={title}
                    onChange={(e) => setTitle(e.target.value)}
                  />
                  <div className="grid grid-cols-3 gap-2">
                    <label className="text-xs text-slate-400">
                      Clips
                      <input
                        type="number"
                        min={2}
                        max={10}
                        className={`${inputClass} mt-1`}
                        value={clipCount}
                        onChange={(e) => setClipCount(Number(e.target.value))}
                      />
                    </label>
                    <label className="text-xs text-slate-400">
                      Length
                      <select
                        className={`${inputClass} mt-1`}
                        value={lengthChoice}
                        onChange={(e) =>
                          setLengthChoice(e.target.value as 'short' | 'medium' | 'long')
                        }
                      >
                        <option value="short">Short</option>
                        <option value="medium">Medium</option>
                        <option value="long">Long</option>
                      </select>
                    </label>
                    <label className="text-xs text-slate-400">
                      Style
                      <select
                        className={`${inputClass} mt-1`}
                        value={style}
                        onChange={(e) =>
                          setStyle(e.target.value as 'bold_pop' | 'boxed' | 'clean')
                        }
                      >
                        <option value="bold_pop">Bold Pop</option>
                        <option value="boxed">Boxed</option>
                        <option value="clean">Clean</option>
                      </select>
                    </label>
                  </div>
                  <label className="flex items-start gap-2 text-xs text-slate-300">
                    <input
                      type="checkbox"
                      checked={rights}
                      onChange={(e) => setRights(e.target.checked)}
                      className="mt-0.5"
                    />
                    This is my video or I have permission to use it.
                  </label>
                  {uploadPct !== null && (
                    <p className="text-xs text-sky-400">Uploading… {uploadPct}%</p>
                  )}
                  <button
                    type="submit"
                    disabled={submitting || !rights || (mode === 'upload' && !file)}
                    className={`${btnClass} w-full`}
                  >
                    {submitting ? 'Submitting…' : 'Make clips'}
                  </button>
                </form>
              </section>

              <section className="rounded-lg border border-slate-800 bg-slate-900/50 p-4">
                <h2 className="text-sm font-semibold">
                  Your Projects ({videos.data?.videos.length ?? 0})
                </h2>
                <div className="mt-3 space-y-2">
                  {(videos.data?.videos ?? []).length === 0 ? (
                    <p className="text-xs text-slate-500">No projects yet.</p>
                  ) : (
                    videos.data?.videos.map((v) => (
                      <div
                        key={v.id}
                        onClick={() => setSelectedVideoId(v.id)}
                        className={`cursor-pointer rounded-md border p-3 text-xs ${
                          selectedVideoId === v.id
                            ? 'border-sky-500 bg-slate-800/80'
                            : 'border-slate-800 bg-slate-950/60 hover:border-slate-700'
                        }`}
                      >
                        <div className="flex items-center justify-between gap-2">
                          <span className="truncate font-medium text-slate-100">{v.title}</span>
                          <span className="rounded bg-slate-800 px-1.5 py-0.5 text-[11px] uppercase text-slate-300">
                            {v.status}
                          </span>
                        </div>
                        {v.job && (
                          <p className="mt-1 text-slate-400">
                            Stage: {v.job.stage} ({v.job.progress}%)
                            {v.job.error ? ` — ${v.job.error}` : ''}
                          </p>
                        )}
                        <div className="mt-2 flex gap-2">
                          {v.status === 'failed' && (
                            <button
                              type="button"
                              onClick={(e) => {
                                e.stopPropagation()
                                handleRetry(v.id)
                              }}
                              className={btnGhostClass}
                            >
                              Retry
                            </button>
                          )}
                          <button
                            type="button"
                            onClick={(e) => {
                              e.stopPropagation()
                              handleDeleteVideo(v.id, v.title)
                            }}
                            className="rounded border border-rose-800 px-2 py-1 text-[11px] text-rose-300 hover:bg-rose-950 cursor-pointer"
                          >
                            Delete
                          </button>
                        </div>
                      </div>
                    ))
                  )}
                </div>
              </section>

              <section className="rounded-lg border border-slate-800 bg-slate-900/50 p-4 text-xs">
                <h2 className="text-sm font-semibold">YouTube & Scheduled Posts</h2>
                <p className="mt-2 text-slate-400">
                  YouTube:{' '}
                  {ytAccount.data?.connected
                    ? `Connected (${ytAccount.data.channel_name})`
                    : 'Not connected'}
                </p>
                <p className="mt-1 text-slate-400">
                  Posts in DB: {posts.data?.posts.length ?? 0}
                </p>
              </section>
            </div>

            {/* Right column: Selected project clips */}
            <div className="space-y-4 lg:col-span-2">
              {!selectedVideo ? (
                <div className="rounded-lg border border-slate-800 bg-slate-900/40 p-8 text-center text-sm text-slate-400">
                  Create or select a project to inspect clips, streaming, and exports.
                </div>
              ) : (
                <>
                  <section className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-slate-800 bg-slate-900/50 p-4">
                    <div>
                      <h2 className="text-base font-semibold">{selectedVideo.title}</h2>
                      <p className="text-xs text-slate-400">
                        ID: {selectedVideo.id} · Status: {selectedVideo.status} · Source:{' '}
                        {selectedVideo.source_type}
                      </p>
                    </div>
                    <button
                      type="button"
                      onClick={() => handleExportZip(selectedVideo.id)}
                      className={btnGhostClass}
                    >
                      Export Approved ZIP
                    </button>
                  </section>

                  <section className="grid gap-4 sm:grid-cols-2">
                    {(clips.data?.clips ?? []).length === 0 ? (
                      <p className="text-xs text-slate-500">
                        No clips yet (make sure the worker is running and `.env` has your Gemini/Ollama key).
                      </p>
                    ) : (
                      clips.data?.clips.map((c, idx) => (
                        <article
                          key={c.id}
                          className={`rounded-lg border bg-slate-900/60 p-3 text-xs ${
                            c.decision === 'approved'
                              ? 'border-emerald-600'
                              : c.decision === 'rejected'
                                ? 'border-slate-800 opacity-60'
                                : 'border-slate-800'
                          }`}
                        >
                          <div className="flex items-start justify-between gap-2">
                            <div>
                              <span className="text-slate-400">#{idx + 1}</span>{' '}
                              <strong className="text-slate-100">{c.headline}</strong>
                            </div>
                            <span className="rounded bg-slate-800 px-2 py-0.5 font-mono text-sky-300">
                              {c.score.toFixed(1)}
                            </span>
                          </div>
                          {c.has_file && (
                            <video
                              controls
                              preload="none"
                              poster={c.has_thumb ? `/api/clips/${c.id}/thumbnail?v=${c.version}` : undefined}
                              src={`/api/clips/${c.id}/file?v=${c.version}`}
                              className="mt-2 aspect-[9/16] max-h-80 w-full rounded bg-black object-contain"
                            />
                          )}
                          <p className="mt-2 text-slate-400">{c.reason}</p>
                          <div className="mt-2 flex flex-wrap gap-2">
                            <button
                              type="button"
                              onClick={() => handleDecision(c, 'approved')}
                              className={btnGhostClass}
                            >
                              Approve
                            </button>
                            <button
                              type="button"
                              onClick={() => handleDecision(c, 'rejected')}
                              className={btnGhostClass}
                            >
                              Reject
                            </button>
                            {c.has_file && (
                              <a href={`/api/clips/${c.id}/file?download=1`} className={btnGhostClass}>
                                MP4
                              </a>
                            )}
                            {c.has_srt && (
                              <a href={`/api/clips/${c.id}/srt?download=1`} className={btnGhostClass}>
                                SRT
                              </a>
                            )}
                            {c.has_thumb && (
                              <a href={`/api/clips/${c.id}/thumbnail?download=1`} className={btnGhostClass}>
                                Thumb
                              </a>
                            )}
                          </div>
                        </article>
                      ))
                    )}
                  </section>
                </>
              )}
            </div>
          </div>
        )}
      </main>
    </div>
  )
}
