import { Suspense } from 'react'
import { CalendarDays, Film, House, Plus, Settings } from 'lucide-react'
import { NavLink, Outlet, useLocation } from 'react-router'
import { cn } from 'cn'
import { Logo } from '@/components/brand/Logo'
import { CommandPalette } from '@/components/common/CommandPalette'
import { ToastHost } from '@/components/common/Toast'
import { Skeleton } from '@/components/ui/skeleton'

/** To add a page to the menu, add one line here. Do not build a second menu. */
const NAV = [
  { to: '/', label: 'Home', icon: House, end: true },
  { to: '/new', label: 'New', icon: Plus, end: false },
  { to: '/library', label: 'Library', icon: Film, end: false },
  { to: '/schedule', label: 'Plan', icon: CalendarDays, end: false },
  { to: '/settings', label: 'Settings', icon: Settings, end: false },
]

function railLinkClass({ isActive }: { isActive: boolean }) {
  return cn(
    'flex min-h-13 w-16 flex-col items-center justify-center gap-1 rounded-control px-0.5 py-1.5 text-xs font-medium transition-colors',
    isActive ? 'bg-elevated text-ink' : 'text-ink-muted hover:bg-elevated/60 hover:text-ink',
  )
}

export function AppShell() {
  const { pathname } = useLocation()
  const isFullWidth = pathname.startsWith('/projects/')

  return (
    <div className="ss-aurora flex min-h-svh flex-col md:flex-row">
      <aside className="sticky top-0 hidden h-svh w-(--ss-sidebar-width) shrink-0 flex-col items-center gap-3 border-r border-border bg-surface/65 py-4 backdrop-blur-xl md:flex">
        <div className="mb-2 flex items-center justify-center p-2">
          <Logo compact />
        </div>
        <nav aria-label="Main" className="flex flex-col items-center gap-1.5">
          {NAV.map(({ to, label, icon: Icon, end }) => (
            <NavLink
              key={to}
              to={to}
              end={end}
              title={label}
              aria-label={label}
              className={railLinkClass}
            >
              <Icon className="size-5 shrink-0" aria-hidden />
              <span className="truncate">{label}</span>
            </NavLink>
          ))}
        </nav>
      </aside>

      <div className="flex min-w-0 flex-1 flex-col">
        <header className="flex items-center border-b border-border px-4 py-3 md:hidden">
          <Logo />
        </header>
        <main
          className={cn(
            'w-full flex-1 px-4 pt-5 pb-24 md:px-7 md:pb-8',
            isFullWidth ? 'max-w-none' : 'mx-auto max-w-(--ss-content-max)',
          )}
        >
          <Suspense fallback={<Skeleton className="h-40 w-full rounded-card" />}>
            <Outlet />
          </Suspense>
        </main>
      </div>

      <nav
        aria-label="Main"
        className="fixed inset-x-0 bottom-0 z-40 grid grid-cols-5 border-t border-border bg-surface/95 backdrop-blur-xl md:hidden"
      >
        {NAV.map(({ to, label, icon: Icon, end }) => (
          <NavLink
            key={to}
            to={to}
            end={end}
            className={({ isActive }) =>
              cn(
                'flex min-h-14 flex-col items-center justify-center gap-1 text-xs font-medium',
                isActive ? 'text-ink' : 'text-ink-muted',
              )
            }
          >
            <Icon className="size-5" aria-hidden />
            <span>{label}</span>
          </NavLink>
        ))}
      </nav>

      <ToastHost />
      <CommandPalette />
    </div>
  )
}
