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
