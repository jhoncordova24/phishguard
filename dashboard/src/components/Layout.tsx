import { Building2, CalendarClock, Cpu, Download, FileSearch, Gauge, LayoutDashboard, LogOut, Monitor, MonitorCheck, Moon, ShieldAlert, ShieldCheck, Sun, UserRound } from 'lucide-react'
import { NavLink, Outlet } from 'react-router-dom'
import { useAuth } from '../auth'
import { useTheme } from '../theme'
import { Logo } from './Brand'
import { ConfirmHost } from './confirm'
import Notifications from './Notifications'

const NAV = [
  { group: 'Monitoreo', items: [
    { to: '/', label: 'Resumen', Icon: LayoutDashboard },
    { to: '/sedes', label: 'Sedes', Icon: Building2 },
    { to: '/equipos', label: 'Equipos', Icon: MonitorCheck },
  ] },
  { group: 'Seguridad', items: [
    { to: '/bloqueos', label: 'Bloqueos', Icon: ShieldAlert },
    { to: '/auditoria', label: 'Auditoría', Icon: FileSearch },
    { to: '/lista-blanca', label: 'Lista blanca', Icon: ShieldCheck },
  ] },
  { group: 'Rendimiento', items: [
    { to: '/tiempos', label: 'Tiempos', Icon: Gauge },
    { to: '/recursos', label: 'Recursos', Icon: Cpu },
    { to: '/medicion', label: 'Medición', Icon: CalendarClock },
  ] },
  { group: 'Administración', items: [
    { to: '/estaciones', label: 'Estaciones', Icon: Monitor },
    { to: '/reportes', label: 'Reportes', Icon: Download },
  ] },
]
const ROLE_LABEL: Record<string, string> = { admin_dti: 'Administrador', auditor: 'Auditor' }

const MENU_ITEM = 'flex w-full cursor-pointer items-center gap-2.5 rounded-md px-3 py-2 text-left text-sm hover:bg-subtle'

/** Menú de la cuenta. El atributo popover lo cierra solo al pulsar fuera o con Escape. */
function AccountMenu({ role, onLogout }: { role: string; onLogout: () => void }) {
  const [theme, toggle] = useTheme()
  return (
    <>
      <button type="button" popoverTarget="cuenta" aria-label="Cuenta" title="Cuenta"
        className="btn !p-2">
        <UserRound size={18} />
      </button>
      <div id="cuenta" popover="auto" className="inset-auto top-14 right-4 m-0 w-56 rounded-lg border border-line bg-surface p-1.5 text-ink shadow-xl lg:right-8">
        <div className="mb-1 border-b border-line px-3 py-2">
          <div className="text-xs text-muted">Sesión iniciada como</div>
          <div className="text-sm font-medium">{role}</div>
        </div>
        <button type="button" className={MENU_ITEM} onClick={toggle}>
          {theme === 'dark' ? <><Sun size={16} /> Modo claro</> : <><Moon size={16} /> Modo oscuro</>}
        </button>
        <button type="button" className={MENU_ITEM} onClick={onLogout}><LogOut size={16} /> Cerrar sesión</button>
      </div>
    </>
  )
}

export default function Layout() {
  const { user, logout } = useAuth()
  return (
    <div className="min-h-screen lg:pl-60">
      <aside className="border-line bg-surface max-lg:border-b lg:fixed lg:inset-y-0 lg:left-0 lg:flex lg:w-60 lg:flex-col lg:border-r">
        <div className="flex h-14 items-center gap-2.5 px-5">
          <Logo />
          <span className="font-display text-lg font-semibold">PhishGuard</span>
        </div>
        <nav className="grid grid-cols-4 gap-1 px-3 pb-2 lg:block lg:flex-1 lg:overflow-y-auto lg:pt-1">
          {NAV.map(({ group, items }) => (
            <div key={group} className="contents lg:mt-4 lg:block lg:space-y-0.5">
              <div className="hidden px-3 pb-1 text-[11px] font-semibold tracking-wider text-muted/70 uppercase lg:block">{group}</div>
              {items.map(({ to, label, Icon }) => (
                <NavLink key={to} to={to} end className={({ isActive }) =>
                  `flex items-center gap-1 rounded-md px-1 py-2 text-xs font-medium max-lg:flex-col lg:gap-3 lg:px-3 lg:text-sm ${isActive ? 'bg-accent/10 text-accent' : 'text-muted hover:bg-subtle hover:text-ink'}`}>
                  <Icon size={17} /> {label}
                </NavLink>
              ))}
            </div>
          ))}
        </nav>
      </aside>

      <header className="sticky top-0 z-30 flex h-14 items-center justify-end gap-3 border-b border-line bg-surface px-4 lg:px-8">
        <Notifications />
        <AccountMenu role={ROLE_LABEL[user!.role] ?? user!.role} onLogout={logout} />
      </header>

      <main className="mx-auto max-w-[1400px] p-4 lg:p-8"><Outlet /></main>
      <ConfirmHost />
    </div>
  )
}
