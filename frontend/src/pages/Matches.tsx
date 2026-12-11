import { useEffect, useState } from 'react'
import { api, MatchRow } from '../api/client'
import { EmptyState, Section, StatusPill, fmtTs, fmtUsd, shortAddr } from '../components/common'

export default function Matches() {
  const [rows, setRows] = useState<MatchRow[]>([])

  useEffect(() => {
    const load = () => api.matches().then((r) => setRows(r.items)).catch(() => {})
    load()
    const t = setInterval(load, 5000)
    return () => clearInterval(t)
  }, [])

  return (
    <Section title="Match Engine — oportunidades e rejeições">
      {rows.length === 0 ? (
        <EmptyState
          title="Nenhum candidato avaliado ainda"
          detail="Cada compra de smart wallet vira uma avaliação: segurança on-chain, liquidez, Coin Score, Trader Score, N_eff e risco. Aprovadas E rejeitadas ficam registradas com as razões — sem confluência, não há trade."
        />
      ) : (
        <div className="bg-panel border border-border rounded overflow-hidden">
          <table className="w-full text-[13px]">
            <thead>
              <tr className="text-left text-muted border-b border-border">
                <th className="px-4 py-2 font-normal">Token</th>
                <th className="px-4 py-2 font-normal">Coin</th>
                <th className="px-4 py-2 font-normal">Trader μ</th>
                <th className="px-4 py-2 font-normal">N_eff</th>
                <th className="px-4 py-2 font-normal">P(TP)</th>
                <th className="px-4 py-2 font-normal">EV líq.</th>
                <th className="px-4 py-2 font-normal">Signal</th>
                <th className="px-4 py-2 font-normal">Estado</th>
                <th className="px-4 py-2 font-normal">Rejeições</th>
                <th className="px-4 py-2 font-normal">Quando</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((m) => (
                <tr key={m.id} className="border-b border-border/50 last:border-0">
                  <td className="px-4 py-2 font-mono text-xs">{shortAddr(m.mint)}</td>
                  <td className="px-4 py-2 font-mono">{m.coin_score?.toFixed(0) ?? '—'}</td>
                  <td className="px-4 py-2 font-mono">{m.trader_score_avg?.toFixed(0) ?? '—'}</td>
                  <td className="px-4 py-2 font-mono">{m.n_eff?.toFixed(1) ?? '—'}</td>
                  <td className="px-4 py-2 font-mono">{m.p_tp != null ? `${(m.p_tp * 100).toFixed(0)}%` : '—'}</td>
                  <td className="px-4 py-2 font-mono">{fmtUsd(m.ev_net_usd)}</td>
                  <td className="px-4 py-2 font-mono">{m.signal_score?.toFixed(0) ?? '—'}</td>
                  <td className="px-4 py-2"><StatusPill state={m.state} /></td>
                  <td className="px-4 py-2 text-[11px] text-amber-400/80 max-w-[220px]">
                    {(m.reasons?.rejections as string[] | undefined)?.join(', ') || '—'}
                  </td>
                  <td className="px-4 py-2 text-muted text-xs">{fmtTs(m.ts)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </Section>
  )
}
