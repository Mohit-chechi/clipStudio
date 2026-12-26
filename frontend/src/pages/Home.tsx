import { Hammer } from 'lucide-react'
import { EmptyState } from '@/components/common/EmptyState'
import { PageHeader } from '@/components/common/PageHeader'

export function Home() {
  return (
    <>
      <PageHeader title="Your projects" />
      <EmptyState icon={Hammer} title="Not built yet" text="This page lists your videos. See chunk F1 in BUILD_PLAN.md." />
    </>
  )
}
