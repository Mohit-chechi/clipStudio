import { Hammer } from 'lucide-react'
import { EmptyState } from '@/components/common/EmptyState'
import { PageHeader } from '@/components/common/PageHeader'

export function Settings() {
  return (
    <>
      <PageHeader title="Settings" />
      <EmptyState icon={Hammer} title="Not built yet" text="Password, YouTube and sign out. See chunk F9 in BUILD_PLAN.md." />
    </>
  )
}
