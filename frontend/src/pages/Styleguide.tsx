import { useEffect, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { AnimatePresence, motion } from 'motion/react'
import {
  AlertTriangle,
  Calendar,
  CheckCircle2,
  Film,
  FolderOpen,
  Palette,
  Plus,
  RefreshCw,
  Scissors,
  Settings,
  Trash2,
} from 'lucide-react'
import { ScoreRing } from '@/components/clip/ScoreRing'
import { StatusChip } from '@/components/clip/StatusChip'
import { ActionButton } from '@/components/common/ActionButton'
import { ConfirmDialog } from '@/components/common/ConfirmDialog'
import { PhoneFrame } from '@/components/common/PhoneFrame'
import { ScoreBar } from '@/components/common/ScoreBar'
import { Stat } from '@/components/common/Stat'
import { Toast } from '@/components/common/Toast'
import { ToggleRow } from '@/components/common/ToggleRow'
import { Button } from '@/components/ui/button'
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from '@/components/ui/card'
import {
  Dialog,
  DialogClose,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
  DialogTrigger,
} from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import {
  Progress,
  ProgressIndicator,
  ProgressLabel,
  ProgressTrack,
  ProgressValue,
} from '@/components/ui/progress'
import { Skeleton } from '@/components/ui/skeleton'

interface HealthResponse {
  status: string
}

async function fetchHealth(): Promise<HealthResponse> {
  const res = await fetch('/api/health')
  if (!res.ok) {
    throw new Error('health_check_failed')
  }
  return res.json() as Promise<HealthResponse>
}

const cardMotion = {
  initial: { opacity: 0, y: 8 },
  animate: { opacity: 1, y: 0 },
  transition: { duration: 0.2, ease: [0.16, 1, 0.3, 1] as const },
}

const NAV_ITEMS = [
  { label: 'Projects', icon: FolderOpen, active: false },
  { label: 'New', icon: Plus, active: false },
  { label: 'Calendar', icon: Calendar, active: false },
  { label: 'Settings', icon: Settings, active: false },
  { label: 'Styleguide', icon: Palette, active: true },
]

const SWATCHES = [
  { name: 'Canvas', role: 'Page background', swatchClass: 'bg-canvas' },
  { name: 'Surface', role: 'Cards & sidebar', swatchClass: 'bg-surface' },
  { name: 'Elevated', role: 'Dialogs & hover', swatchClass: 'bg-elevated' },
  { name: 'Primary', role: 'Main action button', swatchClass: 'bg-primary' },
  { name: 'Violet', role: 'Selected & highlights', swatchClass: 'bg-violet' },
  { name: 'Cyan', role: 'Progress & focus', swatchClass: 'bg-cyan' },
  { name: 'Lime', role: 'Success & approved', swatchClass: 'bg-lime' },
  { name: 'Coral', role: 'Errors & delete', swatchClass: 'bg-coral' },
]

export function Styleguide() {
  const [deleteDialogOpen, setDeleteDialogOpen] = useState(false)
  const [confirmOpen, setConfirmOpen] = useState(false)
  const [demoToggle, setDemoToggle] = useState(true)
  const [toastMessage, setToastMessage] = useState<string | null>(null)
  const [sampleTitle, setSampleTitle] = useState('How I stayed consistent for 30 days')

  const health = useQuery({
    queryKey: ['health'],
    queryFn: fetchHealth,
    retry: false,
  })

  useEffect(() => {
    if (!toastMessage) return
    const timer = window.setTimeout(() => setToastMessage(null), 3000)
    return () => window.clearTimeout(timer)
  }, [toastMessage])

  const showToast = (msg: string) => setToastMessage(msg)

  return (
    <div className="min-h-svh bg-canvas text-ink md:flex">
      {/* Desktop sidebar (232px) */}
      <aside className="hidden w-[232px] shrink-0 flex-col border-r border-border bg-surface p-4 md:flex">
        <div className="mb-8 flex items-center gap-2.5 px-2">
          <div className="flex size-9 items-center justify-center rounded-control bg-primary text-primary-foreground">
            <Scissors className="size-4" aria-hidden="true" />
          </div>
          <div>
            <p className="font-heading text-body font-semibold leading-tight text-ink">
              ClipStudio
            </p>
            <p className="text-small text-ink-muted">Signal Studio</p>
          </div>
        </div>

        <nav className="flex flex-col gap-1" aria-label="Main navigation">
          {NAV_ITEMS.map(({ label, icon: Icon, active }) => (
            <button
              key={label}
              type="button"
              className={`flex min-h-11 items-center gap-3 rounded-control px-3 text-left text-small font-medium transition-colors ${
                active
                  ? 'bg-elevated text-ink ring-1 ring-violet/40'
                  : 'text-ink-muted hover:bg-elevated/70 hover:text-ink'
              }`}
              aria-current={active ? 'page' : undefined}
            >
              <Icon className="size-4 shrink-0" aria-hidden="true" />
              <span>{label}</span>
            </button>
          ))}
        </nav>
      </aside>

      {/* Main content (max 1200px) */}
      <main className="mx-auto flex w-full max-w-[1200px] flex-1 flex-col gap-6 px-4 pt-6 pb-28 sm:px-8 md:pb-12">
        {/* Top bar + API health status */}
        <header className="flex flex-col gap-4 border-b border-border pb-6 sm:flex-row sm:items-center sm:justify-between">
          <div>
            <h1 className="font-heading text-page font-semibold tracking-tight text-ink">
              Signal Studio Styleguide
            </h1>
            <p className="mt-1 text-body text-ink-muted">
              Approve the look, controls, and states before we build the real screens.
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-3">
            {health.isPending && (
              <StatusChip status="working" label="Checking API…" />
            )}
            {health.isSuccess && (
              <StatusChip status="approved" label="API online" />
            )}
            {health.isError && (
              <div className="flex items-center gap-2">
                <StatusChip status="failed" label="API offline" />
                <Button
                  variant="outline"
                  className="min-h-11 rounded-control px-4"
                  onClick={() => health.refetch()}
                >
                  <RefreshCw className="size-4" aria-hidden="true" />
                  Retry
                </Button>
              </div>
            )}
          </div>
        </header>

        {/* Colours */}
        <motion.section {...cardMotion}>
          <Card className="rounded-card border border-border bg-surface p-6 ring-0">
            <CardHeader className="p-0">
              <CardTitle className="font-heading text-section font-semibold">
                Colours
              </CardTitle>
              <CardDescription className="text-small text-ink-muted">
                All shades come from one theme file — no colour codes inside components.
              </CardDescription>
            </CardHeader>
            <CardContent className="grid grid-cols-2 gap-4 p-0 pt-2 sm:grid-cols-4">
              {SWATCHES.map((s) => (
                <div
                  key={s.name}
                  className="flex items-center gap-3 rounded-control border border-border bg-canvas/40 p-3"
                >
                  <div
                    className={`size-10 shrink-0 rounded-control border border-border ${s.swatchClass}`}
                    aria-hidden="true"
                  />
                  <div className="min-w-0">
                    <p className="text-small font-medium text-ink">{s.name}</p>
                    <p className="truncate text-small text-ink-muted">{s.role}</p>
                  </div>
                </div>
              ))}
            </CardContent>
          </Card>
        </motion.section>

        {/* Buttons, Inputs & Typography */}
        <div className="grid gap-6 lg:grid-cols-2">
          <motion.section {...cardMotion} transition={{ ...cardMotion.transition, delay: 0.04 }}>
            <Card className="h-full rounded-card border border-border bg-surface p-6 ring-0">
              <CardHeader className="p-0">
                <CardTitle className="font-heading text-section font-semibold">
                  Buttons & dialog
                </CardTitle>
                <CardDescription className="text-small text-ink-muted">
                  One primary button per screen. Deleting always asks first.
                </CardDescription>
              </CardHeader>
              <CardContent className="flex flex-col gap-5 p-0 pt-2">
                <div className="flex flex-wrap items-center gap-3">
                  <Button
                    className="min-h-11 rounded-control px-5 text-body"
                    onClick={() => showToast('Clip settings saved.')}
                  >
                    Make clips
                  </Button>
                  <Button
                    variant="secondary"
                    className="min-h-11 rounded-control px-4"
                    onClick={() => showToast('Copied link text.')}
                  >
                    Secondary
                  </Button>
                  <Button
                    variant="outline"
                    className="min-h-11 rounded-control px-4"
                  >
                    Outline
                  </Button>
                  <Button
                    variant="ghost"
                    className="min-h-11 rounded-control px-4"
                  >
                    Ghost
                  </Button>
                  <Button
                    variant="outline"
                    size="icon"
                    className="size-11 rounded-control"
                    aria-label="Open project settings"
                    onClick={() => showToast('Settings icon clicked.')}
                  >
                    <Settings className="size-4" aria-hidden="true" />
                  </Button>
                </div>

                <div className="flex flex-wrap items-center gap-3 border-t border-border pt-4">
                  <Dialog
                    open={deleteDialogOpen}
                    onOpenChange={setDeleteDialogOpen}
                  >
                    <DialogTrigger
                      render={
                        <Button
                          variant="destructive"
                          className="min-h-11 rounded-control px-4"
                        />
                      }
                    >
                      <Trash2 className="size-4" aria-hidden="true" />
                      Delete project
                    </DialogTrigger>
                    <DialogContent className="rounded-card border border-border bg-elevated p-6 ring-0 sm:max-w-md">
                      <DialogHeader>
                        <DialogTitle className="font-heading text-section text-ink">
                          Delete this project?
                        </DialogTitle>
                        <DialogDescription className="text-small text-ink-muted">
                          This removes the video, transcript, and all clips. You cannot undo this.
                        </DialogDescription>
                      </DialogHeader>
                      <DialogFooter className="mt-4 border-border bg-transparent">
                        <DialogClose
                          render={
                            <Button
                              variant="outline"
                              className="min-h-11 rounded-control px-4"
                            />
                          }
                        >
                          Cancel
                        </DialogClose>
                        <Button
                          variant="destructive"
                          className="min-h-11 rounded-control px-4"
                          onClick={() => {
                            setDeleteDialogOpen(false)
                            showToast('Demo delete confirmed (nothing deleted).')
                          }}
                        >
                          Delete
                        </Button>
                      </DialogFooter>
                    </DialogContent>
                  </Dialog>
                  <span className="text-small text-ink-muted">
                    Try Tab + Enter to test keyboard focus outlines.
                  </span>
                </div>
              </CardContent>
            </Card>
          </motion.section>

          <motion.section {...cardMotion} transition={{ ...cardMotion.transition, delay: 0.08 }}>
            <Card className="h-full rounded-card border border-border bg-surface p-6 ring-0">
              <CardHeader className="p-0">
                <CardTitle className="font-heading text-section font-semibold">
                  Inputs & type scale
                </CardTitle>
                <CardDescription className="text-small text-ink-muted">
                  Space Grotesk for headings, Inter for everything else.
                </CardDescription>
              </CardHeader>
              <CardContent className="flex flex-col gap-4 p-0 pt-2">
                <div className="flex flex-col gap-2">
                  <Label htmlFor="sample-headline" className="text-small text-ink">
                    Clip headline
                  </Label>
                  <Input
                    id="sample-headline"
                    value={sampleTitle}
                    onChange={(e) => setSampleTitle(e.target.value)}
                    placeholder="Write a short headline"
                    className="min-h-11 rounded-control border-input bg-canvas/50 px-3 text-body text-ink placeholder:text-ink-muted"
                  />
                  <p className="text-small text-ink-muted">
                    {sampleTitle.length} / 45 characters
                  </p>
                </div>

                <div className="flex flex-col gap-1 border-t border-border pt-4">
                  <p className="font-heading text-page font-semibold text-ink">
                    Page title (28 px)
                  </p>
                  <p className="font-heading text-section font-medium text-ink">
                    Section heading (20 px)
                  </p>
                  <p className="text-body text-ink">
                    Body text (16 px) for easy reading.
                  </p>
                  <p className="text-small text-ink-muted">
                    Small muted text (14 px) for hints and counts.
                  </p>
                </div>
              </CardContent>
            </Card>
          </motion.section>
        </div>

        {/* Progress, Score ring & Status chips */}
        <motion.section {...cardMotion} transition={{ ...cardMotion.transition, delay: 0.12 }}>
          <Card className="rounded-card border border-border bg-surface p-6 ring-0">
            <CardHeader className="p-0">
              <CardTitle className="font-heading text-section font-semibold">
                Progress, score & status
              </CardTitle>
              <CardDescription className="text-small text-ink-muted">
                Every status uses an icon and words — never colour alone.
              </CardDescription>
            </CardHeader>
            <CardContent className="grid gap-8 p-0 pt-2 md:grid-cols-3">
              <div className="flex flex-col gap-4">
                <Progress value={60} className="gap-2">
                  <ProgressLabel className="text-small text-ink">
                    Making vertical clips
                  </ProgressLabel>
                  <ProgressValue className="text-small text-cyan" />
                  <ProgressTrack className="h-2 bg-elevated">
                    <ProgressIndicator className="bg-cyan" />
                  </ProgressTrack>
                </Progress>
                <div className="flex flex-col gap-2 text-small">
                  <div className="flex items-center justify-between text-ink-muted">
                    <span>Hook</span>
                    <span className="tabular-nums text-ink">84</span>
                  </div>
                  <div className="h-1.5 w-full overflow-hidden rounded-full bg-elevated">
                    <div className="h-full w-[84%] rounded-full bg-violet" />
                  </div>
                  <div className="flex items-center justify-between text-ink-muted">
                    <span>Pacing</span>
                    <span className="tabular-nums text-ink">76</span>
                  </div>
                  <div className="h-1.5 w-full overflow-hidden rounded-full bg-elevated">
                    <div className="h-full w-[76%] rounded-full bg-cyan" />
                  </div>
                  <div className="flex items-center justify-between text-ink-muted">
                    <span>Engagement</span>
                    <span className="tabular-nums text-ink">71</span>
                  </div>
                  <div className="h-1.5 w-full overflow-hidden rounded-full bg-elevated">
                    <div className="h-full w-[71%] rounded-full bg-lime" />
                  </div>
                </div>
              </div>

              <div className="flex flex-col items-center justify-center gap-2 border-border md:border-x md:px-6">
                <ScoreRing value={78} label="Clip potential" />
                <p className="text-center text-small text-ink-muted">
                  Estimate only, not a promise of views.
                </p>
              </div>

              <div className="flex flex-wrap content-start gap-2.5">
                <StatusChip status="waiting" label="Waiting" />
                <StatusChip status="working" label="Working 60%" />
                <StatusChip status="ready" label="Ready" />
                <StatusChip status="approved" label="Approved" />
                <StatusChip status="rejected" label="Rejected" />
                <StatusChip status="failed" label="Failed" />
              </div>
            </CardContent>
          </Card>
        </motion.section>

        {/* Loading, Empty & Error states */}
        <div className="grid gap-6 md:grid-cols-3">
          <motion.section {...cardMotion} transition={{ ...cardMotion.transition, delay: 0.16 }}>
            <Card className="h-full rounded-card border border-border bg-surface p-6 ring-0">
              <CardHeader className="p-0">
                <CardTitle className="font-heading text-section font-semibold">
                  Loading
                </CardTitle>
              </CardHeader>
              <CardContent className="flex flex-col gap-3 p-0 pt-3">
                <Skeleton className="h-28 w-full rounded-control bg-elevated" />
                <Skeleton className="h-5 w-3/4 rounded-control bg-elevated" />
                <Skeleton className="h-4 w-1/2 rounded-control bg-elevated" />
              </CardContent>
            </Card>
          </motion.section>

          <motion.section {...cardMotion} transition={{ ...cardMotion.transition, delay: 0.2 }}>
            <Card className="h-full rounded-card border border-border bg-surface p-6 ring-0">
              <CardHeader className="p-0">
                <CardTitle className="font-heading text-section font-semibold">
                  Empty
                </CardTitle>
              </CardHeader>
              <CardContent className="flex flex-col items-center gap-3 p-0 pt-6 text-center">
                <div className="flex size-12 items-center justify-center rounded-full bg-elevated text-ink-muted">
                  <Film className="size-6" aria-hidden="true" />
                </div>
                <p className="text-small text-ink-muted">
                  No projects yet. Add a video and get your first clips.
                </p>
                <Button
                  variant="secondary"
                  className="mt-1 min-h-11 rounded-control px-4"
                  onClick={() => showToast('Would open New project.')}
                >
                  New project
                </Button>
              </CardContent>
            </Card>
          </motion.section>

          <motion.section {...cardMotion} transition={{ ...cardMotion.transition, delay: 0.24 }}>
            <Card className="h-full rounded-card border border-coral/35 bg-surface p-6 ring-0">
              <CardHeader className="p-0">
                <CardTitle className="font-heading text-section font-semibold">
                  Error
                </CardTitle>
              </CardHeader>
              <CardContent className="flex flex-col items-center gap-3 p-0 pt-6 text-center">
                <div className="flex size-12 items-center justify-center rounded-full bg-coral/15 text-coral">
                  <AlertTriangle className="size-6" aria-hidden="true" />
                </div>
                <p className="text-small text-ink-muted">
                  Could not load your projects. Check that the server is running and try again.
                </p>
                <Button
                  variant="outline"
                  className="mt-1 min-h-11 rounded-control px-4"
                  onClick={() => showToast('Retried loading projects.')}
                >
                  <RefreshCw className="size-4" aria-hidden="true" />
                  Retry
                </Button>
              </CardContent>
            </Card>
          </motion.section>
        </div>

        {/* Version 2 shared parts showcase (D1) */}
        <motion.section {...cardMotion} className="mt-8 flex flex-col gap-6">
          <h2 className="font-heading text-section font-semibold text-ink">
            Version 2 shared parts
          </h2>
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <Stat label="Projects" value={6} />
            <Stat label="Clips made" value={31} />
            <Stat label="Approved" value={12} tone="lime" />
            <Stat label="Stage token" value="bg-stage" tone="cyan" />
          </div>
          <div className="grid gap-6 lg:grid-cols-[320px_1fr]">
            <div className="flex flex-col items-center rounded-card border border-border bg-stage p-6">
              <PhoneFrame safeBox className="max-w-[200px]">
                <div className="flex h-full items-center justify-center p-4 text-center text-small text-ink-muted">
                  9:16 PhoneFrame with safe box
                </div>
              </PhoneFrame>
            </div>
            <div className="flex flex-col gap-4 rounded-card border border-border bg-surface p-6">
              <ScoreBar label="Hook" value={90} tone="lime" />
              <ScoreBar label="Pacing" value={74} tone="cyan" />
              <ScoreBar label="Engagement" value={88} tone="violet" />
              <ToggleRow
                label="Even loudness"
                hint="Keeps every clip at the same level"
                checked={demoToggle}
                onChange={setDemoToggle}
              />
              <div className="flex flex-wrap items-center gap-3">
                <ActionButton tone="danger" onClick={() => setConfirmOpen(true)}>
                  Delete project
                </ActionButton>
                <Toast message="Saved" />
              </div>
              <ConfirmDialog
                open={confirmOpen}
                title="Delete project?"
                description="This removes the project and its clips from your laptop."
                confirmLabel="Delete project"
                onCancel={() => setConfirmOpen(false)}
                onConfirm={() => {
                  setConfirmOpen(false)
                  showToast('Confirmed dialog action.')
                }}
              />
            </div>
          </div>
        </motion.section>
      </main>

      {/* Phone bottom navigation (< 768px) */}
      <nav
        aria-label="Mobile navigation"
        className="fixed inset-x-0 bottom-0 z-40 grid grid-cols-5 border-t border-border bg-surface px-1 py-1 md:hidden"
      >
        {NAV_ITEMS.map(({ label, icon: Icon, active }) => (
          <button
            key={label}
            type="button"
            aria-label={label}
            aria-current={active ? 'page' : undefined}
            className={`flex min-h-12 flex-col items-center justify-center gap-0.5 rounded-control text-xs font-medium ${
              active ? 'bg-elevated text-ink' : 'text-ink-muted'
            }`}
          >
            <Icon className="size-4" aria-hidden="true" />
            <span>{label}</span>
          </button>
        ))}
      </nav>

      {/* Self-closing corner success toast */}
      <AnimatePresence>
        {toastMessage && (
          <motion.div
            role="status"
            aria-live="polite"
            initial={{ opacity: 0, y: 12 }}
            animate={{ opacity: 1, y: 0 }}
            exit={{ opacity: 0, y: 12 }}
            transition={{ duration: 0.18, ease: [0.16, 1, 0.3, 1] }}
            className="fixed right-4 bottom-20 z-50 flex items-center gap-2 rounded-control border border-lime/40 bg-elevated px-4 py-3 text-small font-medium text-ink md:bottom-6"
          >
            <CheckCircle2 className="size-4 shrink-0 text-lime" aria-hidden="true" />
            <span>{toastMessage}</span>
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  )
}
