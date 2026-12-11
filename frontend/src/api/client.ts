// Cliente HTTP da API. Token local fica em localStorage (somente localhost).

const TOKEN_KEY = 'swab_api_token'

export function getToken(): string {
  return localStorage.getItem(TOKEN_KEY) ?? ''
}
export function setToken(t: string) {
  localStorage.setItem(TOKEN_KEY, t)
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(path, {
    ...init,
    headers: {
      'Content-Type': 'application/json',
      'X-API-Token': getToken(),
      ...(init?.headers ?? {}),
    },
  })
  if (!res.ok) {
    const body = await res.json().catch(() => ({}))
    throw new ApiError(res.status, body.detail ?? res.statusText)
  }
  return res.json() as Promise<T>
}

export class ApiError extends Error {
  status: number
  constructor(status: number, message: string) {
    super(message)
    this.status = status
  }
}

export const api = {
  health: () => request<Health>('/api/health'),
  overview: () => request<Overview>('/api/overview'),
  settings: () => request<SettingsResponse>('/api/settings'),
  updateSetting: (key: string, value: unknown) =>
    request(`/api/settings/${key}`, { method: 'PUT', body: JSON.stringify({ value }) }),
  systemLogs: (level?: string) =>
    request<{ items: LogItem[] }>(`/api/system-logs${level ? `?level=${level}` : ''}`),
  alerts: () => request<{ items: AlertItem[] }>('/api/alerts'),
  auditLog: () => request<{ items: AuditItem[] }>('/api/audit-log'),
  tokens: () => request<{ items: TokenRow[] }>('/api/tokens'),
  walletRanking: () => request<{ items: WalletRank[] }>('/api/wallets/ranking'),
  walletDetail: (address: string) => request<WalletDetail>(`/api/wallets/${address}`),
  wallets: (status?: string) =>
    request<{ items: WalletRow[]; total: number }>(`/api/wallets${status ? `?status=${status}` : ''}`),
  walletClusters: () => request<{ items: WalletCluster[] }>('/api/wallets/clusters'),
  walletWatch: (address: string, reason?: string) =>
    request<{ ok: boolean; status: string }>(
      `/api/wallets/${address}/watch${reason ? `?reason=${encodeURIComponent(reason)}` : ''}`,
      { method: 'POST' },
    ),
  matches: () => request<{ items: MatchRow[] }>('/api/matches'),
  positions: () => request<{ items: PositionRow[] }>('/api/positions'),
  trades: () => request<{ items: TradeRow[] }>('/api/trades'),
  orders: () => request<{ items: OrderRow[] }>('/api/orders'),
  quantSummary: () => request<QuantSummary>('/api/quant/summary'),
  quantDataset: () => request<QuantDataset>('/api/quant/dataset'),
  quantBacktests: () => request<{ backtests: QuantBacktest[] }>('/api/quant/backtests'),
  quantTrain: () => request<Record<string, unknown>>('/api/quant/train', { method: 'POST' }),
  quantPromote: (modelId: number) =>
    request<{ approved: boolean; reasons: string[]; model_status: string }>(
      `/api/quant/models/${modelId}/promote`, { method: 'POST' }),
  backup: () => request<{ backup: string; integrity_ok: boolean }>('/api/system/backup', { method: 'POST' }),
  armReal: (phrase: string) =>
    request<{ armed: boolean }>('/api/execution/arm', {
      method: 'POST',
      body: JSON.stringify({ confirm_phrase: phrase }),
    }),
  disarmReal: () => request<{ armed: boolean }>('/api/execution/disarm', { method: 'POST' }),
  setBotState: (scannerPaused: boolean) =>
    request('/api/bot/state', { method: 'POST', body: JSON.stringify({ scanner_paused: scannerPaused }) }),
}

export interface IntegrationStatus {
  name: string
  state: string
  requires: string
  notes: string
}

export interface Health {
  status: string
  version: string
  uptime_s: number
  time_utc: string
  clock_skew_ms: number
  db: { ok: boolean; path: string }
  data_dir: string
  disk_free_gb: number | null
  mode: string
  real_trading_armed: boolean
  auth_configured: boolean
  integrations: IntegrationStatus[]
}

export interface Overview {
  capital_authorized_usd: number
  position_size_usd: number
  execution_mode: string
  real_armed: boolean
  scanner_paused: boolean
  open_positions: number
  open_mints: string[]
  total_trades: number
  closed_trades: number
  wins: number
  losses: number
  win_rate: number | null
  realized_pnl_usd: number | null
  unrealized_pnl_usd: number | null
  tokens_tracked: number
  wallets_tracked: number
  open_alerts: number
  log_lines: number
}

