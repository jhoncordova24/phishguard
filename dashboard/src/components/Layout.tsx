import { Activity, FileSearch, Gauge, LogOut, Monitor, ShieldCheck } from 'lucide-react'
import { NavLink, Outlet } from 'react-router-dom'
import { useAuth } from '../auth'
import Notifications from './Notifications'

const NAV = [
  { to: '/', label: 'Ejecutivo', Icon: Activity },
  { to: '/desempeno', label: 'Desempeño', Icon: Gauge },
  { to: '/estaciones', label: 'Estaciones', Icon: Monitor },
  { to: '/auditoria', label: 'Auditoría', Icon: FileSearch },
]

export default function Layout() {
  const { user, logout } = useAuth()
  return (
    <div className="min-h-screen">
      <header className="sticky top-0 z-30 border-b border-white/10 bg-[#0d1524]">
        <div className="mx-auto flex max-w-[1500px] flex-wrap items-center gap-x-6 gap-y-2 px-4 py-2">
          <div className="flex items-center gap-2 font-semibold text-white">
            <ShieldCheck className="text-sky-400" /> PhishGuard <span className="text-xs font-normal text-slate-500">SOC</span>
          </div>
          <nav className="order-last flex w-full gap-1 overflow-x-auto md:order-none md:w-auto">
            {NAV.map(({ to, label, Icon }) => (
              <NavLink key={to} to={to} end className={({ isActive }) =>
                `flex items-center gap-2 rounded-lg px-3 py-2 text-sm ${isActive ? 'bg-sky-500/15 text-sky-300' : 'text-slate-400 hover:bg-white/5'}`}>
                <Icon size={16} /> {label}
              </NavLink>
            ))}
          </nav>
          <div className="ml-auto flex items-center gap-3">
            <Notifications />
            <div className="text-right leading-tight">
              <div className="text-sm text-white">{user!.full_name}</div>
              <div className="font-mono text-xs text-sky-400">{user!.role}</div>
            </div>
            <button className="btn" onClick={logout}><LogOut size={16} /> Salir</button>
          </div>
        </div>
      </header>
      <main className="mx-auto max-w-[1500px] p-4"><Outlet /></main>
    </div>
  )
}
