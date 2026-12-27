import { ActionButton } from '@/components/common/ActionButton'
import { ErrorBox } from '@/components/common/ErrorBox'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'

interface ConfirmDialogProps {
  open: boolean
  title: string
  description: string
  confirmLabel: string
  cancelLabel?: string
  busy?: boolean
  error?: string | null
  onCancel: () => void
  onConfirm: () => void
}

export function ConfirmDialog({
  open,
  title,
  description,
  confirmLabel,
  cancelLabel = 'Cancel',
  busy = false,
  error = null,
  onCancel,
  onConfirm,
}: ConfirmDialogProps) {
  return (
    <Dialog
      open={open}
      onOpenChange={(next) => {
        if (!next && !busy) onCancel()
      }}
    >
      <DialogContent className="border-border bg-elevated text-ink sm:max-w-md">
        <DialogHeader>
          <DialogTitle className="font-heading text-section text-ink">{title}</DialogTitle>
          <DialogDescription className="text-body text-ink-muted">{description}</DialogDescription>
        </DialogHeader>
        {error ? <ErrorBox message={error} /> : null}
        <DialogFooter className="border-border bg-surface/60">
          <ActionButton tone="secondary" disabled={busy} onClick={onCancel}>
            {cancelLabel}
          </ActionButton>
          <ActionButton tone="danger" busy={busy} onClick={onConfirm}>
            {confirmLabel}
          </ActionButton>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
