/** Typed REST client for the FastAPI backend. */

import type {
  ApiErrorBody,
  CandleList,
  CreateSessionRequest,
  JournalEquity,
  JournalSession,
  JournalStats,
  JournalTrade,
  JournalTradeList,
  JournalTradePatch,
  HealthOut,
  JumpRequest,
  OrderPatch,
  OrderRequest,
  OrderResult,
  OrderState,
  PositionPatch,
  PositionState,
  PreviewResult,
  SessionState,
  StateOnly,
  StepRequest,
  StepResponse,
  SymbolInfo,
  TradeCloseResult,
  ViewTfPatch,
} from "./types";

export class ApiError extends Error {
  readonly status: number;
  readonly code: string;

  constructor(status: number, code: string, detail: string) {
    super(detail);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
  }
}

export function apiErrorMessage(error: unknown): string {
  if (error instanceof Error) return error.message;
  return "Unexpected error";
}

function apiBase(): string {
  const configured = import.meta.env.VITE_API_BASE as string | undefined;
  if (!configured) return "";
  return configured.replace(/\/+$/, "");
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null;
}

function isErrorBody(value: unknown): value is ApiErrorBody {
  return (
    isRecord(value) &&
    typeof value.detail === "string" &&
    typeof value.code === "string"
  );
}

async function readError(response: Response): Promise<ApiError> {
  let detail = response.statusText || `Request failed with ${response.status}`;
  let code = "http_error";
  try {
    const body: unknown = await response.json();
    if (isErrorBody(body)) {
      detail = body.detail;
      code = body.code;
    } else if (isRecord(body) && typeof body.detail === "string") {
      detail = body.detail;
    }
  } catch {
    // Non-JSON error body; keep the status-based fallback.
  }
  return new ApiError(response.status, code, detail);
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const headers: Record<string, string> = { Accept: "application/json" };
  if (init?.body !== undefined) headers["Content-Type"] = "application/json";
  const response = await fetch(`${apiBase()}${path}`, { ...init, headers });
  if (!response.ok) throw await readError(response);
  if (response.status === 204) return undefined as T;
  return (await response.json()) as T;
}

export function listJournalSessions(): Promise<JournalSession[]> {
  return request<JournalSession[]>("/api/journal/sessions");
}

export interface ListJournalTradesParams {
  sessionId?: string;
  symbol?: string;
  limit?: number;
  offset?: number;
  sort?: "exit_ts" | "entry_ts" | "pnl_net";
  order?: "asc" | "desc";
}

export function listJournalTrades(
  params: ListJournalTradesParams = {},
): Promise<JournalTradeList> {
  const query = new URLSearchParams();
  if (params.sessionId) query.set("session_id", params.sessionId);
  if (params.symbol) query.set("symbol", params.symbol);
  query.set("limit", String(params.limit ?? 100));
  query.set("offset", String(params.offset ?? 0));
  query.set("sort", params.sort ?? "exit_ts");
  query.set("order", params.order ?? "desc");
  return request<JournalTradeList>(`/api/journal/trades?${query.toString()}`);
}

export function getJournalTrade(id: number): Promise<JournalTrade> {
  return request<JournalTrade>(`/api/journal/trades/${id}`);
}

export function patchJournalTrade(
  id: number,
  body: JournalTradePatch,
): Promise<JournalTrade> {
  return request<JournalTrade>(`/api/journal/trades/${id}`, {
    method: "PATCH",
    body: JSON.stringify(body),
  });
}

export interface JournalStatsParams {
  sessionId?: string;
  symbol?: string;
}

export function getJournalStats(
  params: JournalStatsParams = {},
): Promise<JournalStats> {
  const query = new URLSearchParams();
  if (params.sessionId) query.set("session_id", params.sessionId);
  if (params.symbol) query.set("symbol", params.symbol);
  const suffix = query.toString();
  return request<JournalStats>(
    `/api/journal/stats${suffix ? `?${suffix}` : ""}`,
  );
}

export function getJournalEquity(params: {
  sessionId?: string;
  maxPoints?: number;
}): Promise<JournalEquity> {
  const query = new URLSearchParams();
  if (params.sessionId) query.set("session_id", params.sessionId);
  query.set("max_points", String(params.maxPoints ?? 1500));
  return request<JournalEquity>(`/api/journal/equity?${query.toString()}`);
}

