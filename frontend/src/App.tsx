import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { MotionConfig } from 'motion/react'
import { BrowserRouter, Navigate, Route, Routes } from 'react-router'
import { AppShell } from '@/components/layout/AppShell'
import { RequireLogin } from '@/components/layout/RequireLogin'
import { ClipEditor } from '@/pages/ClipEditor'
import { Home } from '@/pages/Home'
import { Login } from '@/pages/Login'
import { NewProject } from '@/pages/NewProject'
import { Project } from '@/pages/Project'
import { Schedule } from '@/pages/Schedule'
import { Settings } from '@/pages/Settings'
import { Styleguide } from '@/pages/Styleguide'
import { TestConsole } from '@/pages/TestConsole'

const queryClient = new QueryClient()

export default function App() {
  return (
    <MotionConfig reducedMotion="user">
      <QueryClientProvider client={queryClient}>
        <BrowserRouter>
          <Routes>
            <Route path="/login" element={<Login />} />
            <Route path="/styleguide" element={<Styleguide />} />
            <Route path="/dev" element={<TestConsole />} />
            <Route element={<RequireLogin />}>
              <Route element={<AppShell />}>
                <Route path="/" element={<Home />} />
                <Route path="/new" element={<NewProject />} />
                <Route path="/projects/:videoId" element={<Project />} />
                <Route path="/projects/:videoId/clips/:clipId" element={<ClipEditor />} />
                <Route path="/schedule" element={<Schedule />} />
                <Route path="/settings" element={<Settings />} />
              </Route>
            </Route>
            <Route path="*" element={<Navigate to="/" replace />} />
          </Routes>
        </BrowserRouter>
      </QueryClientProvider>
    </MotionConfig>
  )
}
