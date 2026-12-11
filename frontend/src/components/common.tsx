import { ReactNode } from 'react'

export function Stat({ label, value, hint, tone }: {
  label: string
  value: ReactNode
  hint?: string
  tone?: 'up' | 'down' | 'warn' | 'default'
}) {
  const toneCls =
    tone === 'up' ? 'text-up' : tone === 'down' ? 'text-down' : tone === 'warn' ? 'text-warn' : 'text-gray-100'
  return (
    <div className="bg-panel border border-border rounded px-4 py-3">
      <div className="text-[11px] uppercase tracking-wide text-muted">{label}</div>
      <div className={`text-xl font-mono mt-1 ${toneCls}`}>{value}</div>
      {hint && <div className="text-xs text-muted mt-1">{hint}</div>}
    </div>
  )
}

export function EmptyState({ title, detail }: { title: string; detail?: string }) {
  return (
    <div className="border border-dashed border-border rounded p-10 text-center">
      <div className="text-muted text-sm">{title}</div>
      {detail && <div className="text-muted/60 text-xs mt-2 max-w-md mx-auto">{detail}</div>}
    </div>
  )
}

export function StatusPill({ state }: { state: string }) {
  const map: Record<string, string> = {
    ok: 'bg-up/15 text-up',
    configured: 'bg-accent/15 text-accent',
    degraded: 'bg-warn/15 text-warn',
    not_configured: 'bg-muted/15 text-muted',
    down: 'bg-down/15 text-down',
    open: 'bg-up/15 text-up',
    closed: 'bg-muted/15 text-muted',
    blocked: 'bg-down/15 text-down',
    paper: 'bg-accent/15 text-accent',
    real: 'bg-down/15 text-down',
  }
  return (
    <span className={`text-[11px] font-mono px-2 py-0.5 rounded ${map[state] ?? 'bg-muted/15 text-muted'}`}>
      {state}
    </span>
  )
}

export function Section({ title, children, right }: {
  title: string
  children: ReactNode
  right?: ReactNode
}) {
  return (
    <section className="mb-8">
      <div className="flex items-center justify-between mb-3">
        <h2 className="text-sm font-medium text-gray-300">{title}</h2>
        {right}
      </div>
      {children}
    </section>
  )
}

export function fmtUsd(v: number | null | undefined): string {
  if (v === null || v === undefined) return '—'
  return `$${v.toFixed(2)}`
}

export function fmtPct(v: number | null | undefined): string {
  if (v === null || v === undefined) return '—'
  return `${(v * 100).toFixed(1)}%`
}

export function fmtTs(ms: number | null | undefined): string {
  if (!ms) return '—'
  return new Date(ms).toLocaleString('pt-BR', { hour12: false })
}

export function shortAddr(a: string | null | undefined): string {
  if (!a) return '—'
  return a.length > 12 ? `${a.slice(0, 4)}…${a.slice(-4)}` : a
}
