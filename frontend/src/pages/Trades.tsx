import { useEffect, useState } from 'react'
import { api, TradeRow } from '../api/client'
import { EmptyState, Section, StatusPill, fmtTs, fmtUsd, shortAddr } from '../components/common'

export default function Trades() {
  const [rows, setRows] = useState<TradeRow[]>([])

  useEffect(() => {
    api.trades().then((r) => setRows(r.items)).catch(() => {})
  }, [])

  return (
    <Section title="Histórico de trades">
      {rows.length === 0 ? (
        <EmptyState
          title="Nenhum trade executado"
          detail="Cada trade registrará: assinatura on-chain, quantidade efetivamente recebida (de pre/post balances), custos, motivos de entrada/saída e versão do modelo que decidiu."
        />
      ) : (
        <div className="bg-panel border border-border rounded overflow-hidden">
          <table className="w-full text-[13px]">
            <thead>
              <tr className="text-left text-muted border-b border-border">
                <th className="px-4 py-2 font-normal">Quando</th>
                <th className="px-4 py-2 font-normal">Modo</th>
                <th className="px-4 py-2 font-normal">Lado</th>
                <th className="px-4 py-2 font-normal">Token</th>
                <th className="px-4 py-2 font-normal">Valor</th>
                <th className="px-4 py-2 font-normal">Assinatura</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((t) => (
                <tr key={t.id} className="border-b border-border/50 last:border-0">
                  <td className="px-4 py-2 text-muted text-xs">{fmtTs(t.ts)}</td>
                  <td className="px-4 py-2"><StatusPill state={t.mode} /></td>
                  <td className={`px-4 py-2 font-mono ${t.side === 'buy' ? 'text-up' : 'text-down'}`}>{t.side}</td>
                  <td className="px-4 py-2 font-mono text-xs">{shortAddr(t.mint)}</td>
                  <td className="px-4 py-2 font-mono">{fmtUsd(t.usd_amount)}</td>
                  <td className="px-4 py-2 font-mono text-xs text-muted">{shortAddr(t.signature)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </Section>
  )
}
