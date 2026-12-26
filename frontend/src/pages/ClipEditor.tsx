import { Hammer } from 'lucide-react'
import { EmptyState } from '@/components/common/EmptyState'
import { PageHeader } from '@/components/common/PageHeader'

export function ClipEditor() {
  return (
    <>
      <PageHeader title="Edit clip" />
      <EmptyState icon={Hammer} title="Not built yet" text="This page edits one clip. See chunk F5 in BUILD_PLAN.md." />
    </>
  )
}
