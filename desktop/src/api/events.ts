import { normalizeBaseUrl } from "./connection";
import type { EventEnvelope } from "./types";

export type EventStreamStatus = "disconnected" | "connecting" | "connected" | "error";

export interface EventStreamOptions {
  baseUrl: string;
  token: string;
  channelId?: string;
  initialSeq?: number;
  onEvent: (event: EventEnvelope) => void;
  onStatusChange?: (status: EventStreamStatus) => void;
}

const BACKOFF_MS = [500, 1000, 2000, 4000] as const;

function toWebSocketBase(httpBase: string): string {
  const normalized = normalizeBaseUrl(httpBase);
  if (normalized.startsWith("https://")) {
    return `wss://${normalized.slice("https://".length)}`;
  }
  if (normalized.startsWith("http://")) {
    return `ws://${normalized.slice("http://".length)}`;
  }
  return `ws://${normalized}`;
}

export class EventStreamClient {
  private readonly options: EventStreamOptions;
  private socket: WebSocket | null = null;
  private retryTimer: number | null = null;
  private retryAttempt = 0;
  private stopped = true;
  private lastSeq: number;

  constructor(options: EventStreamOptions) {
    this.options = options;
    this.lastSeq = Math.max(options.initialSeq ?? 0, 0);
  }

  get currentSeq(): number {
    return this.lastSeq;
  }

  start(): void {
    if (!this.stopped) {
      return;
    }
    this.stopped = false;
    this.connect();
  }

  stop(): void {
    this.stopped = true;
    if (this.retryTimer !== null) {
      window.clearTimeout(this.retryTimer);
      this.retryTimer = null;
    }
    if (this.socket) {
      this.socket.onopen = null;
      this.socket.onmessage = null;
      this.socket.onerror = null;
      this.socket.onclose = null;
      this.socket.close();
      this.socket = null;
    }
    this.options.onStatusChange?.("disconnected");
  }

  private buildUrl(): string {
    const params = new URLSearchParams({
      token: this.options.token.trim(),
      after_seq: String(this.lastSeq),
    });
    if (this.options.channelId) {
      params.set("channel_id", this.options.channelId);
    }
    return `${toWebSocketBase(this.options.baseUrl)}/ws/events?${params.toString()}`;
  }

  private connect(): void {
    if (this.stopped) {
      return;
    }
    if (!this.options.token.trim()) {
      this.options.onStatusChange?.("disconnected");
      return;
    }

    this.options.onStatusChange?.("connecting");
    const ws = new WebSocket(this.buildUrl());
    this.socket = ws;

    ws.onopen = () => {
      if (this.stopped || this.socket !== ws) {
        return;
      }
      this.retryAttempt = 0;
      this.options.onStatusChange?.("connected");
    };

    ws.onmessage = (message) => {
      if (this.stopped || this.socket !== ws) {
        return;
      }
      if (typeof message.data !== "string") {
        return;
      }
      try {
        const parsed = JSON.parse(message.data) as EventEnvelope;
        if (typeof parsed.seq === "number" && parsed.seq > this.lastSeq) {
          this.lastSeq = parsed.seq;
        }
        this.options.onEvent(parsed);
      } catch {
        // Ignore malformed payloads instead of tearing down the stream.
      }
    };

    ws.onerror = () => {
      if (this.stopped || this.socket !== ws) {
        return;
      }
      this.options.onStatusChange?.("error");
    };

    ws.onclose = (event) => {
      if (this.stopped || this.socket !== ws) {
        return;
      }
      this.socket = null;
      // 4401 = invalid bearer token; stop auto-reconnect until credentials change.
      if (event.code === 4401) {
        this.options.onStatusChange?.("error");
        this.stopped = true;
        return;
      }
      this.options.onStatusChange?.("disconnected");
      const delay = BACKOFF_MS[Math.min(this.retryAttempt, BACKOFF_MS.length - 1)];
      this.retryAttempt += 1;
      this.retryTimer = window.setTimeout(() => {
        this.retryTimer = null;
        this.connect();
      }, delay);
    };
  }
}
