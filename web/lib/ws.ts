// WebSocket client for the FastAPI `/stream` endpoint.
//
// Protocol: connect → send `{"action":"subscribe", "symbol", "ltf", "htf", "interval"}`
// → server replies `{"type":"subscribed", ...}` then emits `candle_update`
// (and `signal` when one fires) every `interval` seconds.

import type { StreamServerMessage, StreamSubscribe } from './types';

export interface StreamOptions {
  symbol: string;
  exchange?: string;
  ltf: string;
  htf: string;
  interval?: number;
  url?: string;
}

export type StreamStatus = 'connecting' | 'live' | 'closed' | 'error';

export interface StreamHandlers {
  onMessage?: (message: StreamServerMessage) => void;
  onStatus?: (status: StreamStatus) => void;
}

export interface StreamConnection {
  close: () => void;
}

/**
 * Resolve the WebSocket endpoint. Explicit `url` / `NEXT_PUBLIC_WS_URL` wins;
 * otherwise derive `ws(s)://<api-host>/stream` from `NEXT_PUBLIC_API_URL`
 * (default `http://localhost:8000`).
 */
export function resolveStreamUrl(override?: string): string {
  const explicit = override || process.env.NEXT_PUBLIC_WS_URL;
  if (explicit) {
    return explicit;
  }
  const api = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000';
  const base = api.replace(/\/$/, '').replace(/^http/, 'ws');
  return `${base}/stream`;
}

export function buildSubscribeMessage(options: StreamOptions): StreamSubscribe {
  return {
    action: 'subscribe',
    symbol: options.symbol.toUpperCase(),
    exchange: options.exchange || 'binance',
    ltf: options.ltf,
    htf: options.htf,
    interval: options.interval ?? 2,
  };
}

/** Open a stream connection; returns a handle whose `close()` is idempotent. */
export function connectStream(options: StreamOptions, handlers: StreamHandlers = {}): StreamConnection {
  if (typeof WebSocket === 'undefined') {
    handlers.onStatus?.('error');
    return { close: () => undefined };
  }
  let socket: WebSocket;
  try {
    socket = new WebSocket(resolveStreamUrl(options.url));
  } catch {
    handlers.onStatus?.('error');
    return { close: () => undefined };
  }
  let closedByClient = false;

  socket.onopen = () => {
    if (closedByClient) {
      return;
    }
    handlers.onStatus?.('connecting');
    try {
      socket.send(JSON.stringify(buildSubscribeMessage(options)));
    } catch {
      handlers.onStatus?.('error');
    }
  };

  socket.onmessage = (event: MessageEvent) => {
    let message: StreamServerMessage;
    try {
      message = JSON.parse(String(event.data)) as StreamServerMessage;
    } catch {
      return; // ignore malformed frames
    }
    if (message.type === 'subscribed') {
      handlers.onStatus?.('live');
    } else if (message.type === 'error') {
      handlers.onStatus?.('error');
    }
    handlers.onMessage?.(message);
  };

  socket.onerror = () => {
    if (!closedByClient) {
      handlers.onStatus?.('error');
    }
  };

  socket.onclose = () => {
    if (!closedByClient) {
      handlers.onStatus?.('closed');
    }
  };

  return {
    close: () => {
      if (closedByClient) {
        return;
      }
      closedByClient = true;
      try {
        if (socket.readyState === WebSocket.OPEN) {
          socket.send(JSON.stringify({ action: 'unsubscribe' }));
        }
      } catch {
        // ignore send errors during shutdown
      }
      try {
        socket.close();
      } catch {
        // ignore close errors
      }
      handlers.onStatus?.('closed');
    },
  };
}
