import { Suspense, lazy } from 'react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { MotionConfig } from 'motion/react'
import { BrowserRouter, Navigate, Route, Routes } from 'react-router'
import { AppShell } from '@/components/layout/AppShell'
import { RequireLogin } from '@/components/layout/RequireLogin'
import { Skeleton } from '@/components/ui/skeleton'
import { Login } from '@/pages/Login'

const Home = lazy(() => import('@/pages/Home').then((m) => ({ default: m.Home })))
const NewProject = lazy(() =>
  import('@/pages/NewProject').then((m) => ({ default: m.NewProject })),
)
const Project = lazy(() => import('@/pages/Project').then((m) => ({ default: m.Project })))
const Library = lazy(() => import('@/pages/Library').then((m) => ({ default: m.Library })))
const ClipEditor = lazy(() =>
  import('@/pages/ClipEditor').then((m) => ({ default: m.ClipEditor })),
)
const Schedule = lazy(() => import('@/pages/Schedule').then((m) => ({ default: m.Schedule })))
const Settings = lazy(() => import('@/pages/Settings').then((m) => ({ default: m.Settings })))
const Privacy = lazy(() => import('@/pages/Privacy').then((m) => ({ default: m.Privacy })))
const Styleguide = lazy(() =>
  import('@/pages/Styleguide').then((m) => ({ default: m.Styleguide })),
)

const queryClient = new QueryClient()

export default function App() {
  return (
    <MotionConfig reducedMotion="user">
      <QueryClientProvider client={queryClient}>
        <BrowserRouter>
          <Routes>
            <Route path="/login" element={<Login />} />
            <Route
              path="/styleguide"
              element={
                <Suspense fallback={<Skeleton className="m-6 h-40 rounded-card" />}>
                  <Styleguide />
                </Suspense>
              }
            />
            <Route element={<RequireLogin />}>
              <Route element={<AppShell />}>
                <Route path="/" element={<Home />} />
                <Route path="/new" element={<NewProject />} />
                <Route path="/library" element={<Library />} />
                <Route path="/projects/:videoId" element={<Project />} />
                <Route path="/projects/:videoId/clips/:clipId" element={<ClipEditor />} />
                <Route path="/schedule" element={<Schedule />} />
                <Route path="/settings" element={<Settings />} />
                <Route path="/privacy" element={<Privacy />} />
              </Route>
            </Route>
            <Route path="*" element={<Navigate to="/" replace />} />
          </Routes>
        </BrowserRouter>
      </QueryClientProvider>
    </MotionConfig>
  )
}
