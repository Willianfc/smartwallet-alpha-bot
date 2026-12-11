import { useEffect, useState } from 'react'
import { api, OrderRow } from '../api/client'
import { EmptyState, Section, StatusPill, fmtUsd, shortAddr } from '../components/common'

export default function Orders() {
  const [rows, setRows] = useState<OrderRow[]>([])

  useEffect(() => {
    api.orders().then((r) => setRows(r.items)).catch(() => {})
  }, [])

  return (
    <Section title="Ordens (state machine)">
      {rows.length === 0 ? (
        <EmptyState
          title="Nenhuma ordem"
          detail="Estados: created → quoted → signed → submitted → confirmed → settled (ou failed/expired/unknown). Uma cotação nunca é tratada como execução."
        />
      ) : (
        <div className="bg-panel border border-border rounded overflow-hidden">
          <table className="w-full text-[13px]">
            <thead>
              <tr className="text-left text-muted border-b border-border">
                <th className="px-4 py-2 font-normal">#</th>
                <th className="px-4 py-2 font-normal">Modo</th>
                <th className="px-4 py-2 font-normal">Lado</th>
                <th className="px-4 py-2 font-normal">Token</th>
                <th className="px-4 py-2 font-normal">Valor</th>
                <th className="px-4 py-2 font-normal">Estado</th>
                <th className="px-4 py-2 font-normal">Erro</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((o) => (
                <tr key={o.id} className="border-b border-border/50 last:border-0">
                  <td className="px-4 py-2 font-mono text-muted">{o.id}</td>
                  <td className="px-4 py-2"><StatusPill state={o.mode} /></td>
                  <td className="px-4 py-2 font-mono">{o.side}</td>
                  <td className="px-4 py-2 font-mono text-xs">{shortAddr(o.mint)}</td>
                  <td className="px-4 py-2 font-mono">{fmtUsd(o.amount_in_usd)}</td>
                  <td className="px-4 py-2"><StatusPill state={o.state} /></td>
                  <td className="px-4 py-2 text-down text-xs">{o.error ?? ''}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </Section>
  )
}
