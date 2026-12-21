/** WebSocket transport for autoplay frames. One socket per active session. */

import type { StepResponse, StepUnit } from "./types";

export type ReplaySocketState = "connecting" | "open" | "closed" | "reconnecting";

export interface ReplaySocketHandlers {
  onFrame: (frame: StepResponse) => void;
  onPaused?: () => void;
  onFinished?: () => void;
  onError?: (detail: string) => void;
  onConnectionChange?: (state: ReplaySocketState) => void;
}

const MAX_RECONNECT_ATTEMPTS = 5;
const BASE_RECONNECT_DELAY_MS = 500;
const MAX_RECONNECT_DELAY_MS = 8_000;

function buildSocketUrl(sessionId: string): string {
  const configured = (import.meta.env.VITE_WS_BASE as string | undefined)?.trim();
  const path = `/ws/sessions/${encodeURIComponent(sessionId)}`;
  if (configured) return `${configured.replace(/\/+$/, "")}${path}`;
  const protocol = window.location.protocol === "https:" ? "wss:" : "ws:";
  return `${protocol}//${window.location.host}${path}`;
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null;
}

export class ReplaySocket {
  private socket: WebSocket | null = null;
  private reconnectTimer: number | null = null;
  private reconnectAttempts = 0;
  private intentionallyClosed = false;
  private playing = false;
  private barsPerSec = 10;
  private unit: StepUnit = "base";

  constructor(
    private readonly sessionId: string,
    private readonly handlers: ReplaySocketHandlers,
  ) {}

  connect(): void {
    if (this.intentionallyClosed) return;
    if (
      this.socket &&
      (this.socket.readyState === WebSocket.OPEN ||
        this.socket.readyState === WebSocket.CONNECTING)
    ) {
      return;
    }
    this.clearReconnectTimer();
    this.handlers.onConnectionChange?.("connecting");
    let ws: WebSocket;
    try {
      ws = new WebSocket(buildSocketUrl(this.sessionId));
    } catch {
      this.handlers.onError?.("Unable to open realtime connection");
      return;
    }
    this.socket = ws;
    ws.onopen = () => this.handleOpen(ws);
    ws.onmessage = (event) => this.handleMessage(ws, event.data);
    ws.onerror = () => {
      // The close event that follows drives reconnect/error reporting.
    };
    ws.onclose = (event) => this.handleClose(ws, event.code);
  }

  play(unit: StepUnit = "base", barsPerSec = this.barsPerSec): void {
    if (this.intentionallyClosed) return;
    if (!Number.isFinite(barsPerSec) || barsPerSec <= 0) return;
    this.unit = unit;
    this.barsPerSec = barsPerSec;
    this.playing = true;
    const ws = this.socket;
    if (!ws || ws.readyState === WebSocket.CLOSED || ws.readyState === WebSocket.CLOSING) {
      this.reconnectAttempts = 0;
      this.connect();
      return;
    }
    if (ws.readyState === WebSocket.OPEN) this.sendPlay(ws);
  }

  pause(): void {
    this.playing = false;
    this.sendJson({ action: "pause" });
  }

  setSpeed(barsPerSec: number): void {
    if (!Number.isFinite(barsPerSec) || barsPerSec <= 0) return;
    this.barsPerSec = barsPerSec;
    this.sendJson({ action: "set_speed", bars_per_sec: barsPerSec });
  }

  close(): void {
    this.intentionallyClosed = true;
    this.playing = false;
    this.clearReconnectTimer();
    const ws = this.socket;
    this.socket = null;
    if (!ws) return;
    ws.onopen = null;
    ws.onmessage = null;
    ws.onerror = null;
    ws.onclose = null;
    if (ws.readyState === WebSocket.OPEN || ws.readyState === WebSocket.CONNECTING) {
      ws.close();
    }
  }

  private handleOpen(ws: WebSocket): void {
    if (this.socket !== ws) return;
    this.reconnectAttempts = 0;
    this.handlers.onConnectionChange?.("open");
    if (this.playing) this.sendPlay(ws);
  }

  private handleClose(ws: WebSocket, code: number): void {
    if (this.socket !== ws) return;
    this.socket = null;
    this.handlers.onConnectionChange?.("closed");
    if (this.intentionallyClosed) return;
    if (code === 4404) {
      this.intentionallyClosed = true;
      this.playing = false;
      this.handlers.onError?.("Session not found");
      return;
    }
    this.scheduleReconnect();
  }

  private scheduleReconnect(): void {
    if (this.intentionallyClosed || this.reconnectTimer !== null) return;
    if (this.reconnectAttempts >= MAX_RECONNECT_ATTEMPTS) {
      this.playing = false;
      this.handlers.onError?.("Realtime connection lost");
      return;
    }
    this.reconnectAttempts += 1;
    const delay = Math.min(
      MAX_RECONNECT_DELAY_MS,
      BASE_RECONNECT_DELAY_MS * 2 ** (this.reconnectAttempts - 1),
    );
    this.handlers.onConnectionChange?.("reconnecting");
    this.reconnectTimer = window.setTimeout(() => {
      this.reconnectTimer = null;
      if (this.intentionallyClosed) return;
      this.connect();
    }, delay);
  }

  private handleMessage(ws: WebSocket, raw: unknown): void {
    if (this.socket !== ws) return;
    if (typeof raw !== "string") return;
    let parsed: unknown;
    try {
      parsed = JSON.parse(raw);
    } catch {
      this.handlers.onError?.("Malformed realtime message");
      return;
    }
    if (!isRecord(parsed)) return;
    const type = parsed.type;
    if (type === "step") {
      const { type: _messageType, ...frame } = parsed;
      void _messageType;
      this.handlers.onFrame(frame as unknown as StepResponse);
    } else if (type === "paused") {
      this.handlers.onPaused?.();
    } else if (type === "finished") {
      this.playing = false;
      this.handlers.onFinished?.();
    } else if (type === "error") {
      const detail = typeof parsed.detail === "string" ? parsed.detail : "Realtime error";
      this.handlers.onError?.(detail);
    }
  }

  private sendPlay(ws: WebSocket): void {
    if (ws.readyState !== WebSocket.OPEN) return;
    this.sendJson({
      action: "play",
      unit: this.unit,
      bars_per_sec: this.barsPerSec,
    });
  }

  private sendJson(payload: unknown): void {
    const ws = this.socket;
    if (!ws || ws.readyState !== WebSocket.OPEN) return;
    ws.send(JSON.stringify(payload));
  }

  private clearReconnectTimer(): void {
    if (this.reconnectTimer === null) return;
    window.clearTimeout(this.reconnectTimer);
    this.reconnectTimer = null;
  }
}
