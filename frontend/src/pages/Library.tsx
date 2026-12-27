import { useState } from 'react'
import { Film, Search } from 'lucide-react'
import { Link } from 'react-router'
import { useAllClips } from '@/api/studio'
import { StatusChip } from '@/components/clip/StatusChip'
import { ChoiceGroup } from '@/components/common/ChoiceGroup'
import { EmptyState } from '@/components/common/EmptyState'
import { ErrorBox } from '@/components/common/ErrorBox'
import { PageHeader } from '@/components/common/PageHeader'
import { Panel } from '@/components/common/Panel'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Skeleton } from '@/components/ui/skeleton'
import { formatTime } from '@/lib/format'

type FilterValue = 'all' | 'approved' | 'pending' | 'rejected'

const FILTER_OPTIONS: { value: FilterValue; label: string }[] = [
  { value: 'all', label: 'All' },
  { value: 'approved', label: 'Approved' },
  { value: 'pending', label: 'New' },
  { value: 'rejected', label: 'Rejected' },
]

function chipForDecision(decision: 'pending' | 'approved' | 'rejected') {
  if (decision === 'approved') return { status: 'approved' as const, label: 'Approved' }
  if (decision === 'rejected') return { status: 'rejected' as const, label: 'Rejected' }
  return { status: 'ready' as const, label: 'New' }
}

export function Library() {
  const query = useAllClips()
  const [filter, setFilter] = useState<FilterValue>('all')
  const [search, setSearch] = useState('')

  const allClips = query.data?.clips ?? []
  const term = search.trim().toLowerCase()
  const filtered = allClips.filter((clip) => {
    if (filter !== 'all' && clip.decision !== filter) return false
    if (term && !clip.headline.toLowerCase().includes(term) && !clip.project_title.toLowerCase().includes(term)) {
      return false
    }
    return true
  })

  return (
    <div className="flex flex-col gap-6">
      <PageHeader
        title="Library"
        subtitle="Every clip from every project in one place."
        action={
          <div className="relative w-full sm:w-72">
            <Label htmlFor="library-search" className="sr-only">
              Search clips
            </Label>
            <Search
              className="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-ink-muted"
              aria-hidden
            />
            <Input
              id="library-search"
              type="search"
              placeholder="Search titles or projects"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              className="h-11 pl-9"
            />
          </div>
        }
      />

      <ChoiceGroup
        label="Filter clips"
        value={filter}
        options={FILTER_OPTIONS}
        onChange={setFilter}
      />

      {query.isPending ? (
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4">
          <Skeleton className="h-72 w-full rounded-card" />
          <Skeleton className="h-72 w-full rounded-card" />
          <Skeleton className="h-72 w-full rounded-card" />
          <Skeleton className="h-72 w-full rounded-card" />
        </div>
      ) : query.isError ? (
        <ErrorBox message={query.error.message} onRetry={() => void query.refetch()} />
      ) : filtered.length === 0 ? (
        <EmptyState
          icon={Film}
          title={allClips.length === 0 ? 'No clips yet' : 'No matching clips'}
          text={
            allClips.length === 0
              ? 'Create a project on Home to generate your first clips.'
              : 'Try a different filter or search word.'
          }
        />
      ) : (
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4">
          {filtered.map((clip) => {
            const chip = chipForDecision(clip.decision)
            return (
              <Link
                key={clip.id}
                to={`/projects/${clip.video_id}/clips/${clip.id}`}
                className="block rounded-card focus-visible:outline-none focus-visible:ring-3 focus-visible:ring-ring/50"
              >
                <Panel interactive className="flex h-full flex-col gap-3">
                  <div className="relative h-56 w-full overflow-hidden rounded-control border border-border bg-stage">
                    {clip.has_thumb ? (
                      <>
                        <img
                          src={`/api/clips/${clip.id}/thumbnail?v=${clip.version}`}
                          alt=""
                          aria-hidden
                          className="absolute inset-0 h-full w-full scale-110 object-cover opacity-35 blur-xl"
                        />
                        <img
                          src={`/api/clips/${clip.id}/thumbnail?v=${clip.version}`}
                          alt={clip.headline}
                          className="relative z-10 mx-auto h-full w-auto object-contain"
                        />
                      </>
                    ) : (
                      <div className="grid h-full w-full place-items-center text-cyan">
                        <Film className="size-8" aria-hidden />
                      </div>
                    )}
                  </div>
                  <div className="flex items-center justify-between gap-2">
                    <StatusChip status={chip.status} label={chip.label} />
                    <span className="font-heading text-body font-medium text-ink tabular-nums">
                      {Math.round(clip.score)}
                    </span>
                  </div>
                  <h2 className="font-heading line-clamp-2 min-w-0 text-body leading-snug font-semibold text-ink">
                    {clip.headline}
                  </h2>
                  <div className="mt-auto flex items-center justify-between gap-2 text-xs text-ink-muted">
                    <span className="truncate">{clip.project_title}</span>
                    <span className="shrink-0 tabular-nums">{formatTime(clip.duration)}</span>
                  </div>
                </Panel>
              </Link>
            )
          })}
        </div>
      )}
    </div>
  )
}
