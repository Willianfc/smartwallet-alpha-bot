import { useEffect, useState } from 'react'
import { useParams } from 'react-router-dom'
import { api, WalletDetail as WD } from '../api/client'
import { EmptyState, Section, StatusPill, fmtTs, shortAddr } from '../components/common'

function M({ label, v, fmt }: { label: string; v: unknown; fmt?: (x: number) => string }) {
  return (
    <div className="bg-bg border border-border rounded px-3 py-2">
      <div className="text-muted text-[11px]">{label}</div>
      <div className="font-mono text-sm mt-0.5">
        {typeof v === 'number' ? (fmt ? fmt(v) : v.toFixed(3)) : <span className="text-muted">—</span>}
      </div>
    </div>
  )
}

export default function WalletDetail() {
  const { address } = useParams<{ address: string }>()
  const [data, setData] = useState<WD | null>(null)
  const [notFound, setNotFound] = useState(false)

  useEffect(() => {
    if (address) {
      api.walletDetail(address).then(setData).catch(() => setNotFound(true))
    }
  }, [address])

  if (notFound) {
    return (
      <EmptyState
        title="Wallet desconhecida"
        detail="Este endereço não está na base. Wallets entram via descoberta nos dex_swaps ou manualmente."
      />
    )
  }

  const w = data?.wallet
  const m = data?.metrics ?? {}

  return (
    <div>
      <Section title="Wallet">
        <div className="bg-panel border border-border rounded px-4 py-3 font-mono text-xs break-all flex items-center gap-3">
          {address}
          {w && <StatusPill state={w.status} />}
          {w?.is_bot && <span className="text-amber-400 text-[11px]">bot: {w.bot_reason}</span>}
        </div>
      </Section>

      <Section title="Métricas (limite inferior de confiança)">
        {!data?.metrics ? (
          <EmptyState
            title="Sem métricas ainda"
            detail="As métricas aparecem após o backfill e a reconstrução de ciclos de posição. Amostras pequenas não geram score."
          />
        ) : (
          <div className="grid grid-cols-2 md:grid-cols-4 gap-2">
            <M label="Trader Score" v={data?.rank?.score} fmt={(x) => x.toFixed(1)} />
            <M label="Rank" v={data?.rank?.rank} fmt={(x) => `#${x}`} />
            <M label="PnL realizado (SOL)" v={m.realized_pnl_sol} />
            <M label="ROI" v={m.roi} fmt={(x) => `${(x * 100).toFixed(1)}%`} />
            <M label="Win rate LCB" v={m.win_rate_lcb} fmt={(x) => `${(x * 100).toFixed(0)}%`} />
            <M label="Expectancy LCB (SOL)" v={m.expectancy_lcb_sol} />
            <M label="Profit factor" v={m.profit_factor} />
            <M label="Max drawdown" v={m.max_drawdown_pct} fmt={(x) => `${(x * 100).toFixed(0)}%`} />
            <M label="Ciclos" v={m.n_cycles} fmt={(x) => `${x}`} />
            <M label="Consistência semanal" v={m.consistency_weeks} fmt={(x) => `${(x * 100).toFixed(0)}%`} />
            <M label="Holding médio" v={m.avg_holding_s} fmt={(x) => `${(x / 60).toFixed(0)}min`} />
            <M label="Top-1 share" v={m.top1_share} fmt={(x) => `${(x * 100).toFixed(0)}%`} />
          </div>
        )}
      </Section>

      <Section title={`Ciclos de posição (${data?.positions.length ?? 0})`}>
        {(data?.positions.length ?? 0) === 0 ? (
          <EmptyState title="Sem ciclos reconstruídos" detail="O backfill via RPC ainda não trouxe trades desta wallet, ou ela não fechou nenhum ciclo." />
        ) : (
          <div className="bg-panel border border-border rounded overflow-hidden">
            <table className="w-full text-[13px]">
              <thead>
                <tr className="text-left text-muted border-b border-border">
                  <th className="px-4 py-2 font-normal">Mint</th>
                  <th className="px-4 py-2 font-normal">Status</th>
                  <th className="px-4 py-2 font-normal">Aberto</th>
                  <th className="px-4 py-2 font-normal">Fechado</th>
                  <th className="px-4 py-2 font-normal">PnL (SOL)</th>
                  <th className="px-4 py-2 font-normal">Basis</th>
                </tr>
              </thead>
              <tbody>
                {data!.positions.map((p, i) => (
                  <tr key={i} className="border-b border-border/50 last:border-0">
                    <td className="px-4 py-2 font-mono text-xs">{shortAddr(p.mint)}</td>
                    <td className="px-4 py-2 text-xs">{p.status}</td>
                    <td className="px-4 py-2 text-muted text-xs">{fmtTs(p.opened_ms)}</td>
                    <td className="px-4 py-2 text-muted text-xs">{p.closed_ms ? fmtTs(p.closed_ms) : '—'}</td>
                    <td className="px-4 py-2 font-mono">
                      {p.realized_pnl_sol == null ? (
                        <span className="text-muted">desconhecido</span>
                      ) : (
                        <span className={p.realized_pnl_sol >= 0 ? 'text-emerald-400' : 'text-red-400'}>
                          {p.realized_pnl_sol >= 0 ? '+' : ''}{p.realized_pnl_sol.toFixed(4)}
                        </span>
                      )}
                    </td>
                    <td className="px-4 py-2 text-xs text-muted">
                      {p.cost_basis_known ? 'ok' : 'desconhecido'}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Section>

      <Section title={`Timing (${data?.timing.length ?? 0})`}>
        {(data?.timing.length ?? 0) === 0 ? (
          <EmptyState title="Sem eventos de timing" detail="Compras desta wallet ainda não foram cruzadas com candles." />
        ) : (
          <div className="bg-panel border border-border rounded overflow-hidden">
            <table className="w-full text-[13px]">
              <thead>
                <tr className="text-left text-muted border-b border-border">
                  <th className="px-4 py-2 font-normal">Mint</th>
                  <th className="px-4 py-2 font-normal">Compra</th>
                  <th className="px-4 py-2 font-normal">λ</th>
                  <th className="px-4 py-2 font-normal">MFE</th>
                  <th className="px-4 py-2 font-normal">MAE</th>
                  <th className="px-4 py-2 font-normal">Excess 30m</th>
                </tr>
              </thead>
              <tbody>
                {data!.timing.map((t, i) => (
                  <tr key={i} className="border-b border-border/50 last:border-0">
                    <td className="px-4 py-2 font-mono text-xs">{shortAddr(t.mint)}</td>
                    <td className="px-4 py-2 text-muted text-xs">{fmtTs(t.buy_ts)}</td>
                    <td className="px-4 py-2 font-mono">{t.timing_lambda?.toFixed(2) ?? '—'}</td>
                    <td className="px-4 py-2 font-mono text-emerald-400">
                      {t.mfe != null ? `+${(t.mfe * 100).toFixed(0)}%` : '—'}
                    </td>
                    <td className="px-4 py-2 font-mono text-red-400">
                      {t.mae != null ? `${(t.mae * 100).toFixed(0)}%` : '—'}
                    </td>
                    <td className="px-4 py-2 font-mono">
                      {t.excess_returns?.['30m'] != null
                        ? `${(t.excess_returns['30m'] * 100).toFixed(1)}%`
                        : '—'}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Section>

      <Section title={`Trades recentes (${data?.trades.length ?? 0})`}>
        {(data?.trades.length ?? 0) === 0 ? (
          <EmptyState title="Sem trades" detail="Backfill ainda não executado para esta wallet." />
        ) : (
          <div className="bg-panel border border-border rounded overflow-hidden">
            <table className="w-full text-[13px]">
              <thead>
                <tr className="text-left text-muted border-b border-border">
                  <th className="px-4 py-2 font-normal">Data</th>
                  <th className="px-4 py-2 font-normal">Lado</th>
                  <th className="px-4 py-2 font-normal">Mint</th>
                  <th className="px-4 py-2 font-normal">Tokens</th>
                  <th className="px-4 py-2 font-normal">SOL</th>
                  <th className="px-4 py-2 font-normal">Tx</th>
                </tr>
              </thead>
              <tbody>
                {data!.trades.map((t, i) => (
                  <tr key={i} className="border-b border-border/50 last:border-0">
                    <td className="px-4 py-2 text-muted text-xs">{fmtTs(t.ts)}</td>
                    <td className={`px-4 py-2 text-xs ${t.side === 'buy' ? 'text-emerald-400' : 'text-red-400'}`}>
                      {t.side}
                    </td>
                    <td className="px-4 py-2 font-mono text-xs">{shortAddr(t.mint)}</td>
                    <td className="px-4 py-2 font-mono">{t.token_amount?.toFixed(0) ?? '—'}</td>
                    <td className="px-4 py-2 font-mono">{t.sol_amount?.toFixed(3) ?? '—'}</td>
                    <td className="px-4 py-2 font-mono text-xs text-muted">{shortAddr(t.signature)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Section>
    </div>
  )
}
