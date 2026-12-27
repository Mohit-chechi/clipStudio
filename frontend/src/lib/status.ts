import type { StatusKind } from '@/components/clip/StatusChip'
import type { VideoInfo } from '@/api/client'

/** The only place that turns a server status into words. */
export const STAGES = [
  { key: 'get', label: 'Getting video' },
  { key: 'transcribe', label: 'Writing transcript' },
  { key: 'choose', label: 'Finding best moments' },
  { key: 'render', label: 'Making clips' },
  { key: 'thumbnails', label: 'Making thumbnails' },
] as const

export function videoStatus(video: VideoInfo): { status: StatusKind; label: string } {
  if (video.status === 'ready') return { status: 'ready', label: 'Ready' }
  if (video.status === 'failed') return { status: 'failed', label: 'Failed' }
  const stage = STAGES.find((s) => s.key === video.job?.stage)
  if (video.job?.status === 'running' && stage) {
    return { status: 'working', label: stage.label }
  }
  return { status: 'waiting', label: 'Waiting' }
}

export function isBusy(video: VideoInfo): boolean {
  return video.status !== 'ready' && video.status !== 'failed'
}

const POST_STATUS_MAP: Record<string, { status: StatusKind; label: string }> = {
  draft: { status: 'waiting', label: 'Not sent' },
  uploading: { status: 'working', label: 'Uploading' },
  scheduled: { status: 'ready', label: 'Scheduled' },
  posted: { status: 'approved', label: 'Posted' },
  private: { status: 'ready', label: 'Uploaded as private' },
  failed: { status: 'failed', label: 'Failed' },
  cancelled: { status: 'rejected', label: 'Cancelled' },
}

export function postStatus(status: string): { status: StatusKind; label: string } {
  return POST_STATUS_MAP[status] ?? { status: 'waiting', label: 'Not sent' }
}
