import { useState } from 'react'
import { CalendarDays } from 'lucide-react'
import { Link } from 'react-router'
import type { PostInfo } from '@/api/client'
import { usePatchPost, usePosts, useYouTubeAccount } from '@/api/studio'
import { StatusChip } from '@/components/clip/StatusChip'
import { ActionButton } from '@/components/common/ActionButton'
import { EmptyState } from '@/components/common/EmptyState'
import { ErrorBox } from '@/components/common/ErrorBox'
import { PageHeader } from '@/components/common/PageHeader'
import { Panel } from '@/components/common/Panel'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Skeleton } from '@/components/ui/skeleton'
import { formatDate } from '@/lib/format'
import { postStatus } from '@/lib/status'

function dayHeading(iso: string | null): string {
  if (!iso) return 'Unscheduled'
  const hasZone = /Z$|[+-]\d\d:?\d\d$/.test(iso)
  return new Intl.DateTimeFormat('en-IN', {
    timeZone: 'Asia/Kolkata',
    weekday: 'short',
    day: 'numeric',
    month: 'short',
    year: 'numeric',
  }).format(new Date(hasZone ? iso : `${iso}Z`))
}

function groupByDay(posts: PostInfo[]): [string, PostInfo[]][] {
  const map = new Map<string, PostInfo[]>()
  for (const post of posts) {
    const key = dayHeading(post.publish_at)
    const bucket = map.get(key)
    if (bucket) bucket.push(post)
    else map.set(key, [post])
  }
  return Array.from(map.entries())
}

export function Schedule() {
  const postsQuery = usePosts()
  const account = useYouTubeAccount()
  const patchPost = usePatchPost()
  const [editingId, setEditingId] = useState<string | null>(null)
  const [newTime, setNewTime] = useState('')

  const connected = Boolean(account.data?.connected)

  function saveNewTime(postId: string) {
    if (!newTime) return
    patchPost.mutate(
      { postId, changes: { publish_at: new Date(newTime).toISOString() } },
      {
        onSuccess: () => {
          setEditingId(null)
          setNewTime('')
        },
      },
    )
  }

  return (
    <>
      <PageHeader
        title="Schedule"
        subtitle="Planned YouTube uploads in Indian time."
      />

      {!account.isPending && !connected ? (
        <Panel className="mb-6 flex flex-wrap items-center justify-between gap-3">
          <p className="text-ink">Connect YouTube in Settings first.</p>
          <Link
            to="/settings"
            className="inline-flex min-h-11 items-center justify-center rounded-control border border-input bg-elevated/60 px-4 font-medium text-ink transition-colors hover:bg-elevated focus-visible:outline-none focus-visible:ring-3 focus-visible:ring-ring/50"
          >
            Open Settings
          </Link>
        </Panel>
      ) : null}

      {patchPost.isError ? (
        <div className="mb-4">
          <ErrorBox message={patchPost.error.message} />
        </div>
      ) : null}

      {postsQuery.isPending ? (
        <div className="flex flex-col gap-4">
          <Skeleton className="h-28 w-full rounded-card" />
          <Skeleton className="h-28 w-full rounded-card" />
        </div>
      ) : postsQuery.isError ? (
        <ErrorBox message={postsQuery.error.message} onRetry={() => void postsQuery.refetch()} />
      ) : postsQuery.data.posts.length === 0 ? (
        <EmptyState
          icon={CalendarDays}
          title="No scheduled posts yet"
          text="Approve a clip inside a project, then click Schedule to plan an upload."
          action={
            <Link
              to="/"
              className="inline-flex min-h-11 items-center justify-center rounded-control border border-input bg-elevated/60 px-4 font-medium text-ink"
            >
              Go to projects
            </Link>
          }
        />
      ) : (
        <div className="flex flex-col gap-6">
          {groupByDay(postsQuery.data.posts).map(([day, items]) => (
            <section key={day} className="flex flex-col gap-3">
              <h2 className="font-heading text-section font-semibold text-ink">{day}</h2>
              {items.map((post) => {
                const chip = postStatus(post.status)
                const canChange = post.status !== 'posted' && post.status !== 'cancelled' && post.status !== 'uploading'
                const isEditing = editingId === post.id
                return (
                  <Panel key={post.id} className="flex flex-col gap-4">
                    <div className="flex flex-wrap items-start gap-4">
                      <img
                        src={`/api/clips/${post.clip_id}/thumbnail`}
                        alt={post.title}
                        className="aspect-[9/16] w-16 shrink-0 rounded-control border border-border bg-black object-cover"
                      />
                      <div className="flex min-w-0 flex-1 flex-col gap-2">
                        <div className="flex flex-wrap items-center gap-2">
                          <StatusChip status={chip.status} label={chip.label} />
                          {post.publish_at ? (
                            <span className="text-small text-ink-muted tabular-nums">
                              {formatDate(post.publish_at)}
                            </span>
                          ) : null}
                        </div>
                        <h3 className="font-heading text-section leading-snug font-semibold break-words text-ink">
                          {post.title}
                        </h3>
                        {post.error ? <ErrorBox message={post.error} /> : null}
                      </div>

                      {canChange ? (
                        <div className="flex flex-wrap gap-2">
                          <ActionButton
                            tone="secondary"
                            onClick={() => {
                              setEditingId(isEditing ? null : post.id)
                              setNewTime('')
                            }}
                          >
                            {isEditing ? 'Close' : 'Change time'}
                          </ActionButton>
                          <ActionButton
                            tone="danger"
                            busy={patchPost.isPending}
                            onClick={() =>
                              patchPost.mutate({
                                postId: post.id,
                                changes: { status: 'cancelled' },
                              })
                            }
                          >
                            Cancel
                          </ActionButton>
                        </div>
                      ) : null}
                    </div>

                    {isEditing ? (
                      <div className="flex flex-wrap items-end gap-3 rounded-control bg-elevated/60 p-3">
                        <div className="flex min-w-0 flex-1 flex-col gap-2">
                          <Label htmlFor={`reschedule-${post.id}`}>New publish time</Label>
                          <Input
                            id={`reschedule-${post.id}`}
                            type="datetime-local"
                            className="h-11"
                            value={newTime}
                            onChange={(e) => setNewTime(e.target.value)}
                          />
                        </div>
                        <ActionButton
                          disabled={!newTime}
                          busy={patchPost.isPending}
                          onClick={() => saveNewTime(post.id)}
                        >
                          Save time
                        </ActionButton>
                      </div>
                    ) : null}
                  </Panel>
                )
              })}
            </section>
          ))}
        </div>
      )}
    </>
  )
}
