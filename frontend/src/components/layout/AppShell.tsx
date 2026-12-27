import { Suspense } from 'react'
import { CalendarDays, House, Plus, Settings } from 'lucide-react'
import { NavLink, Outlet } from 'react-router'
import { cn } from 'cn'
import { Logo } from '@/components/brand/Logo'
import { Skeleton } from '@/components/ui/skeleton'

/** To add a page to the menu, add one line here. Do not build a second menu. */
const NAV = [
  { to: '/', label: 'Home', icon: House, end: true },
  { to: '/new', label: 'New project', icon: Plus, end: false },
  { to: '/schedule', label: 'Schedule', icon: CalendarDays, end: false },
  { to: '/settings', label: 'Settings', icon: Settings, end: false },
]

function linkClass({ isActive }: { isActive: boolean }) {
  return cn(
    'flex min-h-11 items-center gap-3 rounded-control px-3 font-medium transition-colors',
    isActive ? 'bg-elevated text-ink' : 'text-ink-muted hover:bg-elevated/60 hover:text-ink',
  )
}

export function AppShell() {
  return (
    <div className="ss-aurora min-h-svh">
      <aside className="fixed inset-y-0 left-0 hidden w-(--ss-sidebar-width) flex-col gap-6 border-r border-border bg-surface/70 p-4 backdrop-blur-xl md:flex">
        <Logo />
        <nav aria-label="Main" className="flex flex-col gap-1">
          {NAV.map(({ to, label, icon: Icon, end }) => (
            <NavLink key={to} to={to} end={end} className={linkClass}>
              <Icon className="size-5" aria-hidden />
              {label}
            </NavLink>
          ))}
        </nav>
      </aside>

      <div className="md:pl-(--ss-sidebar-width)">
        <div className="flex items-center border-b border-border px-4 py-3 md:hidden">
          <Logo />
        </div>
        <main className="mx-auto w-full max-w-(--ss-content-max) px-4 pt-6 pb-28 md:px-8 md:pb-10">
          <Suspense fallback={<Skeleton className="h-40 w-full rounded-card" />}>
            <Outlet />
          </Suspense>
        </main>
      </div>

      <nav
        aria-label="Main"
        className="fixed inset-x-0 bottom-0 z-40 grid grid-cols-4 border-t border-border bg-surface/95 backdrop-blur-xl md:hidden"
      >
        {NAV.map(({ to, label, icon: Icon, end }) => (
          <NavLink
            key={to}
            to={to}
            end={end}
            className={({ isActive }) =>
              cn(
                'flex min-h-14 flex-col items-center justify-center gap-1 text-xs',
                isActive ? 'text-ink' : 'text-ink-muted',
              )
            }
          >
            <Icon className="size-5" aria-hidden />
            {label}
          </NavLink>
        ))}
      </nav>
    </div>
  )
}