export function journalExportUrl(sessionId?: string): string {
  const query = new URLSearchParams();
  if (sessionId) query.set("session_id", sessionId);
  const suffix = query.toString();
  return `${apiBase()}/api/journal/export.csv${suffix ? `?${suffix}` : ""}`;
}

export function getHealth(): Promise<HealthOut> {
  return request<HealthOut>("/api/health");
}

export function listSymbols(): Promise<SymbolInfo[]> {
  return request<SymbolInfo[]>("/api/symbols");
}

export function createSession(body: CreateSessionRequest): Promise<SessionState> {
  return request<SessionState>("/api/sessions", {
    method: "POST",
    body: JSON.stringify(body),
  });
}

export function getSession(sessionId: string): Promise<SessionState> {
  return request<SessionState>(`/api/sessions/${encodeURIComponent(sessionId)}`);
}

export function deleteSession(sessionId: string): Promise<void> {
  return request<void>(`/api/sessions/${encodeURIComponent(sessionId)}`, {
    method: "DELETE",
  });
}

export interface GetCandlesParams {
  limit?: number;
  before?: number;
}

export function getCandles(
  sessionId: string,
  params: GetCandlesParams = {},
  signal?: AbortSignal,
): Promise<CandleList> {
  const query = new URLSearchParams();
  query.set("limit", String(params.limit ?? 500));
  if (params.before !== undefined) query.set("before", String(params.before));
  const path = `/api/sessions/${encodeURIComponent(sessionId)}/candles?${query.toString()}`;
  return request<CandleList>(path, { signal });
}

export function stepSession(
  sessionId: string,
  body: StepRequest = {},
): Promise<StepResponse> {
  return request<StepResponse>(
    `/api/sessions/${encodeURIComponent(sessionId)}/step`,
    { method: "POST", body: JSON.stringify(body) },
  );
}

export function patchSession(
  sessionId: string,
  body: ViewTfPatch,
): Promise<SessionState> {
  return request<SessionState>(`/api/sessions/${encodeURIComponent(sessionId)}`, {
    method: "PATCH",
    body: JSON.stringify(body),
  });
}

export function jump(
  sessionId: string,
  body: JumpRequest,
): Promise<StepResponse> {
  return request<StepResponse>(
    `/api/sessions/${encodeURIComponent(sessionId)}/jump`,
    { method: "POST", body: JSON.stringify(body) },
  );
}

export function previewOrder(
  sessionId: string,
  body: OrderRequest,
  signal?: AbortSignal,
): Promise<PreviewResult> {
  return request<PreviewResult>(
    `/api/sessions/${encodeURIComponent(sessionId)}/orders/preview`,
    { method: "POST", body: JSON.stringify(body), signal },
  );
}

export function placeOrder(
  sessionId: string,
  body: OrderRequest,
): Promise<OrderResult> {
  return request<OrderResult>(
    `/api/sessions/${encodeURIComponent(sessionId)}/orders`,
    { method: "POST", body: JSON.stringify(body) },
  );
}

export function modifyOrder(
  sessionId: string,
  orderId: number,
  body: OrderPatch,
): Promise<OrderState> {
  return request<OrderState>(
    `/api/sessions/${encodeURIComponent(sessionId)}/orders/${orderId}`,
    { method: "PATCH", body: JSON.stringify(body) },
  );
}

export function cancelOrder(
  sessionId: string,
  orderId: number,
): Promise<StateOnly> {
  return request<StateOnly>(
    `/api/sessions/${encodeURIComponent(sessionId)}/orders/${orderId}`,
    { method: "DELETE" },
  );
}

export function closePosition(
  sessionId: string,
  positionId: number,
): Promise<TradeCloseResult> {
  return request<TradeCloseResult>(
    `/api/sessions/${encodeURIComponent(sessionId)}/positions/${positionId}/close`,
    { method: "POST" },
  );
}

export function modifyPosition(
  sessionId: string,
  positionId: number,
  body: PositionPatch,
): Promise<PositionState> {
  return request<PositionState>(
    `/api/sessions/${encodeURIComponent(sessionId)}/positions/${positionId}`,
    { method: "PATCH", body: JSON.stringify(body) },
  );
}
