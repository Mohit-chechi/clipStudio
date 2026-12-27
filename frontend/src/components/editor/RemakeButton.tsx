import { useEffect, useState } from 'react'
import { useQueryClient } from '@tanstack/react-query'
import type { ClipInfo } from '@/api/client'
import { useJob, useRenderClip } from '@/api/studio'
import { ActionButton } from '@/components/common/ActionButton'
import { ErrorBox } from '@/components/common/ErrorBox'

export function RemakeButton({ videoId, clip }: { videoId: string; clip: ClipInfo }) {
  const queryClient = useQueryClient()
  const render = useRenderClip()
  const [jobId, setJobId] = useState<string | null>(null)
  const job = useJob(jobId)
  const state = job.data?.job.status
  const busy = render.isPending || (jobId !== null && state !== 'done' && state !== 'failed')

  useEffect(() => {
    if (state === 'done') void queryClient.invalidateQueries({ queryKey: ['clips', videoId] })
  }, [state, queryClient, videoId])

  return (
    <div className="flex flex-col gap-3">
      <ActionButton
        busy={busy}
        onClick={() => render.mutate(clip.id, { onSuccess: (data) => setJobId(data.job.id) })}
      >
        {busy ? 'Making the clip again' : 'Apply changes to video'}
      </ActionButton>
      {state === 'failed' ? (
        <ErrorBox message={job.data?.job.error ?? 'Could not make the clip.'} />
      ) : null}
      {render.isError ? <ErrorBox message={render.error.message} /> : null}
    </div>
  )
}
