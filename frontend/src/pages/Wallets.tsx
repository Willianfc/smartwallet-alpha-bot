import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { api, WalletCluster, WalletRank, WalletRow } from '../api/client'
import { EmptyState, Section, fmtTs, shortAddr } from '../components/common'

type Tab = 'ranking' | 'wallets' | 'clusters'

function num(v: unknown, d = 2): string {
  return typeof v === 'number' ? v.toFixed(d) : '—'
}

function MetricCell({ v, pct }: { v: unknown; pct?: boolean }) {
  if (typeof v !== 'number') return <span className="text-muted">—</span>
  const cls = v > 0 ? 'text-emerald-400' : v < 0 ? 'text-red-400' : 'text-muted'
  return <span className={`font-mono ${cls}`}>{pct ? `${(v * 100).toFixed(0)}%` : v.toFixed(3)}</span>
}

export default function Wallets() {
  const [tab, setTab] = useState<Tab>('ranking')
  const [rows, setRows] = useState<WalletRank[]>([])
  const [wallets, setWallets] = useState<WalletRow[]>([])
  const [clusters, setClusters] = useState<WalletCluster[]>([])

  useEffect(() => {
    const load = () => {
      api.walletRanking().then((r) => setRows(r.items)).catch(() => {})
      api.wallets().then((r) => setWallets(r.items)).catch(() => {})
      api.walletClusters().then((r) => setClusters(r.items)).catch(() => {})
    }
    load()
    const t = setInterval(load, 30000)
    return () => clearInterval(t)
  }, [])

  const tabs: { id: Tab; label: string; count: number }[] = [
    { id: 'ranking', label: 'Ranking', count: rows.length },
    { id: 'wallets', label: 'Wallets', count: wallets.length },
    { id: 'clusters', label: 'Clusters', count: clusters.length },
  ]

  return (
    <div>
      <div className="flex gap-1 mb-4">
        {tabs.map((t) => (
          <button
            key={t.id}
            onClick={() => setTab(t.id)}
            className={`px-3 py-1.5 text-[13px] rounded border ${
              tab === t.id
                ? 'bg-accent/10 border-accent/40 text-accent'
                : 'border-border text-muted hover:text-white'
            }`}
          >
            {t.label} <span className="text-muted">({t.count})</span>
          </button>
        ))}
      </div>

      {tab === 'ranking' && (
        <Section title="Smart Wallet Ranking">
          {rows.length === 0 ? (
            <EmptyState
              title="Nenhuma wallet ranqueada ainda"
              detail="A Wallet Engine roda a cada ciclo: descobre compradores cedo de tokens vencedores nos dex_swaps, faz backfill via RPC, reconstrói ciclos de posição e calcula o Trader Score com limite inferior de confiança — um único trade sortudo não ranqueia."
            />
          ) : (
            <div className="bg-panel border border-border rounded overflow-hidden">
              <table className="w-full text-[13px]">
                <thead>
                  <tr className="text-left text-muted border-b border-border">
                    <th className="px-4 py-2 font-normal">#</th>
                    <th className="px-4 py-2 font-normal">Wallet</th>
                    <th className="px-4 py-2 font-normal">Score</th>
                    <th className="px-4 py-2 font-normal">PnL (SOL)</th>
                    <th className="px-4 py-2 font-normal">WR LCB</th>
                    <th className="px-4 py-2 font-normal">Expect. LCB</th>
                    <th className="px-4 py-2 font-normal">Ciclos</th>
                    <th className="px-4 py-2 font-normal">Atualizado</th>
                  </tr>
                </thead>
                <tbody>
                  {rows.map((r, i) => (
                    <tr key={r.wallet} className="border-b border-border/50 last:border-0 hover:bg-white/[0.02]">
                      <td className="px-4 py-2 font-mono text-muted">{r.rank ?? i + 1}</td>
                      <td className="px-4 py-2 font-mono text-xs">
                        <Link to={`/wallets/${r.wallet}`} className="text-accent hover:underline">
                          {shortAddr(r.wallet)}
                        </Link>
                      </td>
                      <td className="px-4 py-2 font-mono">{r.score?.toFixed(1) ?? '—'}</td>
                      <td className="px-4 py-2"><MetricCell v={r.metrics?.pnl} /></td>
                      <td className="px-4 py-2"><MetricCell v={r.metrics?.win_rate_lcb} pct /></td>
                      <td className="px-4 py-2"><MetricCell v={r.metrics?.expectancy_lcb} /></td>
                      <td className="px-4 py-2 font-mono text-muted">{num(r.metrics?.n_cycles, 0)}</td>
                      <td className="px-4 py-2 text-muted text-xs">{fmtTs(r.ts)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Section>
      )}

      {tab === 'wallets' && (
        <Section title="Wallets rastreadas">
          {wallets.length === 0 ? (
            <EmptyState
              title="Nenhuma wallet descoberta"
              detail="O ciclo de descoberta precisa de dex_swaps ingeridos. Compreensível enquanto a ingestão acumula dados."
            />
          ) : (
            <div className="bg-panel border border-border rounded overflow-hidden">
              <table className="w-full text-[13px]">
                <thead>
                  <tr className="text-left text-muted border-b border-border">
                    <th className="px-4 py-2 font-normal">Wallet</th>
                    <th className="px-4 py-2 font-normal">Status</th>
                    <th className="px-4 py-2 font-normal">Fonte</th>
                    <th className="px-4 py-2 font-normal">Score</th>
                    <th className="px-4 py-2 font-normal">Bot?</th>
                    <th className="px-4 py-2 font-normal">Visto</th>
                  </tr>
                </thead>
                <tbody>
                  {wallets.map((w) => (
                    <tr key={w.address} className="border-b border-border/50 last:border-0 hover:bg-white/[0.02]">
                      <td className="px-4 py-2 font-mono text-xs">
                        <Link to={`/wallets/${w.address}`} className="text-accent hover:underline">
                          {shortAddr(w.address)}
                        </Link>
                      </td>
                      <td className="px-4 py-2 text-xs">{w.status}</td>
                      <td className="px-4 py-2 text-muted text-xs">{w.source ?? '—'}</td>
                      <td className="px-4 py-2 font-mono">{w.score?.toFixed(1) ?? '—'}</td>
                      <td className="px-4 py-2 text-xs">
                        {w.is_bot ? <span className="text-amber-400">{w.bot_reason ?? 'sim'}</span> : '—'}
                      </td>
                      <td className="px-4 py-2 text-muted text-xs">{fmtTs(w.first_seen_ms)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Section>
      )}

      {tab === 'clusters' && (
        <Section title="Clusters de wallets (independência)">
          {clusters.length === 0 ? (
            <EmptyState
              title="Nenhum cluster detectado"
              detail="Co-buys dentro de 2 minutos no mesmo mint formam arestas; componentes conectados viram clusters. Wallets do mesmo cluster contam como N_efetivo < N para o Match Engine."
            />
          ) : (
            <div className="space-y-2">
              {clusters.map((c) => (
                <div key={c.id} className="bg-panel border border-border rounded px-4 py-3">
                  <div className="flex items-center gap-3 text-[13px]">
                    <span className="text-muted">#{c.id}</span>
                    <span>{c.evidence?.size ?? c.members?.length ?? 0} wallets</span>
                    <span className="text-muted">
                      N_eff = {num(c.evidence?.n_eff)}
                    </span>
                    <span className="text-muted text-xs ml-auto">{fmtTs(c.created_ms)}</span>
                  </div>
                </div>
              ))}
            </div>
          )}
        </Section>
      )}
    </div>
  )
}
