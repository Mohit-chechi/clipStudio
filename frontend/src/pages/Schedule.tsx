import { Hammer } from 'lucide-react'
import { EmptyState } from '@/components/common/EmptyState'
import { PageHeader } from '@/components/common/PageHeader'

export function Schedule() {
  return (
    <>
      <PageHeader title="Schedule" />
      <EmptyState icon={Hammer} title="Not built yet" text="This page shows planned uploads. See chunk F8 in BUILD_PLAN.md." />
    </>
  )
}
