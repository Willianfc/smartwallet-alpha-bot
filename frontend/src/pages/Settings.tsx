import { useEffect, useState } from 'react'
import { api, getToken, setToken, SettingsResponse } from '../api/client'
import { Section, StatusPill } from '../components/common'

const GROUP_LABELS: Record<string, string> = {
  capital: 'Capital',
  exits: 'Take Profit / Stop Loss',
  match: 'Match Engine',
  risk: 'Gestão de risco',
  scanner: 'Scanner',
  execution: 'Execução',
  general: 'Geral',
}

export default function Settings() {
  const [data, setData] = useState<SettingsResponse | null>(null)
  const [token, setTok] = useState(getToken())
  const [msg, setMsg] = useState<string | null>(null)
  const [armPhrase, setArmPhrase] = useState('')
  const [armError, setArmError] = useState<string | null>(null)

  const load = () => api.settings().then(setData).catch((e) => setMsg(String(e)))
  useEffect(() => { load() }, [])

  const save = async (key: string, raw: string, type: string) => {
    try {
      const value = type === 'bool' ? raw === 'true' : type === 'json' ? JSON.parse(raw) : type === 'str' ? raw : Number(raw)
      await api.updateSetting(key, value)
      setMsg(`✓ ${key} atualizado`)
      load()
    } catch (e) {
      setMsg(`✗ ${key}: ${e}`)
    }
  }

  const groups = data
    ? Object.entries(data.settings).reduce<Record<string, [string, typeof data.settings[string]][]>>((acc, [k, v]) => {
        ;(acc[v.group] ??= []).push([k, v])
        return acc
      }, {})
    : {}

  return (
    <div>
      <Section title="Autenticação local">
        <div className="bg-panel border border-border rounded p-4 flex gap-3 items-center">
          <input
            type="password"
            value={token}
            onChange={(e) => setTok(e.target.value)}
            placeholder="X-API-Token (ver log de boot do backend se API_TOKEN vazia)"
            className="flex-1 bg-base border border-border rounded px-3 py-1.5 text-sm font-mono"
          />
          <button
            onClick={() => { setToken(token); setMsg('Token salvo localmente'); load() }}
            className="bg-accent/20 text-accent px-4 py-1.5 rounded text-sm hover:bg-accent/30"
          >
            Salvar
          </button>
        </div>
        {msg && <div className="text-xs text-muted mt-2 font-mono">{msg}</div>}
      </Section>

      {Object.entries(GROUP_LABELS).map(([g, label]) =>
        groups[g] ? (
          <Section key={g} title={label}>
            <div className="bg-panel border border-border rounded divide-y divide-border/50">
              {groups[g].map(([key, s]) => (
                <SettingRow key={key} name={key} value={s.value} type={s.value_type} onSave={save} />
              ))}
            </div>
          </Section>
        ) : null,
      )}

      <Section title="Segredos (somente status — valores nunca exibidos)">
        <div className="bg-panel border border-border rounded p-4 grid grid-cols-2 md:grid-cols-3 gap-3">
          {data && Object.entries(data.secrets_configured).map(([k, configured]) => (
            <div key={k} className="flex items-center justify-between text-sm">
              <span className="font-mono text-xs text-muted">{k}</span>
              <StatusPill state={configured ? 'ok' : 'not_configured'} />
            </div>
          ))}
        </div>
        <p className="text-xs text-muted mt-2">
          Segredos são configurados no arquivo .env e em SECRETS_DIR — nunca nesta tela e nunca no banco.
        </p>
      </Section>

      <Section title="Execução real (US$20 — carteira dedicada)">
        <div className="bg-panel border border-border rounded p-4 space-y-3">
          <div className="flex gap-6 text-sm">
            <span className="text-muted">ENABLE_REAL_TRADING: <StatusPill state={data?.real_trading.env_enabled ? 'ok' : 'not_configured'} /></span>
            <span className="text-muted">Keypair: <StatusPill state={data?.real_trading.keypair_configured ? 'ok' : 'not_configured'} /></span>
            <span className="text-muted">Armada: <StatusPill state={data?.real_trading.armed ? 'real' : 'closed'} /></span>
          </div>
          <div className="flex gap-3 items-center">
            <input
              value={armPhrase}
              onChange={(e) => setArmPhrase(e.target.value)}
              placeholder='Digite "ARMAR EXECUCAO REAL" para confirmar'
              className="flex-1 bg-base border border-down/40 rounded px-3 py-1.5 text-sm font-mono"
            />
            <button
              onClick={async () => {
                setArmError(null)
                try { await api.armReal(armPhrase); load() } catch (e) { setArmError(String(e)) }
              }}
              className="bg-down/20 text-down px-4 py-1.5 rounded text-sm hover:bg-down/30"
            >
              Armar
            </button>
            <button
              onClick={async () => { await api.disarmReal().catch(() => {}); load() }}
              className="bg-muted/20 text-muted px-4 py-1.5 rounded text-sm hover:bg-muted/30"
            >
              Desarmar
            </button>
          </div>
          {armError && <div className="text-down text-xs font-mono">{armError}</div>}
          <p className="text-xs text-muted">
            Desarma automaticamente a cada reinício do backend. Requer ENABLE_REAL_TRADING=true,
            keypair configurada e execution_mode=real. Só entre em real após o Go/No-Go do plano.
          </p>
        </div>
      </Section>

      <Section title="Sistema">
        <button
          onClick={async () => {
            try { const r = await api.backup(); setMsg(`Backup: ${r.backup} (integridade: ${r.integrity_ok ? 'ok' : 'FALHOU'})`) }
            catch (e) { setMsg(`Backup falhou: ${e}`) }
          }}
          className="bg-accent/20 text-accent px-4 py-1.5 rounded text-sm hover:bg-accent/30"
        >
          Criar backup do banco agora
        </button>
      </Section>
    </div>
  )
}

function SettingRow({ name, value, type, onSave }: {
  name: string
  value: unknown
  type: string
  onSave: (key: string, raw: string, type: string) => void
}) {
  const [raw, setRaw] = useState(String(value ?? ''))
  useEffect(() => setRaw(String(value ?? '')), [value])

  return (
    <div className="flex items-center gap-3 px-4 py-2">
      <span className="flex-1 font-mono text-xs text-gray-300">{name}</span>
      {type === 'bool' ? (
        <select
          value={raw}
          onChange={(e) => { setRaw(e.target.value); onSave(name, e.target.value, type) }}
          className="bg-base border border-border rounded px-2 py-1 text-xs font-mono"
        >
          <option value="true">true</option>
          <option value="false">false</option>
        </select>
      ) : (
        <>
          <input
            value={raw}
            onChange={(e) => setRaw(e.target.value)}
            className="w-32 bg-base border border-border rounded px-2 py-1 text-xs font-mono text-right"
          />
          <button
            onClick={() => onSave(name, raw, type)}
            className="text-accent text-xs hover:underline"
          >
            salvar
          </button>
        </>
      )}
      <span className="text-muted text-[10px] font-mono w-10">{type}</span>
    </div>
  )
}
