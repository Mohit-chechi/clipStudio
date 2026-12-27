import { useState, type FormEvent } from 'react'
import { useQueryClient } from '@tanstack/react-query'
import { ShieldCheck } from 'lucide-react'
import { Link, useNavigate, useSearchParams } from 'react-router'
import {
  useBrandKit,
  useChangePassword,
  useCleanupSource,
  useConnectYouTube,
  useCustomWords,
  useDeleteBrandLogo,
  useDisconnectYouTube,
  useLogout,
  useStorage,
  useUpdateBrandColor,
  useUpdateCustomWords,
  useUploadBrandLogo,
  useYouTubeAccount,
  type StorageProjectInfo,
} from '@/api/studio'
import { ActionButton } from '@/components/common/ActionButton'
import { ConfirmDialog } from '@/components/common/ConfirmDialog'
import { ErrorBox } from '@/components/common/ErrorBox'
import { PageHeader } from '@/components/common/PageHeader'
import { Panel } from '@/components/common/Panel'
import { showToast } from '@/components/common/Toast'
import { formatFileSize } from '@/hooks/useCreateProject'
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
  const ytStatus = searchParams.get('youtube')
  const justConnected = ytStatus === 'connected'
  const justCancelled = ytStatus === 'cancelled'

  const changePassword = useChangePassword()
  const [currentPassword, setCurrentPassword] = useState('')
  const [newPassword, setNewPassword] = useState('')
  const [passwordSaved, setPasswordSaved] = useState<string | null>(null)

  const ytAccount = useYouTubeAccount()
  const connectYt = useConnectYouTube()
  const disconnectYt = useDisconnectYouTube()
  const [confirmDisconnect, setConfirmDisconnect] = useState(false)

  const brand = useBrandKit()
  const saveBrandColor = useUpdateBrandColor()
  const uploadLogo = useUploadBrandLogo()
  const deleteLogo = useDeleteBrandLogo()
  const customWordsQuery = useCustomWords()
  const saveCustomWords = useUpdateCustomWords()
  const storage = useStorage()
  const cleanupSource = useCleanupSource()
  const [cleanupTarget, setCleanupTarget] = useState<StorageProjectInfo | null>(null)
  const [wordsDraft, setWordsDraft] = useState('')
  const [wordsSynced, setWordsSynced] = useState(false)
  if (!wordsSynced && customWordsQuery.data) {
    setWordsDraft(customWordsQuery.data.custom_words)
    setWordsSynced(true)
  }
  const wordCount = wordsDraft
    .split(',')
    .map((s) => s.trim())
    .filter(Boolean).length
  const [brandColorDraft, setBrandColorDraft] = useState('')
  const [brandColorSynced, setBrandColorSynced] = useState(false)
  const [logoVersion, setLogoVersion] = useState(1)
  if (!brandColorSynced && brand.data) {
    setBrandColorDraft(brand.data.brand_color)
    setBrandColorSynced(true)
  }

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
      {justCancelled ? (
        <Panel className="border-coral/40 bg-coral/10">
          <p className="font-medium text-coral">
            YouTube connection was cancelled. Nothing was changed.
          </p>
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

      <Panel className="flex flex-col gap-4">
        <h2 className="font-heading text-section font-semibold text-ink">Brand kit</h2>
        {brand.isPending ? (
          <Skeleton className="h-20 w-full rounded-control" />
        ) : brand.isError ? (
          <ErrorBox message={brand.error.message} onRetry={() => void brand.refetch()} />
        ) : (
          <div className="flex flex-col gap-5">
            <div className="flex flex-wrap items-center gap-4">
              {brand.data.has_logo ? (
                <img
                  key={logoVersion}
                  src={`/api/brand/logo?v=${logoVersion}`}
                  alt="Brand logo"
                  className="size-16 rounded-control border border-border bg-black object-contain p-1"
                />
              ) : null}
              <label className="inline-flex min-h-11 cursor-pointer items-center justify-center rounded-control border border-input bg-elevated/60 px-4 font-medium text-ink transition-colors hover:bg-elevated has-focus-visible:ring-3 has-focus-visible:ring-ring/50">
                <input
                  type="file"
                  accept="image/png"
                  className="sr-only"
                  onChange={(e) => {
                    const picked = e.target.files?.[0]
                    if (!picked) return
                    uploadLogo.mutate(picked, {
                      onSuccess: () => setLogoVersion((v) => v + 1),
                    })
                    e.target.value = ''
                  }}
                />
                {uploadLogo.isPending ? 'Uploading logo' : 'Upload PNG logo'}
              </label>
              {brand.data.has_logo ? (
                <ActionButton
                  tone="danger"
                  busy={deleteLogo.isPending}
                  onClick={() => deleteLogo.mutate()}
                >
                  Remove logo
                </ActionButton>
              ) : null}
            </div>
            <p className="text-small text-ink-muted">
              Optional PNG logo (max 2 MB) placed in the top-right corner of rendered clips.
            </p>
            {uploadLogo.isError ? <ErrorBox message={uploadLogo.error.message} /> : null}
            {deleteLogo.isError ? <ErrorBox message={deleteLogo.error.message} /> : null}

            <div className="flex flex-wrap items-end gap-3">
              <div className="flex min-w-0 flex-1 flex-col gap-2">
                <Label htmlFor="brand-color">Caption highlight colour (optional, e.g. #FFD60A)</Label>
                <Input
                  id="brand-color"
                  className="h-11"
                  maxLength={7}
                  placeholder="#FFD60A"
                  value={brandColorDraft}
                  onChange={(e) => setBrandColorDraft(e.target.value)}
                />
              </div>
              <ActionButton
                tone="secondary"
                busy={saveBrandColor.isPending}
                onClick={() => saveBrandColor.mutate(brandColorDraft.trim())}
              >
                Save colour
              </ActionButton>
              {brand.data.brand_color ? (
                <ActionButton
                  tone="secondary"
                  busy={saveBrandColor.isPending}
                  onClick={() =>
                    saveBrandColor.mutate('', {
                      onSuccess: () => setBrandColorDraft(''),
                    })
                  }
                >
                  Reset
                </ActionButton>
              ) : null}
            </div>
            {saveBrandColor.isError ? <ErrorBox message={saveBrandColor.error.message} /> : null}
            {saveBrandColor.isSuccess ? <p className="text-small text-lime">Brand colour saved.</p> : null}
          </div>
        )}
      </Panel>

      <Panel className="flex flex-col gap-4">
        <h2 className="font-heading text-section font-semibold text-ink">My words</h2>
        {customWordsQuery.isPending ? (
          <Skeleton className="h-16 w-full rounded-control" />
        ) : customWordsQuery.isError ? (
          <ErrorBox
            message={customWordsQuery.error.message}
            onRetry={() => void customWordsQuery.refetch()}
          />
        ) : (
          <div className="flex flex-col gap-3">
            <div className="flex items-center justify-between gap-2">
              <Label htmlFor="custom-words-input">Names and special words</Label>
              <span className="text-small text-ink-muted tabular-nums">{wordCount}/50</span>
            </div>
            <textarea
              id="custom-words-input"
              rows={2}
              maxLength={1000}
              placeholder="Chitkara, Raj Shamani, DSA"
              value={wordsDraft}
              onChange={(e) => setWordsDraft(e.target.value)}
              className="w-full rounded-control border border-input bg-transparent px-3 py-2.5 text-body leading-relaxed text-ink placeholder:text-ink-muted focus-visible:border-ring focus-visible:outline-none focus-visible:ring-3 focus-visible:ring-ring/50"
            />
            <p className="text-small text-ink-muted">
              Separate with commas. Used for new videos and the “Fix spellings” button.
            </p>
            {saveCustomWords.isError ? (
              <ErrorBox message={saveCustomWords.error.message} />
            ) : null}
            {saveCustomWords.isSuccess ? (
              <p className="text-small text-lime">Word list saved.</p>
            ) : null}
            <div>
              <ActionButton
                tone="secondary"
                busy={saveCustomWords.isPending}
                onClick={() =>
                  saveCustomWords.mutate(wordsDraft, {
                    onSuccess: (data) => setWordsDraft(data.custom_words),
                  })
                }
              >
                Save my words
              </ActionButton>
            </div>
          </div>
        )}
      </Panel>

      <Panel className="flex flex-col gap-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="font-heading text-section font-semibold text-ink">Storage</h2>
          {storage.data ? (
            <span className="text-small text-ink-muted tabular-nums">
              {formatFileSize(storage.data.total_bytes)} used
            </span>
          ) : null}
        </div>
        {storage.isPending ? (
          <Skeleton className="h-24 w-full rounded-control" />
        ) : storage.isError ? (
          <ErrorBox message={storage.error.message} onRetry={() => void storage.refetch()} />
        ) : storage.data.projects.length === 0 ? (
          <p className="text-small text-ink-muted">No project files stored yet.</p>
        ) : (
          <div className="flex flex-col gap-2">
            {storage.data.projects.map((p) => (
              <div
                key={p.video_id}
                className="flex flex-wrap items-center justify-between gap-3 rounded-control border border-border bg-elevated/40 px-3.5 py-2.5"
              >
                <div className="min-w-0 flex-1">
                  <p className="truncate text-small font-medium text-ink">{p.title}</p>
                  <p className="text-xs text-ink-muted tabular-nums">
                    Total: {formatFileSize(p.total_bytes)}
                    {p.source_bytes > 0
                      ? ` (${formatFileSize(p.source_bytes)} original file)`
                      : ' (original file cleared)'}
                  </p>
                </div>
                {p.source_bytes > 0 && p.status !== 'working' && p.status !== 'waiting' ? (
                  <ActionButton
                    tone="secondary"
                    onClick={() => setCleanupTarget(p)}
                  >
                    Free space
                  </ActionButton>
                ) : null}
              </div>
            ))}
            <p className="text-small text-ink-muted">
              Free space deletes only the original uploaded/downloaded video. Your clips stay intact.
            </p>
          </div>
        )}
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

      <Panel className="flex flex-col gap-4">
        <h2 className="font-heading text-section font-semibold text-ink">My words</h2>
        {customWordsQuery.isPending ? (
          <Skeleton className="h-16 w-full rounded-control" />
        ) : customWordsQuery.isError ? (
          <ErrorBox
            message={customWordsQuery.error.message}
            onRetry={() => void customWordsQuery.refetch()}
          />
        ) : (
          <div className="flex flex-col gap-3">
            <div className="flex items-center justify-between gap-2">
              <Label htmlFor="custom-words-input">Names and special words</Label>
              <span className="text-small text-ink-muted tabular-nums">{wordCount}/50</span>
            </div>
            <textarea
              id="custom-words-input"
              rows={2}
              maxLength={1000}
              placeholder="Chitkara, Raj Shamani, DSA"
              value={wordsDraft}
              onChange={(e) => setWordsDraft(e.target.value)}
              className="w-full rounded-control border border-input bg-transparent px-3 py-2.5 text-body leading-relaxed text-ink placeholder:text-ink-muted focus-visible:border-ring focus-visible:outline-none focus-visible:ring-3 focus-visible:ring-ring/50"
            />
            <p className="text-small text-ink-muted">
              Separate with commas. Used for new videos and the “Fix spellings” button.
            </p>
            {saveCustomWords.isError ? (
              <ErrorBox message={saveCustomWords.error.message} />
            ) : null}
            {saveCustomWords.isSuccess ? (
              <p className="text-small text-lime">Word list saved.</p>
            ) : null}
            <div>
              <ActionButton
                tone="secondary"
                busy={saveCustomWords.isPending}
                onClick={() =>
                  saveCustomWords.mutate(wordsDraft, {
                    onSuccess: (data) => setWordsDraft(data.custom_words),
                  })
                }
              >
                Save my words
              </ActionButton>
            </div>
          </div>
        )}
      </Panel>

      <Panel className="flex flex-col gap-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="font-heading text-section font-semibold text-ink">Storage</h2>
          {storage.data ? (
            <span className="text-small text-ink-muted tabular-nums">
              {formatFileSize(storage.data.total_bytes)} used
            </span>
          ) : null}
        </div>
        {storage.isPending ? (
          <Skeleton className="h-24 w-full rounded-control" />
        ) : storage.isError ? (
          <ErrorBox message={storage.error.message} onRetry={() => void storage.refetch()} />
        ) : storage.data.projects.length === 0 ? (
          <p className="text-small text-ink-muted">No project files stored yet.</p>
        ) : (
          <div className="flex flex-col gap-2">
            {storage.data.projects.map((p) => (
              <div
                key={p.video_id}
                className="flex flex-wrap items-center justify-between gap-3 rounded-control border border-border bg-elevated/40 px-3.5 py-2.5"
              >
                <div className="min-w-0 flex-1">
                  <p className="truncate text-small font-medium text-ink">{p.title}</p>
                  <p className="text-xs text-ink-muted tabular-nums">
                    Total: {formatFileSize(p.total_bytes)}
                    {p.source_bytes > 0
                      ? ` (${formatFileSize(p.source_bytes)} original file)`
                      : ' (original file cleared)'}
                  </p>
                </div>
                {p.source_bytes > 0 && p.status !== 'working' && p.status !== 'waiting' ? (
                  <ActionButton
                    tone="secondary"
                    onClick={() => setCleanupTarget(p)}
                  >
                    Free space
                  </ActionButton>
                ) : null}
              </div>
            ))}
            <p className="text-small text-ink-muted">
              Free space deletes only the original uploaded/downloaded video. Your clips stay intact.
            </p>
          </div>
        )}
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

      <ConfirmDialog
        open={cleanupTarget !== null}
        title="Free space?"
        description={
          cleanupTarget
            ? `Delete only the original source video for “${cleanupTarget.title}” (${formatFileSize(cleanupTarget.source_bytes)}). Your finished clips stay intact.`
            : ''
        }
        confirmLabel="Free space"
        busy={cleanupSource.isPending}
        error={cleanupSource.isError ? cleanupSource.error.message : null}
        onCancel={() => setCleanupTarget(null)}
        onConfirm={() => {
          if (!cleanupTarget) return
          cleanupSource.mutate(cleanupTarget.video_id, {
            onSuccess: (res) => {
              showToast(`Freed ${formatFileSize(res.freed_bytes)}`)
              setCleanupTarget(null)
            },
          })
        }}
      />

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
