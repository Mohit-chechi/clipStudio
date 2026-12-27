import { useEffect, useMemo, useState } from 'react'
import { CalendarDays, Film, Folder, House, Plus, Search, Settings, ShieldCheck } from 'lucide-react'
import { useNavigate } from 'react-router'
import { cn } from 'cn'
import { useAllClips, useVideos } from '@/api/studio'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'

interface PaletteItem {
  id: string
  group: 'Pages' | 'Projects' | 'Clips'
  label: string
  hint?: string
  to: string
  icon: typeof House
}

export function CommandPalette() {
  const navigate = useNavigate()
  const [open, setOpen] = useState(false)
  const [query, setQuery] = useState('')
  const [selectedIndex, setSelectedIndex] = useState(0)

  const videos = useVideos()
  const clips = useAllClips()

  useEffect(() => {
    function onKeyDown(event: KeyboardEvent) {
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 'k') {
        event.preventDefault()
        setOpen((prev) => !prev)
        setQuery('')
        setSelectedIndex(0)
      }
    }
    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
  }, [])

  const items = useMemo<PaletteItem[]>(() => {
    const pages: PaletteItem[] = [
      { id: 'page-home', group: 'Pages', label: 'Studio (Home)', to: '/', icon: House },
      { id: 'page-new', group: 'Pages', label: 'New project', to: '/new', icon: Plus },
      { id: 'page-library', group: 'Pages', label: 'Library', to: '/library', icon: Film },
      { id: 'page-plan', group: 'Pages', label: 'Schedule', to: '/schedule', icon: CalendarDays },
      { id: 'page-settings', group: 'Pages', label: 'Settings', to: '/settings', icon: Settings },
      { id: 'page-privacy', group: 'Pages', label: 'Privacy', to: '/privacy', icon: ShieldCheck },
    ]
    const projects: PaletteItem[] = (videos.data?.videos ?? []).map((v) => ({
      id: `proj-${v.id}`,
      group: 'Projects',
      label: v.title,
      hint: `${v.clip_count_ready} clips`,
      to: `/projects/${v.id}`,
      icon: Folder,
    }))
    const clipItems: PaletteItem[] = (clips.data?.clips ?? []).map((c) => ({
      id: `clip-${c.id}`,
      group: 'Clips',
      label: c.headline,
      hint: c.project_title,
      to: `/projects/${c.video_id}/clips/${c.id}`,
      icon: Film,
    }))
    const all = [...pages, ...projects, ...clipItems]
    const q = query.trim().toLowerCase()
    if (!q) return all.slice(0, 18)
    return all
      .filter(
        (item) =>
          item.label.toLowerCase().includes(q) ||
          (item.hint ?? '').toLowerCase().includes(q) ||
          item.group.toLowerCase().includes(q),
      )
      .slice(0, 20)
  }, [videos.data, clips.data, query])

  const safeIndex = items.length === 0 ? 0 : Math.min(selectedIndex, items.length - 1)

  function go(item: PaletteItem) {
    setOpen(false)
    setQuery('')
    void navigate(item.to)
  }

  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogContent className="border-border bg-elevated text-ink sm:max-w-lg">
        <DialogHeader>
          <DialogTitle className="font-heading text-section text-ink">Quick jump</DialogTitle>
          <DialogDescription className="text-xs text-ink-muted">
            Use arrow keys and Enter to open a page, project, or clip.
          </DialogDescription>
        </DialogHeader>
        <div className="relative">
          <Label htmlFor="command-palette-search" className="sr-only">
            Search pages, projects, and clips
          </Label>
          <Search
            className="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-ink-muted"
            aria-hidden
          />
          <Input
            id="command-palette-search"
            autoFocus
            value={query}
            placeholder="Jump to a page, project, or clip..."
            onChange={(e) => {
              setQuery(e.target.value)
              setSelectedIndex(0)
            }}
            onKeyDown={(e) => {
              if (e.key === 'ArrowDown') {
                e.preventDefault()
                setSelectedIndex((prev) => Math.min(items.length - 1, prev + 1))
              } else if (e.key === 'ArrowUp') {
                e.preventDefault()
                setSelectedIndex((prev) => Math.max(0, prev - 1))
              } else if (e.key === 'Enter' && items[safeIndex]) {
                e.preventDefault()
                go(items[safeIndex])
              }
            }}
            className="h-11 pl-9"
          />
        </div>

        <div className="flex max-h-72 flex-col gap-1 overflow-y-auto pt-1">
          {items.length === 0 ? (
            <p className="py-6 text-center text-small text-ink-muted">No matches found.</p>
          ) : (
            items.map((item, idx) => {
              const Icon = item.icon
              const active = idx === safeIndex
              return (
                <button
                  key={item.id}
                  type="button"
                  onMouseEnter={() => setSelectedIndex(idx)}
                  onClick={() => go(item)}
                  className={cn(
                    'flex min-h-11 w-full items-center gap-3 rounded-control px-3 py-2 text-left transition-colors',
                    active ? 'bg-violet/25 text-ink' : 'text-ink-muted hover:bg-surface/70 hover:text-ink',
                  )}
                >
                  <Icon className="size-4 shrink-0 text-cyan" aria-hidden />
                  <span className="min-w-0 flex-1 truncate text-small font-medium text-ink">
                    {item.label}
                  </span>
                  <span className="shrink-0 text-xs text-ink-muted">
                    {item.hint ? item.hint : item.group}
                  </span>
                </button>
              )
            })
          )}
        </div>
      </DialogContent>
    </Dialog>
  )
}
