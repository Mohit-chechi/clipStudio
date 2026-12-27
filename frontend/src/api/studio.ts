import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  apiRequest,
  type ClipInfo,
  type JobInfo,
  type PostInfo,
  type VideoInfo,
  type YouTubeAccountInfo,
} from '@/api/client'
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

export interface LibraryClipInfo extends ClipInfo {
  project_title: string
}

export function useAllClips() {
  return useQuery({
    queryKey: ['all-clips'],
    queryFn: () => apiRequest<{ clips: LibraryClipInfo[] }>('/api/clips'),
  })
}

export interface TranscriptWord {
  i: number
  start: number
  end: number
  text: string
  probability: number
}

export interface TranscriptSentence {
  id: number
  start: number
  end: number
  text: string
  start_word_i: number
  end_word_i: number
}

export function useTranscript(videoId: string, enabled = true) {
  return useQuery({
    queryKey: ['transcript', videoId],
    queryFn: () =>
      apiRequest<{ words: TranscriptWord[]; sentences: TranscriptSentence[] }>(
        `/api/videos/${videoId}/transcript`,
      ),
    enabled,
  })
}

export function usePosts() {
  return useQuery({
    queryKey: ['posts'],
    queryFn: () => apiRequest<{ posts: PostInfo[] }>('/api/posts'),
    refetchInterval: (query) =>
      query.state.data?.posts.some((p) => p.status === 'uploading') ? 2000 : false,
  })
}

export function useYouTubeAccount() {
  return useQuery({
    queryKey: ['youtube-account'],
    queryFn: () => apiRequest<YouTubeAccountInfo>('/api/youtube/account'),
  })
}

export interface ClipFrameInfo {
  name: string
  url: string
}

export function useClipFrames(clipId: string) {
  return useQuery({
    queryKey: ['clip-frames', clipId],
    queryFn: () => apiRequest<{ frames: ClipFrameInfo[] }>(`/api/clips/${clipId}/frames`),
  })
}

export interface ThumbnailPayload {
  frame_name: string
  line1: string
  line2: string
  line1_color: string
  line2_color: string
  position: 'top' | 'middle' | 'bottom'
}

export function useGenerateThumbnail(videoId: string, clipId: string) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (payload: ThumbnailPayload) =>
      apiRequest<{ clip: ClipInfo }>(`/api/clips/${clipId}/thumbnail`, {
        method: 'POST',
        body: JSON.stringify(payload),
      }),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['clips', videoId] }),
  })
}

export async function schedulePost(
  clipId: string,
  title: string,
  description: string,
  madeForKids: boolean,
  localTime: string,
) {
  const made = await apiRequest<{ post: { id: string } }>('/api/posts', {
    method: 'POST',
    body: JSON.stringify({
      clip_id: clipId,
      title: title.slice(0, 100),
      description,
      made_for_kids: madeForKids,
      publish_at: localTime ? new Date(localTime).toISOString() : null,
    }),
  })
  await apiRequest(`/api/posts/${made.post.id}/publish`, { method: 'POST' })
}

export function usePatchPost() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: ({
      postId,
      changes,
    }: {
      postId: string
      changes: { publish_at?: string; status?: 'draft' | 'cancelled' }
    }) =>
      apiRequest<{ post: PostInfo }>(`/api/posts/${postId}`, {
        method: 'PATCH',
        body: JSON.stringify(changes),
      }),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['posts'] }),
  })
}

export function useChangePassword() {
  return useMutation({
    mutationFn: (payload: { current_password: string; new_password: string }) =>
      apiRequest<{ ok?: boolean; message?: string }>('/api/password', {
        method: 'POST',
        body: JSON.stringify(payload),
      }),
  })
}

export function useConnectYouTube() {
  return useMutation({
    mutationFn: () => apiRequest<{ auth_url: string }>('/api/youtube/connect'),
  })
}

