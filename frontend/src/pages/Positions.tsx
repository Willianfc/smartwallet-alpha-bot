import { useEffect, useState } from 'react'
import { api, PositionRow } from '../api/client'
import { EmptyState, Section, StatusPill, fmtTs, fmtUsd, shortAddr } from '../components/common'

export default function Positions() {
  const [rows, setRows] = useState<PositionRow[]>([])

  useEffect(() => {
    const load = () => api.positions().then((r) => setRows(r.items)).catch(() => {})
    load()
    const t = setInterval(load, 5000)
    return () => clearInterval(t)
  }, [])

  return (
    <Section title="Posições abertas">
      {rows.length === 0 ? (
        <EmptyState
          title="Nenhuma posição aberta"
          detail="O monitor de posições roda em ciclo independente do scanner (FASE 4). TP/SL calculados com custos reais: taxas, slippage, rent de token account e impacto de saída."
        />
      ) : (
        <div className="bg-panel border border-border rounded overflow-hidden">
          <table className="w-full text-[13px]">
            <thead>
              <tr className="text-left text-muted border-b border-border">
                <th className="px-4 py-2 font-normal">Token</th>
                <th className="px-4 py-2 font-normal">Modo</th>
                <th className="px-4 py-2 font-normal">Qtd</th>
                <th className="px-4 py-2 font-normal">Custo</th>
                <th className="px-4 py-2 font-normal">TP</th>
                <th className="px-4 py-2 font-normal">SL</th>
                <th className="px-4 py-2 font-normal">Aberta em</th>
                <th className="px-4 py-2 font-normal">Estado</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((p) => (
                <tr key={p.id} className="border-b border-border/50 last:border-0">
                  <td className="px-4 py-2 font-mono text-xs">{shortAddr(p.mint)}</td>
                  <td className="px-4 py-2"><StatusPill state={p.mode} /></td>
                  <td className="px-4 py-2 font-mono">{p.qty_open}</td>
                  <td className="px-4 py-2 font-mono">{fmtUsd(p.cost_usd)}</td>
                  <td className="px-4 py-2 font-mono text-up">{p.tp_price_usd?.toFixed(6) ?? '—'}</td>
                  <td className="px-4 py-2 font-mono text-down">{p.sl_price_usd?.toFixed(6) ?? '—'}</td>
                  <td className="px-4 py-2 text-muted text-xs">{fmtTs(p.opened_ms)}</td>
                  <td className="px-4 py-2"><StatusPill state={p.state} /></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </Section>
  )
}
