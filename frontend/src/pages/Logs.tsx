import { useEffect, useState } from 'react'
import { api, AlertItem, AuditItem, LogItem } from '../api/client'
import { EmptyState, Section, fmtTs } from '../components/common'

const LEVEL_CLS: Record<string, string> = {
  ERROR: 'text-down',
  WARNING: 'text-warn',
  INFO: 'text-gray-300',
  DEBUG: 'text-muted',
}

export default function Logs() {
  const [level, setLevel] = useState<string>('')
  const [logs, setLogs] = useState<LogItem[]>([])
  const [alerts, setAlerts] = useState<AlertItem[]>([])
  const [audit, setAudit] = useState<AuditItem[]>([])

  useEffect(() => {
    const load = () => {
      api.systemLogs(level || undefined).then((r) => setLogs(r.items)).catch(() => {})
      api.alerts().then((r) => setAlerts(r.items)).catch(() => {})
      api.auditLog().then((r) => setAudit(r.items)).catch(() => {})
    }
    load()
    const t = setInterval(load, 5000)
    return () => clearInterval(t)
  }, [level])

  return (
    <div>
      <Section
        title="Alertas"
        right={
          <select value={level} onChange={(e) => setLevel(e.target.value)}
            className="bg-panel border border-border rounded px-2 py-1 text-xs">
            <option value="">todos os níveis</option>
            <option value="ERROR">ERROR</option>
            <option value="WARNING">WARNING</option>
            <option value="INFO">INFO</option>
          </select>
        }
      >
        {alerts.length === 0 ? (
          <EmptyState title="Nenhum alerta" detail="APIs indisponíveis, wallets detectadas, matches, falhas de execução e alertas de segurança aparecerão aqui." />
        ) : (
          <div className="bg-panel border border-border rounded divide-y divide-border/50 mb-6">
            {alerts.map((a) => (
              <div key={a.id} className="px-4 py-2 flex gap-4 text-xs">
                <span className="text-muted font-mono shrink-0">{fmtTs(a.ts)}</span>
                <span className={`font-mono shrink-0 ${LEVEL_CLS[a.level] ?? ''}`}>{a.level}</span>
                <span className="font-mono text-muted">{a.code}</span>
                <span>{a.message}</span>
              </div>
            ))}
          </div>
        )}
      </Section>

      <Section title="System logs">
        {logs.length === 0 ? (
          <EmptyState title="Sem logs persistidos" />
        ) : (
          <div className="bg-panel border border-border rounded divide-y divide-border/50 max-h-96 overflow-y-auto">
            {logs.map((l) => (
              <div key={l.id} className="px-4 py-1.5 flex gap-4 text-xs font-mono">
                <span className="text-muted shrink-0">{fmtTs(l.ts)}</span>
                <span className={`shrink-0 w-14 ${LEVEL_CLS[l.level] ?? ''}`}>{l.level}</span>
                <span className="text-muted shrink-0">{l.logger}</span>
                <span className="truncate">{l.message}</span>
              </div>
            ))}
          </div>
        )}
      </Section>

      <Section title="Auditoria (mudanças de configuração)">
        {audit.length === 0 ? (
          <EmptyState title="Nenhuma alteração registrada" />
        ) : (
          <div className="bg-panel border border-border rounded divide-y divide-border/50">
            {audit.map((a) => (
              <div key={a.id} className="px-4 py-2 flex gap-4 text-xs font-mono">
                <span className="text-muted shrink-0">{fmtTs(a.ts)}</span>
                <span className="text-muted">{a.actor}</span>
                <span className="text-accent">{a.action}</span>
                <span>{a.subject}</span>
                <span className="text-muted">{a.old_value} → {a.new_value}</span>
              </div>
            ))}
          </div>
        )}
      </Section>
    </div>
  )
}