export function useDisconnectYouTube() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: () => apiRequest('/api/youtube/account', { method: 'DELETE' }),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['youtube-account'] }),
  })
}

export function useLogout() {
  return useMutation({
    mutationFn: () => apiRequest('/api/logout', { method: 'POST' }),
  })
}

export function useAudioAssets() {
  return useQuery({
    queryKey: ['audio-assets'],
    queryFn: () => apiRequest<{ sfx: string[]; music: string[] }>('/api/assets/audio'),
  })
}

export interface BrandKitInfo {
  brand_color: string
  has_logo: boolean
}

export function useBrandKit() {
  return useQuery({
    queryKey: ['brand-kit'],
    queryFn: () => apiRequest<BrandKitInfo>('/api/brand'),
  })
}

export function useUpdateBrandColor() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (brand_color: string) =>
      apiRequest<BrandKitInfo>('/api/brand', {
        method: 'PATCH',
        body: JSON.stringify({ brand_color }),
      }),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['brand-kit'] }),
  })
}

export function useUploadBrandLogo() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (file: File) =>
      apiRequest<BrandKitInfo>('/api/brand/logo', {
        method: 'POST',
        body: file,
        headers: { 'Content-Type': 'image/png' },
      }),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['brand-kit'] }),
  })
}

export function useDeleteBrandLogo() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: () => apiRequest<BrandKitInfo>('/api/brand/logo', { method: 'DELETE' }),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['brand-kit'] }),
  })
}

export interface SavedLookPayload {
  name: string
  style: 'bold_pop' | 'boxed' | 'clean' | 'neon_lime' | 'minimal'
  caption_position: 'lower' | 'middle'
  color_look: 'none' | 'bright' | 'warm' | 'mono'
  progress_bar: boolean
  punch_in: boolean
  tighten: boolean
  sfx: string
  music: string
  even_loudness?: boolean
  denoise?: boolean
}

export interface SavedLookInfo extends SavedLookPayload {
  id: string
  created_at: string
}

export function useSavedLooks() {
  return useQuery({
    queryKey: ['saved-looks'],
    queryFn: () => apiRequest<{ looks: SavedLookInfo[] }>('/api/looks'),
  })
}

export function useCreateSavedLook() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (payload: SavedLookPayload) =>
      apiRequest<{ look: SavedLookInfo }>('/api/looks', {
        method: 'POST',
        body: JSON.stringify(payload),
      }),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['saved-looks'] }),
  })
}

export function useDeleteSavedLook() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (lookId: string) =>
      apiRequest<{ ok: boolean }>(`/api/looks/${lookId}`, { method: 'DELETE' }),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['saved-looks'] }),
  })
}

export interface SpellingSuggestion {
  i: number
  old: string
  new: string
}

export function useFixSpelling(clipId: string) {
  return useMutation({
    mutationFn: () =>
      apiRequest<{ changes: SpellingSuggestion[] }>(`/api/clips/${clipId}/fix-spelling`, {
        method: 'POST',
      }),
  })
}

export function useCustomWords() {
  return useQuery({
    queryKey: ['custom-words'],
    queryFn: () => apiRequest<{ custom_words: string }>('/api/words'),
  })
}

export function useUpdateCustomWords() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (custom_words: string) =>
      apiRequest<{ custom_words: string }>('/api/words', {
        method: 'PATCH',
        body: JSON.stringify({ custom_words }),
      }),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['custom-words'] }),
  })
}

export function useReplaceWords(videoId: string) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (payload: {
      find: string
      replace: string
      clip_id?: string | null
      preview: boolean
    }) =>
      apiRequest<{ count: number; clips_affected: number; applied: boolean }>(
        `/api/videos/${videoId}/replace-words`,
        {
          method: 'POST',
          body: JSON.stringify(payload),
        },
      ),
    onSuccess: (data) => {
      if (data.applied) {
        void queryClient.invalidateQueries({ queryKey: ['clips', videoId] })
      }
    },
  })
}

