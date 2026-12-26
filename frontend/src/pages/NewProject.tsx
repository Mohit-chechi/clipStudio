import { Hammer } from 'lucide-react'
import { EmptyState } from '@/components/common/EmptyState'
import { PageHeader } from '@/components/common/PageHeader'

export function NewProject() {
  return (
    <>
      <PageHeader title="New project" />
      <EmptyState icon={Hammer} title="Not built yet" text="This page takes a video file or a link. See chunk F2 in BUILD_PLAN.md." />
    </>
  )
}