export interface SettingEntry {
  value: unknown
  value_type: string
  group: string
  updated_ms: number
}

export interface SettingsResponse {
  settings: Record<string, SettingEntry>
  secrets_configured: Record<string, boolean>
  execution_mode: string
  real_trading: { env_enabled: boolean; armed: boolean; keypair_configured: boolean }
}

export interface LogItem {
  id: number
  ts: number
  level: string
  logger: string
  message: string
  context: Record<string, unknown> | null
}

export interface AlertItem {
  id: number
  ts: number
  level: string
  code: string
  message: string
  acked: boolean
}

export interface AuditItem {
  id: number
  ts: number
  actor: string
  action: string
  subject: string
  old_value: string
  new_value: string
}

export interface TokenRow {
  mint: string
  symbol: string | null
  name: string | null
  origin: string | null
  status: string
  first_seen_ms: number
  price_usd: number | null
  liquidity_usd: number | null
  volume_m5: number | null
  mcap_usd: number | null
  buys_m5: number | null
  sells_m5: number | null
}

export interface WalletRank {
  wallet: string
  status?: string
  score: number | null
  rank: number | null
  ts: number
  metrics: Record<string, unknown> | null
}

export interface WalletRow {
  id: number
  address: string
  label: string | null
  source: string | null
  is_bot: boolean
  bot_reason: string | null
  status: string
  first_seen_ms: number
  rank: number | null
  score: number | null
  metrics: Record<string, unknown> | null
}

export interface WalletCluster {
  id: number
  method: string
  members: number[] | null
  created_ms: number
  evidence: { size?: number; edge_count?: number; n_eff?: number } | null
}

export interface WalletPosition {
  mint: string
  status: string
  opened_ms: number
  closed_ms: number | null
  qty_open: number
  cost_basis_sol: number | null
  cost_basis_known: boolean
  realized_pnl_sol: number | null
}

export interface WalletTradeRow {
  ts: number
  signature: string
  mint: string
  side: string
  token_amount: number | null
  sol_amount: number | null
  usd_value: number | null
}

export interface WalletTiming {
  mint: string
  buy_ts: number
  price_at_buy: number | null
  price_before: number | null
  mfe: number | null
  mae: number | null
  timing_lambda: number | null
  excess_returns: Record<string, number> | null
  entry_delay_ms: number | null
  timing_vs_low_ms: number | null
}

export interface WalletDetail {
  wallet: {
    id: number
    address: string
    label: string | null
    source: string | null
    is_bot: boolean
    bot_reason: string | null
    status: string
    first_seen_ms: number
  } | null
  metrics: Record<string, unknown> | null
  rank: { rank: number; score: number } | null
  labels: { label: string; source: string; evidence: Record<string, unknown> | null }[]
  positions: WalletPosition[]
  trades: WalletTradeRow[]
  timing: WalletTiming[]
  relationships: { a: number; b: number; type: string; score: number | null; independence: number | null }[]
  events: { ts: number; mint: string; type: string; signature: string | null; detection_lag_ms: number | null }[]
}

export interface MatchRow {
  id: number
  mint: string
  ts: number
  state: string
  coin_score: number | null
  trader_score_avg: number | null
  n_eff: number | null
  signal_score: number | null
  p_tp: number | null
  ev_net_usd: number | null
  reasons: Record<string, unknown> | null
}

export interface PositionRow {
  id: number
  mode: string
  mint: string
  opened_ms: number
  qty_open: number
  cost_usd: number | null
  tp_price_usd: number | null
  sl_price_usd: number | null
  state: string
}

export interface TradeRow {
  id: number
  ts: number
  mode: string
  side: string
  mint: string
  qty: number | null
  price_usd: number | null
  usd_amount: number | null
  signature: string | null
  reasons: Record<string, unknown> | null
}

export interface OrderRow {
  id: number
  mode: string
  side: string
  mint: string
  state: string
  amount_in_usd: number | null
  error: string | null
}

export interface QuantSummary {
  has_data: boolean
  models: { id: number; name: string; algorithm: string; status: string; metrics: Record<string, unknown> | null }[]
  backtests: { id: number; ts: number; status: string; metrics: Record<string, unknown> | null }[]
  note: string
}

export interface QuantDataset {
  candidates: number
  labeled: number
  outcomes: Record<string, number>
  min_train_samples: number
}

export interface QuantBacktest {
  id: number
  ts: number
  status: string
  model_version_id: number | null
  config: Record<string, unknown> | null
  metrics: Record<string, unknown> | null
}
