import { CalendarClock, FileSearch, Gauge, LayoutDashboard, LogOut, Monitor, MonitorCheck } from 'lucide-react'
import { NavLink, Outlet } from 'react-router-dom'
import { useAuth } from '../auth'
import { Logo, ThemeToggle } from './Brand'
import Notifications from './Notifications'

const NAV = [
  { to: '/', label: 'Resumen', Icon: LayoutDashboard },
  { to: '/equipos', label: 'Equipos', Icon: MonitorCheck },
  { to: '/desempeno', label: 'Rendimiento', Icon: Gauge },
  { to: '/medicion', label: 'Medición', Icon: CalendarClock },
  { to: '/estaciones', label: 'Estaciones', Icon: Monitor },
  { to: '/auditoria', label: 'Auditoría', Icon: FileSearch },
]
const ROLE_LABEL: Record<string, string> = { admin_dti: 'Administrador', auditor: 'Auditor' }

export default function Layout() {
  const { user, logout } = useAuth()
  return (
    <div className="min-h-screen lg:pl-60">
      <aside className="border-line bg-surface max-lg:border-b lg:fixed lg:inset-y-0 lg:left-0 lg:flex lg:w-60 lg:flex-col lg:border-r">
        <div className="flex h-14 items-center gap-2.5 px-5">
          <Logo />
          <span className="font-display text-lg font-semibold">PhishGuard</span>
        </div>
        <nav className="grid grid-cols-4 gap-1 px-3 pb-2 lg:flex lg:flex-col lg:pt-4">
          {NAV.map(({ to, label, Icon }) => (
            <NavLink key={to} to={to} end className={({ isActive }) =>
              `flex items-center gap-1 rounded-md px-1 py-2 text-xs font-medium max-lg:flex-col lg:gap-3 lg:px-3 lg:text-sm ${isActive ? 'bg-accent/10 text-accent' : 'text-muted hover:bg-subtle hover:text-ink'}`}>
              <Icon size={17} /> {label}
            </NavLink>
          ))}
        </nav>
      </aside>

      <header className="sticky top-0 z-30 flex h-14 items-center justify-end gap-3 border-b border-line bg-surface px-4 lg:px-8">
        <Notifications />
        <ThemeToggle />
        <div className="ml-1 border-l border-line pl-4 text-right leading-tight">
          <div className="text-sm font-medium">{user!.full_name}</div>
          <div className="text-xs text-muted">{ROLE_LABEL[user!.role] ?? user!.role}</div>
        </div>
        <button className="btn !p-2" onClick={logout} aria-label="Cerrar sesión" title="Cerrar sesión"><LogOut size={18} /></button>
      </header>

      <main className="mx-auto max-w-[1400px] p-4 lg:p-8"><Outlet /></main>
    </div>
  )
}
