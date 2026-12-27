import { ArrowLeft } from 'lucide-react'
import { Link } from 'react-router'
import { PageHeader } from '@/components/common/PageHeader'
import { Panel } from '@/components/common/Panel'

export function Privacy() {
  return (
    <div className="flex max-w-[720px] flex-col gap-6">
      <PageHeader
        title="Privacy and data"
        subtitle="How ClipStudio stores and uses your videos."
        action={
          <Link
            to="/settings"
            className="inline-flex min-h-11 items-center gap-2 rounded-control border border-input bg-elevated/60 px-4 font-medium text-ink transition-colors hover:bg-elevated focus-visible:outline-none focus-visible:ring-3 focus-visible:ring-ring/50"
          >
            <ArrowLeft className="size-4" aria-hidden />
            Back to settings
          </Link>
        }
      />

      <Panel className="flex flex-col gap-2">
        <h2 className="font-heading text-section font-semibold text-ink">
          What stays on this laptop
        </h2>
        <p className="leading-relaxed text-ink-muted">
          Your uploaded videos, transcripts, rendered clips, subtitles, thumbnails, database, and backups stay on this laptop inside the local data folder. Transcription and video editing run locally.
        </p>
      </Panel>

      <Panel className="flex flex-col gap-2">
        <h2 className="font-heading text-section font-semibold text-ink">
          What goes to Google
        </h2>
        <p className="leading-relaxed text-ink-muted">
          Only the transcript text is sent to Google Gemini to pick clip moments. On Gemini’s free tier, Google may use submitted text to improve its models, so use only non-private videos. A video file is sent to YouTube only when you explicitly schedule or publish a clip.
        </p>
      </Panel>

      <Panel className="flex flex-col gap-2">
        <h2 className="font-heading text-section font-semibold text-ink">
          How to delete your data
        </h2>
        <p className="leading-relaxed text-ink-muted">
          Open Home and delete any project using its trash button. Deleting a project removes its database entries, clips, subtitles, thumbnails, and video files from this laptop.
        </p>
      </Panel>
    </div>
  )
}
