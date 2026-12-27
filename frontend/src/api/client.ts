export const CSRF_HEADER = 'X-ClipStudio-Request'
export const CHUNK_SIZE_BYTES = 8 * 1024 * 1024

export interface ApiErrorShape {
  error?: {
    code?: string
    message?: string
  }
}

export class ApiError extends Error {
  status: number
  code: string

  constructor(status: number, code: string, message: string) {
    super(message)
    this.status = status
    this.code = code
  }
}

export async function apiRequest<T>(
  path: string,
  options: RequestInit = {},
): Promise<T> {
  const method = (options.method ?? 'GET').toUpperCase()
  const headers = new Headers(options.headers)
  if (['POST', 'PUT', 'PATCH', 'DELETE'].includes(method)) {
    headers.set(CSRF_HEADER, '1')
  }
  if (
    options.body &&
    typeof options.body === 'string' &&
    !headers.has('Content-Type')
  ) {
    headers.set('Content-Type', 'application/json')
  }

  const res = await fetch(path, {
    ...options,
    method,
    headers,
    credentials: 'same-origin',
  })

  if (!res.ok) {
    // A session can expire while a page is open: go back to the sign-in page.
    const signInCall = path === '/api/login' || path === '/api/me'
    if (res.status === 401 && !signInCall) {
      window.location.assign('/login')
    }
    let code = `http_${res.status}`
    let message = `Request failed (${res.status}).`
    try {
      const data = (await res.json()) as ApiErrorShape
      if (data.error?.code) code = data.error.code
      if (data.error?.message) message = data.error.message
    } catch {
      // keep fallback message
    }
    throw new ApiError(res.status, code, message)
  }

  return (await res.json()) as T
}

export interface UserInfo {
  id: string
  username: string
}

export interface JobInfo {
  id: string
  video_id: string
  clip_id: string | null
  type: string
  stage: string
  status: string
  attempts: number
  progress: number
  error: string | null
  updated_at: string
}

export interface VideoInfo {
  id: string
  source_type: string
  source_url: string | null
  title: string
  duration: number | null
  status: string
  clip_count: number
  clip_count_ready: number
  cover_clip_id?: string | null
  length_choice: string
  style: string
  mode?: 'long' | 'short'
  focus?: string
  video_type?: 'auto' | 'podcast' | 'interview' | 'lecture' | 'vlog'
  range_start?: number | null
  range_end?: number | null
  created_at: string
  job: JobInfo | null
}

export interface ClipInfo {
  id: string
  video_id: string
  start: number
  end: number
  duration: number
  headline: string
  reason: string
  description: string
  hashtags: string[]
  hook: number
  pacing: number
  engagement: number
  score: number
  style: string
  caption_position: string
  caption_edits: Record<string, string>
  crop_mode: string
  crop_x: number
  color_look?: 'none' | 'bright' | 'warm' | 'mono'
  progress_bar?: boolean
  punch_in?: boolean
  tighten?: boolean
  sfx?: string
  music?: string
  even_loudness?: boolean
  denoise?: boolean
  highlight_important?: boolean
  highlight_words?: number[]
  is_manual?: boolean
  thumb_choice: string | null
  thumb_text: {
    line1?: string
    line2?: string
    line1_color?: string
    line2_color?: string
    position?: 'top' | 'middle' | 'bottom'
  }
  decision: 'pending' | 'approved' | 'rejected'
  version: number
  has_file: boolean
  has_srt: boolean
  has_thumb: boolean
}

export interface PostInfo {
  id: string
  clip_id: string
  title: string
  description: string
  made_for_kids: boolean
  publish_at: string | null
  status: string
  youtube_id: string | null
  error: string | null
}

export interface YouTubeAccountInfo {
  connected: boolean
  channel_name: string | null
  token_expires_at: string | null
  needs_reconnect: boolean
}

export async function uploadFileInChunks(
  file: File,
  opts: {
    title: string
    clip_count: number
    length_choice: 'short' | 'medium' | 'long'
    style: 'bold_pop' | 'boxed' | 'clean' | 'neon_lime' | 'minimal'
    language?: 'auto' | 'en' | 'hi'
    mode?: 'long' | 'short'
    focus?: string
    video_type?: 'auto' | 'podcast' | 'interview' | 'lecture' | 'vlog'
    range_start?: number | null
    range_end?: number | null
    rights_confirmed: boolean
    onProgress: (pct: number) => void
    signal?: AbortSignal
  },
): Promise<{ video_id: string; job_id: string; title: string; status: string }> {
  // Remember the upload, so choosing the same file again continues where it stopped.
  const resumeKey = `clipstudio-upload:${file.name}:${file.size}:${file.lastModified}`
  const init = await findOrStartUpload(file, resumeKey)

  const chunkSize = init.chunk_size || CHUNK_SIZE_BYTES
  const received = new Set(init.received_chunks)

  for (let i = 0; i < init.total_chunks; i++) {
    if (!received.has(i)) {
      const slice = file.slice(i * chunkSize, (i + 1) * chunkSize)
      let ok = false
      let lastErr: unknown = null
      for (let attempt = 0; attempt < 3; attempt++) {
        try {
          await apiRequest(`/api/uploads/${init.id}/${i}`, {
            method: 'PUT',
            body: slice,
            signal: opts.signal,
          })
          ok = true
          break
        } catch (err) {
          lastErr = err
          if (opts.signal?.aborted) break
        }
      }
      if (!ok) throw lastErr
    }
    opts.onProgress(Math.round(((i + 1) / init.total_chunks) * 100))
  }

  const done = await apiRequest<{
    video_id: string
    job_id: string
    title: string
    status: string
  }>(`/api/uploads/${init.id}/complete`, {
    method: 'POST',
    body: JSON.stringify({
      title: opts.title || undefined,
      clip_count: opts.clip_count,
      length_choice: opts.length_choice,
      style: opts.style,
      language: opts.language ?? 'auto',
      mode: opts.mode ?? 'long',
      focus: opts.focus ?? '',
      video_type: opts.video_type ?? 'auto',
      range_start: opts.range_start ?? null,
      range_end: opts.range_end ?? null,
      rights_confirmed: opts.rights_confirmed,
    }),
  })
  forget(resumeKey)
  return done
}

interface UploadState {
  id: string
  chunk_size: number
  total_chunks: number
  received_chunks: number[]
}

async function findOrStartUpload(file: File, resumeKey: string): Promise<UploadState> {
  const oldId = remember(resumeKey)
  if (oldId) {
    try {
      return await apiRequest<UploadState>(`/api/uploads/${oldId}`)
    } catch {
      forget(resumeKey) // the server no longer has it
    }
  }
  const created = await apiRequest<UploadState>('/api/uploads', {
    method: 'POST',
    body: JSON.stringify({ file_name: file.name, size: file.size }),
  })
  remember(resumeKey, created.id)
  return created
}

/** localStorage can be blocked; uploading must still work then. */
function remember(key: string, value?: string): string | null {
  try {
    if (value !== undefined) localStorage.setItem(key, value)
    return localStorage.getItem(key)
  } catch {
    return null
  }
}

function forget(key: string) {
  try {
    localStorage.removeItem(key)
  } catch {
    // nothing to clean up
  }
}
