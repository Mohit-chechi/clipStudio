import { useQuery } from '@tanstack/react-query'
import { Navigate, Outlet } from 'react-router'
import { ApiError, apiRequest, type UserInfo } from '@/api/client'
import { ErrorBox } from '@/components/common/ErrorBox'

/** Pages inside this need a signed-in user. */
export function RequireLogin() {
  const me = useQuery({
    queryKey: ['me'],
    queryFn: () => apiRequest<{ user: UserInfo }>('/api/me'),
    retry: false,
  })

  if (me.isPending) return <div className="ss-aurora min-h-svh" />
  if (me.isError) {
    if (me.error instanceof ApiError && me.error.status === 401) {
      return <Navigate to="/login" replace />
    }
    return (
      <div className="ss-aurora min-h-svh p-6">
        <ErrorBox
          message="Cannot reach the ClipStudio server. Check that it is running."
          onRetry={() => void me.refetch()}
        />
      </div>
    )
  }
  return <Outlet />
}
