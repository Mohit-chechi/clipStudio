import { useState } from 'react'
import { CalendarDays, Download } from 'lucide-react'
import { Link } from 'react-router'
import { downloadZip } from '@/api/studio'
import { ActionButton } from '@/components/common/ActionButton'
import { ErrorBox } from '@/components/common/ErrorBox'
import { Panel } from '@/components/common/Panel'

interface ExportBarProps {
  videoId: string
  approvedCount: number
}

export function ExportBar({ videoId, approvedCount }: ExportBarProps) {
  const [downloading, setDownloading] = useState(false)
  const [error, setError] = useState<string | null>(null)

  if (approvedCount <= 0) return null

  async function handleDownload() {
    setError(null)
    setDownloading(true)
    try {
      await downloadZip(videoId)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not make the ZIP file.')
    } finally {
      setDownloading(false)
    }
  }

  return (
    <div className="fixed inset-x-0 bottom-16 z-30 px-4 md:bottom-4 md:left-(--ss-sidebar-width)">
      <div className="mx-auto flex w-full max-w-(--ss-content-max) flex-col gap-2">
        {error ? <ErrorBox message={error} /> : null}
        <Panel className="flex flex-wrap items-center justify-between gap-3 py-3">
          <p className="font-medium text-ink">
            {approvedCount === 1 ? '1 clip approved' : `${approvedCount} clips approved`}
          </p>
          <div className="flex flex-wrap gap-2">
            <Link
              to="/schedule"
              className="inline-flex min-h-11 items-center justify-center gap-2 rounded-control border border-input bg-elevated/60 px-4 font-medium text-ink transition-colors hover:bg-elevated focus-visible:outline-none focus-visible:ring-3 focus-visible:ring-ring/50"
            >
              <CalendarDays className="size-4" aria-hidden />
              Schedule
            </Link>
            <ActionButton busy={downloading} onClick={() => void handleDownload()}>
              <Download className="size-4" aria-hidden />
              Download ZIP
            </ActionButton>
          </div>
        </Panel>
      </div>
    </div>
  )
}
