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
  length_choice: string
  style: string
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
  crop_mode: string
  crop_x: number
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
    style: 'bold_pop' | 'boxed' | 'clean'
    rights_confirmed: boolean
    onProgress: (pct: number) => void
  },
): Promise<{ video_id: string; job_id: string; title: string; status: string }> {
  const init = await apiRequest<{
    id: string
    chunk_size: number
    total_chunks: number
    received_chunks: number[]
  }>('/api/uploads', {
    method: 'POST',
    body: JSON.stringify({ file_name: file.name, size: file.size }),
  })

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
          })
          ok = true
          break
        } catch (err) {
          lastErr = err
        }
      }
      if (!ok) throw lastErr
    }
    opts.onProgress(Math.round(((i + 1) / init.total_chunks) * 100))
  }

  return apiRequest(`/api/uploads/${init.id}/complete`, {
    method: 'POST',
    body: JSON.stringify({
      title: opts.title || undefined,
      clip_count: opts.clip_count,
      length_choice: opts.length_choice,
      style: opts.style,
      rights_confirmed: opts.rights_confirmed,
    }),
  })
}
