import { useState, type FormEvent } from 'react'
import { useQueryClient } from '@tanstack/react-query'
import { ShieldCheck } from 'lucide-react'
import { Link, useNavigate, useSearchParams } from 'react-router'
import {
  useChangePassword,
  useConnectYouTube,
  useDisconnectYouTube,
  useLogout,
  useYouTubeAccount,
} from '@/api/studio'
import { ActionButton } from '@/components/common/ActionButton'
import { ErrorBox } from '@/components/common/ErrorBox'
import { PageHeader } from '@/components/common/PageHeader'
import { Panel } from '@/components/common/Panel'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Skeleton } from '@/components/ui/skeleton'

export function Settings() {
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const [searchParams] = useSearchParams()
  const justConnected = searchParams.get('youtube') === 'connected'

  const changePassword = useChangePassword()
  const [currentPassword, setCurrentPassword] = useState('')
  const [newPassword, setNewPassword] = useState('')
  const [passwordSaved, setPasswordSaved] = useState<string | null>(null)

  const ytAccount = useYouTubeAccount()
  const connectYt = useConnectYouTube()
  const disconnectYt = useDisconnectYouTube()
  const [confirmDisconnect, setConfirmDisconnect] = useState(false)

  const logout = useLogout()

  function handlePasswordSubmit(event: FormEvent) {
    event.preventDefault()
    setPasswordSaved(null)
    changePassword.mutate(
      { current_password: currentPassword, new_password: newPassword },
      {
        onSuccess: (data) => {
          setCurrentPassword('')
          setNewPassword('')
          setPasswordSaved(data.message ?? 'Password updated.')
        },
      },
    )
  }

  function handleConnect() {
    connectYt.mutate(undefined, {
      onSuccess: (data) => {
        window.location.assign(data.auth_url)
      },
    })
  }

  function handleDisconnect() {
    disconnectYt.mutate(undefined, {
      onSuccess: () => setConfirmDisconnect(false),
    })
  }

  function handleLogout() {
    logout.mutate(undefined, {
      onSuccess: () => {
        queryClient.clear()
        void navigate('/login', { replace: true })
      },
    })
  }

  return (
    <div className="flex max-w-[720px] flex-col gap-6">
      <PageHeader
        title="Settings"
        subtitle="Manage your password, YouTube connection, and session."
      />

      {justConnected ? (
        <Panel className="border-lime/50 bg-lime/10">
          <p className="font-medium text-lime">YouTube is connected.</p>
        </Panel>
      ) : null}

      <Panel className="flex flex-col gap-4">
        <h2 className="font-heading text-section font-semibold text-ink">Password</h2>
        <form onSubmit={handlePasswordSubmit} className="flex flex-col gap-4">
          <div className="flex flex-col gap-2">
            <Label htmlFor="current-password">Current password</Label>
            <Input
              id="current-password"
              type="password"
              className="h-11"
              autoComplete="current-password"
              required
              value={currentPassword}
              onChange={(e) => setCurrentPassword(e.target.value)}
            />
          </div>
          <div className="flex flex-col gap-2">
            <Label htmlFor="new-password">New password</Label>
            <Input
              id="new-password"
              type="password"
              className="h-11"
              autoComplete="new-password"
              minLength={8}
              required
              value={newPassword}
              onChange={(e) => setNewPassword(e.target.value)}
            />
          </div>
          {changePassword.isError ? <ErrorBox message={changePassword.error.message} /> : null}
          {passwordSaved ? <p className="text-small text-lime">{passwordSaved}</p> : null}
          <div>
            <ActionButton type="submit" busy={changePassword.isPending}>
              Update password
            </ActionButton>
          </div>
        </form>
      </Panel>

      <Panel className="flex flex-col gap-4">
        <h2 className="font-heading text-section font-semibold text-ink">YouTube</h2>
        {ytAccount.isPending ? (
          <Skeleton className="h-16 w-full rounded-control" />
        ) : ytAccount.isError ? (
          <ErrorBox message={ytAccount.error.message} onRetry={() => void ytAccount.refetch()} />
        ) : ytAccount.data.connected ? (
          <div className="flex flex-col gap-4">
            <p className="text-ink">
              Connected channel:{' '}
              <strong className="font-semibold">
                {ytAccount.data.channel_name ?? 'YouTube channel'}
              </strong>
            </p>
            {ytAccount.data.needs_reconnect ? (
              <div className="flex flex-wrap gap-3">
                <ActionButton busy={connectYt.isPending} onClick={handleConnect}>
                  Connect again
                </ActionButton>
              </div>
            ) : null}
            <div>
              <ActionButton tone="danger" onClick={() => setConfirmDisconnect(true)}>
                Disconnect YouTube
              </ActionButton>
            </div>
          </div>
        ) : (
          <div className="flex flex-col gap-3">
            <p className="text-ink-muted">
              Connect a YouTube channel to schedule clips automatically.
            </p>
            <div>
              <ActionButton tone="secondary" busy={connectYt.isPending} onClick={handleConnect}>
                Connect YouTube
              </ActionButton>
            </div>
          </div>
        )}
        {connectYt.isError ? <ErrorBox message={connectYt.error.message} /> : null}
        {disconnectYt.isError ? <ErrorBox message={disconnectYt.error.message} /> : null}
      </Panel>

      <Panel className="flex flex-wrap items-center justify-between gap-4">
        <div className="flex items-center gap-3">
          <ShieldCheck className="size-5 shrink-0 text-cyan" aria-hidden />
          <div>
            <h2 className="font-heading text-section font-semibold text-ink">Privacy</h2>
            <p className="text-small text-ink-muted">
              See what stays on this laptop and what goes to Google.
            </p>
          </div>
        </div>
        <Link
          to="/privacy"
          className="inline-flex min-h-11 items-center justify-center rounded-control border border-input bg-elevated/60 px-4 font-medium text-ink transition-colors hover:bg-elevated focus-visible:outline-none focus-visible:ring-3 focus-visible:ring-ring/50"
        >
          Read privacy info
        </Link>
      </Panel>

      <Panel className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h2 className="font-heading text-section font-semibold text-ink">Sign out</h2>
          <p className="text-small text-ink-muted">Close your session on this browser.</p>
        </div>
        <ActionButton tone="secondary" busy={logout.isPending} onClick={handleLogout}>
          Sign out
        </ActionButton>
      </Panel>

      <Dialog
        open={confirmDisconnect}
        onOpenChange={(open) => {
          if (!open && !disconnectYt.isPending) setConfirmDisconnect(false)
        }}
      >
        <DialogContent className="border-border bg-elevated text-ink sm:max-w-md">
          <DialogHeader>
            <DialogTitle className="font-heading text-section text-ink">
              Disconnect YouTube?
            </DialogTitle>
            <DialogDescription className="text-body text-ink-muted">
              Stored YouTube tokens will be removed from this laptop. Already scheduled videos on YouTube stay untouched.
            </DialogDescription>
          </DialogHeader>
          <DialogFooter className="border-border bg-surface/60">
            <ActionButton
              tone="secondary"
              disabled={disconnectYt.isPending}
              onClick={() => setConfirmDisconnect(false)}
            >
              Cancel
            </ActionButton>
            <ActionButton
              tone="danger"
              busy={disconnectYt.isPending}
              onClick={handleDisconnect}
            >
              Disconnect
            </ActionButton>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  )
}
