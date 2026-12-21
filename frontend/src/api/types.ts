/** Wire DTOs mirroring backend/api/schemas.py. Timestamps are epoch seconds UTC. */

export type Side = "long" | "short";
export type OrderType = "market" | "limit" | "stop";
export type StepUnit = "base" | "view";

export interface HealthOut {
  status: string;
  version: string;
}

export interface SymbolSpec {
  contract_size: number;
  tick_size: number;
  decimals: number;
  lot_step: number;
  min_lot: number;
  max_lot: number;
  spread: number;
  leverage: number;
}

export interface SymbolInfo {
  symbol: string;
  timeframe_s: number;
  rows: number;
  first_ts: number;
  last_ts: number;
  spec: SymbolSpec;
}

export interface Candle {
  t: number;
  o: number;
  h: number;
  l: number;
  c: number;
  v: number;
}

export interface Account {
  balance: number;
  equity: number;
  floating_pnl: number;
  realized_pnl: number;
  used_margin: number;
  free_margin: number;
  margin_level: number | null;
}

export interface Position {
  id: number;
  side: Side;
  qty: number;
  entry_price: number;
  entry_ts: number;
  sl: number | null;
  tp: number | null;
  commission_paid: number;
  risk_amount: number;
  mae: number;
  mfe: number;
  margin: number;
}

export interface Order {
  id: number;
  side: Side;
  type: OrderType;
  qty: number;
  price: number | null;
  sl: number | null;
  tp: number | null;
  placed_ts: number;
  risk_pct: number | null;
}

export type PendingOrder = Order;

export interface PreviewResult {
  qty: number;
  risk_amount: number;
  reward_amount: number | null;
  rr: number | null;
  margin: number;
  valid: boolean;
  reason: string | null;
}

export interface OrderDraft {
  side: Side;
  type: OrderType;
  entry: number;
  sl: number | null;
  tp: number | null;
  riskPct: number;
}

export interface OrderRequest {
  side: Side;
  type: OrderType;
  entry_price?: number | null;
  sl?: number | null;
  tp?: number | null;
  risk_pct?: number | null;
  qty?: number | null;
}

export interface OrderPatch {
  price?: number | null;
  sl?: number | null;
  tp?: number | null;
}

export interface PositionPatch {
  sl?: number | null;
  tp?: number | null;
}

export interface OrderResult {
  order: PendingOrder | null;
  fill: Fill | null;
  state: SessionState;
}

export interface OrderState {
  order: PendingOrder;
  state: SessionState;
}

export interface StateOnly {
  state: SessionState;
}

export interface TradeCloseResult {
  trade: Trade;
  state: SessionState;
}

export interface PositionState {
  position: Position;
  state: SessionState;
}

export interface JumpRequest {
  to_ts: number;
}

export interface Fill {
  order_id: number | null;
  position_id: number;
  side: Side;
  qty: number;
  price: number;
  ts: number;
  kind: string;
}

export interface Trade {
  id: number;
  side: Side;
  qty: number;
  entry_ts: number;
  entry_price: number;
  exit_ts: number;
  exit_price: number;
  exit_reason: string;
  pnl_gross: number;
  commission: number;
  pnl_net: number;
  r_multiple: number | null;
  risk_amount: number;
  mae: number;
  mfe: number;
  bars_held: number;
}

export interface ReplayEvent {
  type: string;
  ts: number;
  payload: Record<string, unknown>;
}

export type EngineEvent = ReplayEvent;

export interface SessionState {
  session_id: string;
  symbol: string;
  base_tf_s: number;
  view_tf_s: number;
  cursor_ts: number;
  finished: boolean;
  market_session: string;
  account: Account;
  positions: Position[];
  pending_orders: Order[];
}

export interface StepResponse {
  cursor_ts: number;
  advanced: number;
  finished: boolean;
  candle: Candle | null;
  new_closed: Candle[];
  truncated: boolean;
  events: ReplayEvent[];
  account: Account;
  positions: Position[];
  pending_orders: Order[];
  partial: boolean;
}

export interface CandleList {
  candles: Candle[];
  has_more: boolean;
}

export interface CreateSessionRequest {
  symbol: string;
  start_ts: number | string;
  view_tf?: string;
  initial_balance?: number;
  leverage?: number | null;
}

export interface StepRequest {
  n?: number;
  unit?: StepUnit;
}

export interface ViewTfPatch {
  view_tf: string;
}

export interface ApiErrorBody {
  detail: string;
  code: string;
}

export interface JournalSession {
  id: string;
  symbol: string;
  start_ts: number;
  initial_balance: number;
  created_at: number;
  trade_count: number;
  net_pnl: number;
}

export interface JournalTrade {
  id: number;
  session_id: string;
  engine_trade_id: number;
  symbol: string;
  side: Side;
  qty: number;
  entry_ts: number;
  entry_price: number;
  exit_ts: number;
  exit_price: number;
  exit_reason: string;
  pnl_gross: number;
  commission: number;
  pnl_net: number;
  r_multiple: number | null;
  risk_amount: number;
  mae: number;
  mfe: number;
  bars_held: number;
  notes: string;
  tags: string[];
}

export interface JournalTradeList {
  items: JournalTrade[];
  total: number;
}

export interface JournalTradePatch {
  notes?: string;
  tags?: string[];
}

export interface SideStats {
  trades: number;
  win_rate: number;
  net_pnl: number;
}

export interface JournalStats {
  trades: number;
  wins: number;
  losses: number;
  win_rate: number;
  net_pnl: number;
  gross_profit: number;
  gross_loss: number;
  profit_factor: number | null;
  expectancy: number;
  avg_win: number;
  avg_loss: number;
  avg_r: number | null;
  best_trade: number;
  worst_trade: number;
  max_drawdown_abs: number;
  max_drawdown_pct: number;
  max_consecutive_wins: number;
  max_consecutive_losses: number;
  avg_bars_held: number;
  long_stats: SideStats;
  short_stats: SideStats;
}

export interface EquityPoint {
  t: number;
  equity: number;
  balance: number;
  dd_pct: number;
}

export interface JournalEquity {
  points: EquityPoint[];
}
