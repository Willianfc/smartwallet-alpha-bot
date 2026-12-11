import { useEffect, useState } from 'react'
import { api, Health, Overview as Ov } from '../api/client'
import { EmptyState, Section, Stat, StatusPill, fmtPct, fmtUsd } from '../components/common'

export default function Overview() {
  const [ov, setOv] = useState<Ov | null>(null)
  const [health, setHealth] = useState<Health | null>(null)
  const [err, setErr] = useState<string | null>(null)

  useEffect(() => {
    const load = () => {
      api.overview().then(setOv).catch((e) => setErr(String(e)))
      api.health().then(setHealth).catch(() => {})
    }
    load()
    const t = setInterval(load, 10000)
    return () => clearInterval(t)
  }, [])

  if (err) return <EmptyState title="Backend indisponível" detail={err} />
  if (!ov) return <div className="text-muted text-sm">Carregando…</div>

  const pnlTone = (ov.realized_pnl_usd ?? 0) > 0 ? 'up' : (ov.realized_pnl_usd ?? 0) < 0 ? 'down' : 'default'

  return (
    <div>
      <Section title="Capital & Performance">
        <div className="grid grid-cols-2 md:grid-cols-4 xl:grid-cols-6 gap-3">
          <Stat label="Capital autorizado" value={fmtUsd(ov.capital_authorized_usd)} />
          <Stat label="Posições abertas" value={ov.open_positions} hint={ov.open_mints.join(', ') || undefined} />
          <Stat label="PnL realizado" value={fmtUsd(ov.realized_pnl_usd)} tone={pnlTone} />
          <Stat label="PnL não realizado" value={fmtUsd(ov.unrealized_pnl_usd)} />
          <Stat label="Win rate" value={fmtPct(ov.win_rate)} hint={`${ov.wins}W / ${ov.losses}L`} />
          <Stat label="Trades" value={ov.total_trades} hint={`${ov.closed_trades} fechados`} />
        </div>
      </Section>

      <Section title="Estado do bot">
        <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
          <Stat label="Modo de execução" value={<StatusPill state={ov.execution_mode} />}
            hint={ov.real_armed ? 'ARMADO' : 'desarmado'} />
          <Stat label="Scanner" value={<StatusPill state={ov.scanner_paused ? 'blocked' : 'ok'} />}
            hint={ov.scanner_paused ? 'pausado' : 'ativo'} />
          <Stat label="Tokens monitorados" value={ov.tokens_tracked} />
          <Stat label="Wallets monitoradas" value={ov.wallets_tracked} />
        </div>
      </Section>

      <Section title="Integrações">
        <div className="bg-panel border border-border rounded overflow-hidden">
          <table className="w-full text-[13px]">
            <thead>
              <tr className="text-left text-muted border-b border-border">
                <th className="px-4 py-2 font-normal">Integração</th>
                <th className="px-4 py-2 font-normal">Estado</th>
                <th className="px-4 py-2 font-normal">Requer</th>
                <th className="px-4 py-2 font-normal">Notas</th>
              </tr>
            </thead>
            <tbody>
              {health?.integrations.map((i) => (
                <tr key={i.name} className="border-b border-border/50 last:border-0">
                  <td className="px-4 py-2 font-mono">{i.name}</td>
                  <td className="px-4 py-2"><StatusPill state={i.state} /></td>
                  <td className="px-4 py-2 text-muted">{i.requires}</td>
                  <td className="px-4 py-2 text-muted text-xs">{i.notes}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        {ov.closed_trades === 0 && (
          <div className="mt-4">
            <EmptyState
              title="Nenhuma operação ainda — isso é o esperado"
              detail="O sistema só opera quando há confluência comprovada (token + wallets + timing + EV positivo). Enquanto os adapters de dados não forem configurados (FASE 2), o painel mostra estado vazio em vez de dados falsos."
            />
          </div>
        )}
      </Section>
    </div>
  )
}
