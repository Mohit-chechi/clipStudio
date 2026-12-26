import { Hammer } from 'lucide-react'
import { EmptyState } from '@/components/common/EmptyState'
import { PageHeader } from '@/components/common/PageHeader'

export function Project() {
  return (
    <>
      <PageHeader title="Project" />
      <EmptyState icon={Hammer} title="Not built yet" text="This page shows progress and clips. See chunks F3 and F4 in BUILD_PLAN.md." />
    </>
  )
}
