import { useEffect, useState } from 'react'
import { NavLink, Outlet } from 'react-router-dom'
import {
  Activity, Bell, Crosshair, FlaskConical, LayoutDashboard,
  ListOrdered, Radar, Settings as SettingsIcon, Wallet, ArrowLeftRight,
} from 'lucide-react'
import { api, Health } from '../api/client'
import { StatusPill } from './common'

const NAV = [
  { to: '/', label: 'Overview', icon: LayoutDashboard },
  { to: '/scanner', label: 'Token Scanner', icon: Radar },
  { to: '/wallets', label: 'Smart Wallets', icon: Wallet },
  { to: '/matches', label: 'Match Engine', icon: Crosshair },
  { to: '/positions', label: 'Posições', icon: Activity },
  { to: '/trades', label: 'Histórico', icon: ArrowLeftRight },
  { to: '/quant', label: 'Quant Lab', icon: FlaskConical },
  { to: '/orders', label: 'Ordens', icon: ListOrdered },
  { to: '/settings', label: 'Settings', icon: SettingsIcon },
  { to: '/logs', label: 'Logs & Alertas', icon: Bell },
]

export default function Layout() {
  const [health, setHealth] = useState<Health | null>(null)

  useEffect(() => {
    const load = () => api.health().then(setHealth).catch(() => setHealth(null))
    load()
    const t = setInterval(load, 15000)
    return () => clearInterval(t)
  }, [])

  return (
    <div className="flex min-h-screen">
      <aside className="w-52 shrink-0 border-r border-border bg-panel flex flex-col">
        <div className="px-4 py-4 border-b border-border">
          <div className="font-semibold text-sm">SmartWallet Alpha</div>
          <div className="text-[11px] text-muted mt-0.5 font-mono">
            {health ? `v${health.version} · up ${Math.floor(health.uptime_s / 60)}m` : 'backend offline'}
          </div>
        </div>
        <nav className="flex-1 py-2">
          {NAV.map(({ to, label, icon: Icon }) => (
            <NavLink
              key={to}
              to={to}
              end={to === '/'}
              className={({ isActive }) =>
                `flex items-center gap-2.5 px-4 py-2 text-[13px] transition-colors ${
                  isActive ? 'text-accent bg-accent/10 border-r-2 border-accent' : 'text-muted hover:text-gray-200'
                }`
              }
            >
              <Icon size={15} />
              {label}
            </NavLink>
          ))}
        </nav>
        <div className="px-4 py-3 border-t border-border space-y-1.5">
          <div className="flex items-center justify-between text-[11px]">
            <span className="text-muted">Modo</span>
            <StatusPill state={health?.mode === 'real_enabled' ? 'real' : 'paper'} />
          </div>
          <div className="flex items-center justify-between text-[11px]">
            <span className="text-muted">Backend</span>
            <StatusPill state={health?.status ?? 'down'} />
          </div>
        </div>
      </aside>
      <main className="flex-1 min-w-0 p-6">
        <Outlet />
      </main>
    </div>
  )
}
