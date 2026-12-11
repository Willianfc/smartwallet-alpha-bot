import { useEffect, useState } from 'react'
import { api, QuantBacktest, QuantDataset, QuantSummary } from '../api/client'
import { EmptyState, Section, StatusPill } from '../components/common'

function fmt(v: unknown, digits = 4): string {
  if (v === null || v === undefined) return '—'
  if (typeof v === 'number') return v.toFixed(digits)
  return String(v)
}

export default function QuantLab() {
  const [data, setData] = useState<QuantSummary | null>(null)
  const [dataset, setDataset] = useState<QuantDataset | null>(null)
  const [backtests, setBacktests] = useState<QuantBacktest[]>([])
  const [busy, setBusy] = useState(false)
  const [msg, setMsg] = useState<string | null>(null)

  const reload = () => {
    api.quantSummary().then(setData).catch(() => {})
    api.quantDataset().then(setDataset).catch(() => {})
    api.quantBacktests().then((r) => setBacktests(r.backtests)).catch(() => {})
  }
  useEffect(reload, [])

  const train = async () => {
    setBusy(true); setMsg(null)
    try {
      const out = await api.quantTrain()
      setMsg(`Treino: ${JSON.stringify(out.status ?? out)}`)
      reload()
    } catch (e) {
      setMsg(`Erro: ${e instanceof Error ? e.message : String(e)}`)
    } finally {
      setBusy(false)
    }
  }

  const promote = async (id: number) => {
    setBusy(true); setMsg(null)
    try {
      const r = await api.quantPromote(id)
      setMsg(r.approved ? 'Modelo aprovado.' : `Reprovado nos gates: ${r.reasons.join(', ')}`)
      reload()
    } catch (e) {
      setMsg(`Erro: ${e instanceof Error ? e.message : String(e)}`)
    } finally {
      setBusy(false)
    }
  }

  const models = data?.models ?? []

  return (
    <div>
      <Section
        title="Quant Lab"
        right={
          <button
            onClick={train}
            disabled={busy}
            className="px-3 py-1.5 text-[13px] rounded bg-accent/20 text-accent border border-accent/30 hover:bg-accent/30 disabled:opacity-50"
          >
            Treinar agora
          </button>
        }
      >
        {msg && <p className="text-[13px] text-muted mb-3">{msg}</p>}
        {dataset && (
          <div className="grid grid-cols-2 md:grid-cols-4 gap-3 mb-4 text-[13px]">
            <div className="bg-panel border border-border rounded p-3">
              <div className="text-muted text-xs">Candidatos</div>
              <div className="text-lg font-mono">{dataset.candidates}</div>
            </div>
            <div className="bg-panel border border-border rounded p-3">
              <div className="text-muted text-xs">Rotulados</div>
              <div className="text-lg font-mono">{dataset.labeled}</div>
            </div>
            <div className="bg-panel border border-border rounded p-3">
              <div className="text-muted text-xs">Outcomes</div>
              <div className="text-lg font-mono">
                {Object.entries(dataset.outcomes)
                  .map(([k, v]) => `${k}:${v}`).join(' ') || '—'}
              </div>
            </div>
            <div className="bg-panel border border-border rounded p-3">
              <div className="text-muted text-xs">Mín. p/ treinar</div>
              <div className="text-lg font-mono">{dataset.min_train_samples}</div>
            </div>
          </div>
        )}
        {models.length === 0 && backtests.length === 0 && (
          <EmptyState
            title="Sem dados de aprendizado ainda"
            detail="Candidatos avaliados pelo Match Engine recebem labels triple-barrier (TP/SL/horizonte) conforme amadurecem. Com amostra suficiente, o walk-forward mede AUC/Brier out-of-sample — sem lookahead e sem promover modelo que não bata o baseline."
          />
        )}
      </Section>

      {models.length > 0 && (
        <Section title="Modelos">
          <div className="bg-panel border border-border rounded overflow-hidden">
            <table className="w-full text-[13px]">
              <thead>
                <tr className="text-left text-muted border-b border-border">
                  <th className="px-4 py-2 font-normal">Nome</th>
                  <th className="px-4 py-2 font-normal">AUC OOS</th>
                  <th className="px-4 py-2 font-normal">Brier OOS</th>
                  <th className="px-4 py-2 font-normal">OOS n</th>
                  <th className="px-4 py-2 font-normal">Status</th>
                  <th className="px-4 py-2 font-normal"></th>
                </tr>
              </thead>
              <tbody>
                {models.map((m) => (
                  <tr key={m.id} className="border-b border-border/50 last:border-0">
                    <td className="px-4 py-2">{m.name}#{m.id}</td>
                    <td className="px-4 py-2 font-mono">{fmt(m.metrics?.auc_oos, 3)}</td>
                    <td className="px-4 py-2 font-mono">{fmt(m.metrics?.brier_oos, 3)}</td>
                    <td className="px-4 py-2 font-mono">{fmt(m.metrics?.oos_n, 0)}</td>
                    <td className="px-4 py-2"><StatusPill state={m.status} /></td>
                    <td className="px-4 py-2 text-right">
                      {m.status === 'candidate' && (
                        <button
                          onClick={() => promote(m.id)}
                          disabled={busy}
                          className="px-2 py-1 text-xs rounded border border-border hover:bg-panel2 disabled:opacity-50"
                        >
                          Promover
                        </button>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Section>
      )}

      {backtests.length > 0 && (
        <Section title="Backtests (walk-forward replay)">
          <div className="bg-panel border border-border rounded overflow-hidden">
            <table className="w-full text-[13px]">
              <thead>
                <tr className="text-left text-muted border-b border-border">
                  <th className="px-4 py-2 font-normal">ID</th>
                  <th className="px-4 py-2 font-normal">Modelo</th>
                  <th className="px-4 py-2 font-normal">Entradas</th>
                  <th className="px-4 py-2 font-normal">PnL total</th>
                  <th className="px-4 py-2 font-normal">Baseline</th>
                  <th className="px-4 py-2 font-normal">P(lucro&gt;0)</th>
                  <th className="px-4 py-2 font-normal">Status</th>
                </tr>
              </thead>
              <tbody>
                {backtests.map((b) => {
                  const r = (b.metrics?.replay ?? {}) as Record<string, unknown>
                  const bl = (r?.baseline_always_enter ?? {}) as Record<string, unknown>
                  const mc = (r?.monte_carlo ?? {}) as Record<string, unknown>
                  return (
                    <tr key={b.id} className="border-b border-border/50 last:border-0">
                      <td className="px-4 py-2 font-mono">#{b.id}</td>
                      <td className="px-4 py-2 font-mono">{b.model_version_id ?? '—'}</td>
                      <td className="px-4 py-2 font-mono">{fmt(r?.n_entries, 0)}</td>
                      <td className="px-4 py-2 font-mono">{fmt(r?.total_pnl_usd)}</td>
                      <td className="px-4 py-2 font-mono">{fmt(bl?.total_pnl_usd)}</td>
                      <td className="px-4 py-2 font-mono">{fmt(mc?.p_total_positive, 2)}</td>
                      <td className="px-4 py-2"><StatusPill state={b.status} /></td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>
        </Section>
      )}
    </div>
  )
}
