import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { apiRequest, type ClipInfo, type JobInfo, type VideoInfo } from '@/api/client'
import { isBusy } from '@/lib/status'

/* Pages call these hooks. Pages never call fetch themselves. */

export function useVideos() {
  return useQuery({
    queryKey: ['videos'],
    queryFn: () => apiRequest<{ videos: VideoInfo[] }>('/api/videos'),
    // Ask again every 2 seconds only while something is still processing.
    refetchInterval: (query) => (query.state.data?.videos.some(isBusy) ? 2000 : false),
  })
}

export function useVideo(videoId: string) {
  return useQuery({
    queryKey: ['video', videoId],
    queryFn: () => apiRequest<{ video: VideoInfo; job: JobInfo | null }>(`/api/videos/${videoId}`),
    refetchInterval: (query) =>
      query.state.data && isBusy(query.state.data.video) ? 2000 : false,
  })
}

export function useClips(videoId: string, enabled = true) {
  return useQuery({
    queryKey: ['clips', videoId],
    queryFn: () => apiRequest<{ clips: ClipInfo[] }>(`/api/videos/${videoId}/clips`),
    enabled,
  })
}

export interface ClipChanges {
  start?: number
  end?: number
  headline?: string
  description?: string
  hashtags?: string[]
  style?: 'bold_pop' | 'boxed' | 'clean'
  caption_position?: 'lower' | 'middle'
  caption_edits?: Record<string, string>
  crop_mode?: 'auto' | 'manual' | 'full'
  crop_x?: number
  decision?: 'pending' | 'approved' | 'rejected'
}

export function useSaveClip(videoId: string) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: ({ clipId, changes }: { clipId: string; changes: ClipChanges }) =>
      apiRequest<{ clip: ClipInfo }>(`/api/clips/${clipId}`, {
        method: 'PATCH',
        body: JSON.stringify(changes),
      }),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['clips', videoId] }),
  })
}

/** Starts a re-render and returns the job to watch with useJob. */
export function useRenderClip() {
  return useMutation({
    mutationFn: (clipId: string) =>
      apiRequest<{ job: JobInfo }>(`/api/clips/${clipId}/render`, { method: 'POST' }),
  })
}

export function useJob(jobId: string | null) {
  return useQuery({
    queryKey: ['job', jobId],
    queryFn: () => apiRequest<{ job: JobInfo }>(`/api/jobs/${jobId}`),
    enabled: jobId !== null,
    refetchInterval: (query) => {
      const status = query.state.data?.job.status
      return status === 'done' || status === 'failed' ? false : 1500
    },
  })
}

export function useRetryVideo(videoId: string) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: () => apiRequest(`/api/videos/${videoId}/retry`, { method: 'POST' }),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['video', videoId] }),
  })
}

export function useDeleteVideo() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (videoId: string) => apiRequest(`/api/videos/${videoId}`, { method: 'DELETE' }),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['videos'] }),
  })
}

/** Downloads the ZIP. An empty list means "all approved clips". */
export async function downloadZip(videoId: string, clipIds: string[] = []) {
  const res = await fetch(`/api/videos/${videoId}/export`, {
    method: 'POST',
    credentials: 'same-origin',
    headers: { 'Content-Type': 'application/json', 'X-ClipStudio-Request': '1' },
    body: JSON.stringify({ clip_ids: clipIds.length ? clipIds : null }),
  })
  if (!res.ok) {
    const data = (await res.json().catch(() => null)) as { error?: { message?: string } } | null
    throw new Error(data?.error?.message ?? 'Could not make the ZIP file.')
  }
  const url = URL.createObjectURL(await res.blob())
  const link = document.createElement('a')
  link.href = url
  link.download = 'clips.zip'
  link.click()
  URL.revokeObjectURL(url)
}
