import { useEffect, useState } from 'react'
import { api, TokenRow } from '../api/client'
import { EmptyState, Section, StatusPill, fmtTs, shortAddr } from '../components/common'

export default function Scanner() {
  const [tokens, setTokens] = useState<TokenRow[]>([])

  useEffect(() => {
    const load = () => api.tokens().then((r) => setTokens(r.items)).catch(() => {})
    load()
    const t = setInterval(load, 10000)
    return () => clearInterval(t)
  }, [])

  return (
    <Section title="Token Scanner">
      {tokens.length === 0 ? (
        <EmptyState
          title="Nenhum token descoberto ainda"
          detail="O scanner de descoberta entra na FASE 2 (DexScreener + ingestão on-chain). A tabela mostrará preço, liquidez, volume, Coin Score, smart wallets comprando e Match Score — tudo de dados reais."
        />
      ) : (
        <div className="bg-panel border border-border rounded overflow-x-auto">
          <table className="w-full text-[13px]">
            <thead>
              <tr className="text-left text-muted border-b border-border">
                <th className="px-4 py-2 font-normal">Mint</th>
                <th className="px-4 py-2 font-normal">Símbolo</th>
                <th className="px-4 py-2 font-normal text-right">Preço</th>
                <th className="px-4 py-2 font-normal text-right">Liq.</th>
                <th className="px-4 py-2 font-normal text-right">MCap</th>
                <th className="px-4 py-2 font-normal text-right">Vol 5m</th>
                <th className="px-4 py-2 font-normal text-right">B/S 5m</th>
                <th className="px-4 py-2 font-normal">Status</th>
              </tr>
            </thead>
            <tbody>
              {tokens.map((t) => (
                <tr key={t.mint} className="border-b border-border/50 last:border-0">
                  <td className="px-4 py-2 font-mono text-xs" title={t.mint}>{shortAddr(t.mint)}</td>
                  <td className="px-4 py-2">{t.symbol ?? '—'}</td>
                  <td className="px-4 py-2 font-mono text-right text-xs">
                    {t.price_usd != null ? `$${t.price_usd.toPrecision(3)}` : '—'}
                  </td>
                  <td className="px-4 py-2 font-mono text-right text-xs">
                    {t.liquidity_usd != null ? `$${(t.liquidity_usd / 1000).toFixed(1)}k` : '—'}
                  </td>
                  <td className="px-4 py-2 font-mono text-right text-xs">
                    {t.mcap_usd != null ? `$${(t.mcap_usd / 1000).toFixed(1)}k` : '—'}
                  </td>
                  <td className="px-4 py-2 font-mono text-right text-xs">
                    {t.volume_m5 != null ? `$${t.volume_m5.toFixed(0)}` : '—'}
                  </td>
                  <td className="px-4 py-2 font-mono text-right text-xs">
                    {t.buys_m5 != null ? `${t.buys_m5}/${t.sells_m5}` : '—'}
                  </td>
                  <td className="px-4 py-2"><StatusPill state={t.status} /></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </Section>
  )
}