export interface ClipChanges {
  start?: number
  end?: number
  headline?: string
  description?: string
  hashtags?: string[]
  style?: 'bold_pop' | 'boxed' | 'clean' | 'neon_lime' | 'minimal'
  caption_position?: 'lower' | 'middle'
  caption_edits?: Record<string, string>
  crop_mode?: 'auto' | 'manual' | 'full' | 'dual'
  crop_x?: number
  color_look?: 'none' | 'bright' | 'warm' | 'mono'
  progress_bar?: boolean
  punch_in?: boolean
  tighten?: boolean
  sfx?: string
  music?: string
  even_loudness?: boolean
  denoise?: boolean
  highlight_important?: boolean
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

export function useCancelVideo(videoId: string) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: () => apiRequest(`/api/videos/${videoId}/cancel`, { method: 'POST' }),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ['video', videoId] })
      void queryClient.invalidateQueries({ queryKey: ['videos'] })
    },
  })
}

export function useCaptureClipFrame(clipId: string) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (time: number) =>
      apiRequest<{ frame: ClipFrameInfo }>(`/api/clips/${clipId}/frame`, {
        method: 'POST',
        body: JSON.stringify({ time }),
      }),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['clip-frames', clipId] }),
  })
}

export function useRomanizeClip(videoId: string, clipId: string) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: () =>
      apiRequest<{ clip: ClipInfo }>(`/api/clips/${clipId}/romanize`, {
        method: 'POST',
      }),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['clips', videoId] }),
  })
}

export function useMoreClips(videoId: string) {
  return useMutation({
    mutationFn: () =>
      apiRequest<{ job: JobInfo }>(`/api/videos/${videoId}/more-clips`, {
        method: 'POST',
      }),
  })
}

export function useCreateManualClip(videoId: string) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (payload: { start: number; end: number; headline: string }) =>
      apiRequest<{ clip: ClipInfo; job: JobInfo }>(`/api/videos/${videoId}/clips`, {
        method: 'POST',
        body: JSON.stringify(payload),
      }),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['clips', videoId] }),
  })
}

export function useSuggestTitles(clipId: string) {
  return useMutation({
    mutationFn: () =>
      apiRequest<{ titles: string[] }>(`/api/clips/${clipId}/titles`, {
        method: 'POST',
      }),
  })
}

export function usePickHighlights(videoId: string, clipId: string) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: () =>
      apiRequest<{ clip: ClipInfo }>(`/api/clips/${clipId}/highlights`, {
        method: 'POST',
      }),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['clips', videoId] }),
  })
}

export function useWaveform(videoId: string, enabled = true) {
  return useQuery({
    queryKey: ['waveform', videoId],
    queryFn: () =>
      apiRequest<{ peaks: number[]; duration: number }>(
        `/api/videos/${videoId}/waveform?bars=240`,
      ),
    enabled,
    staleTime: 5 * 60 * 1000,
  })
}

export interface StorageProjectInfo {
  video_id: string
  title: string
  status: string
  total_bytes: number
  source_bytes: number
}

export interface StorageInfo {
  total_bytes: number
  source_bytes: number
  projects: StorageProjectInfo[]
}

export function useStorage() {
  return useQuery({
    queryKey: ['storage'],
    queryFn: () => apiRequest<StorageInfo>('/api/storage'),
  })
}

export function useCleanupSource() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (videoId: string) =>
      apiRequest<{ freed_bytes: number }>(`/api/videos/${videoId}/cleanup-source`, {
        method: 'POST',
      }),
    onSuccess: () => void queryClient.invalidateQueries({ queryKey: ['storage'] }),
  })
}

export interface PostKitInfo {
  youtube_title: string
  youtube_description: string
  instagram_caption: string
  linkedin_post: string
}

export function usePostKit(clipId: string) {
  return useMutation({
    mutationFn: () =>
      apiRequest<PostKitInfo>(`/api/clips/${clipId}/post-kit`, {
        method: 'POST',
      }),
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
