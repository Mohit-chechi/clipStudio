import { useState } from 'react'
import { useMutation } from '@tanstack/react-query'
import { useNavigate } from 'react-router'
import { apiRequest, uploadFileInChunks } from '@/api/client'

export type VideoTypeValue = 'auto' | 'podcast' | 'interview' | 'lecture' | 'vlog'

export interface ProjectOptions {
  title: string
  clip_count: number
  length_choice: 'short' | 'medium' | 'long'
  style: 'bold_pop' | 'boxed' | 'clean' | 'neon_lime' | 'minimal'
  language: 'auto' | 'en' | 'hi'
  mode: 'long' | 'short'
  focus: string
  video_type: VideoTypeValue
  range_start: number | null
  range_end: number | null
  rights_confirmed: boolean
}

export interface SavedStartChoices {
  clip_count: number
  length_choice: ProjectOptions['length_choice']
  style: ProjectOptions['style']
  language: ProjectOptions['language']
  mode: ProjectOptions['mode']
  video_type: VideoTypeValue
}

const CHOICES_KEY = 'clipstudio-start-choices-v2'

export const DEFAULT_START_CHOICES: SavedStartChoices = {
  clip_count: 5,
  length_choice: 'medium',
  style: 'bold_pop',
  language: 'auto',
  mode: 'long',
  video_type: 'auto',
}

export function loadSavedChoices(): SavedStartChoices {
  try {
    const raw = localStorage.getItem(CHOICES_KEY)
    if (!raw) return DEFAULT_START_CHOICES
    const parsed = JSON.parse(raw) as Partial<SavedStartChoices>
    return {
      clip_count:
        typeof parsed.clip_count === 'number' && parsed.clip_count >= 2 && parsed.clip_count <= 10
          ? parsed.clip_count
          : 5,
      length_choice:
        parsed.length_choice === 'short' ||
        parsed.length_choice === 'medium' ||
        parsed.length_choice === 'long'
          ? parsed.length_choice
          : 'medium',
      style:
        parsed.style === 'bold_pop' ||
        parsed.style === 'boxed' ||
        parsed.style === 'clean' ||
        parsed.style === 'neon_lime' ||
        parsed.style === 'minimal'
          ? parsed.style
          : 'bold_pop',
      language:
        parsed.language === 'auto' || parsed.language === 'en' || parsed.language === 'hi'
          ? parsed.language
          : 'auto',
      mode: parsed.mode === 'short' || parsed.mode === 'long' ? parsed.mode : 'long',
      video_type:
        parsed.video_type === 'podcast' ||
        parsed.video_type === 'interview' ||
        parsed.video_type === 'lecture' ||
        parsed.video_type === 'vlog'
          ? parsed.video_type
          : 'auto',
    }
  } catch {
    return DEFAULT_START_CHOICES
  }
}

export function persistStartChoices(choices: SavedStartChoices): void {
  try {
    localStorage.setItem(CHOICES_KEY, JSON.stringify(choices))
  } catch {
    // localStorage may be unavailable; ignore safely
  }
}

export function formatFileSize(bytes: number): string {
  if (bytes >= 1024 * 1024 * 1024) {
    return `${(bytes / (1024 * 1024 * 1024)).toFixed(2)} GB`
  }
  if (bytes >= 1024 * 1024) {
    return `${(bytes / (1024 * 1024)).toFixed(1)} MB`
  }
  return `${Math.max(1, Math.round(bytes / 1024))} KB`
}

export const LENGTH_OPTIONS: {
  value: ProjectOptions['length_choice']
  label: string
  hint: string
}[] = [
  { value: 'short', label: 'Short', hint: '20–40 s' },
  { value: 'medium', label: 'Medium', hint: '30–60 s' },
  { value: 'long', label: 'Long', hint: '60–90 s' },
]

export const STYLE_OPTIONS: { value: ProjectOptions['style']; label: string }[] = [
  { value: 'bold_pop', label: 'Bold Pop' },
  { value: 'boxed', label: 'Boxed' },
  { value: 'clean', label: 'Clean' },
  { value: 'neon_lime', label: 'Neon Lime' },
  { value: 'minimal', label: 'Minimal Box' },
]

export const MODE_OPTIONS: { value: ProjectOptions['mode']; label: string; hint: string }[] = [
  { value: 'long', label: 'Cut clips from a long video', hint: '2 to 10 clips' },
  { value: 'short', label: 'Polish one short video', hint: '90 seconds or less' },
]

export const VIDEO_TYPE_OPTIONS: { value: VideoTypeValue; label: string }[] = [
  { value: 'auto', label: 'Auto' },
  { value: 'podcast', label: 'Podcast' },
  { value: 'interview', label: 'Interview' },
  { value: 'lecture', label: 'Lecture' },
  { value: 'vlog', label: 'Vlog' },
]

/** Parse `MM:SS`, `HH:MM:SS`, or seconds into non-negative seconds, or null if blank/invalid. */
export function parseTimeInput(raw: string): number | null {
  const trimmed = raw.trim()
  if (!trimmed) return null
  if (/^\d+(\.\d+)?$/.test(trimmed)) return Number(trimmed)
  const parts = trimmed.split(':').map((p) => Number(p))
  if (parts.some((n) => !Number.isFinite(n) || n < 0)) return null
  if (parts.length === 2) return parts[0] * 60 + parts[1]
  if (parts.length === 3) return parts[0] * 3600 + parts[1] * 60 + parts[2]
  return null
}

export const LANGUAGE_OPTIONS: { value: ProjectOptions['language']; label: string }[] = [
  { value: 'auto', label: 'Auto' },
  { value: 'en', label: 'English' },
  { value: 'hi', label: 'हिन्दी' },
]

export function useCreateProject(file: File | null, link: string, options: ProjectOptions) {
  const navigate = useNavigate()
  const [percent, setPercent] = useState(0)
  const create = useMutation({
    mutationFn: async () => {
      if (file) {
        setPercent(0)
        const done = await uploadFileInChunks(file, { ...options, onProgress: setPercent })
        return done.video_id
      }
      const made = await apiRequest<{ video: { id: string } }>('/api/videos', {
        method: 'POST',
        body: JSON.stringify({
          ...options,
          title: options.title.trim() || undefined,
          source_url: link.trim(),
        }),
      })
      return made.video.id
    },
    onSuccess: (videoId) => void navigate(`/projects/${videoId}`),
  })
  return { create, percent }
}
