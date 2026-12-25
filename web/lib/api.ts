// Typed fetch client. By default requests go through the Next.js proxy route
// (`/api/proxy/*` → `HTF_API_URL`, default http://localhost:8000) so the
// browser never needs direct access to the FastAPI service.

import type {
  AnalyzeRequest,
  AnalyzeResponse,
  BacktestRequestPayload,
  GridRequestPayload,
  GridResponse,
  HealthResponse,
  RunSummaryRow,
  SymbolInfo,
} from './types';

export const API_BASE = process.env.NEXT_PUBLIC_API_BASE || '/api/proxy';

export class ApiError extends Error {
  status: number;
  detail: unknown;

  constructor(status: number, message: string, detail?: unknown) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
    this.detail = detail;
  }
}

function extractDetail(payload: unknown, fallback: string): string {
  if (typeof payload === 'string' && payload.trim()) {
    return payload;
  }
  if (payload && typeof payload === 'object') {
    const record = payload as Record<string, unknown>;
    for (const key of ['detail', 'error', 'message']) {
      const value = record[key];
      if (typeof value === 'string' && value.trim()) {
        return value;
      }
    }
    if (Array.isArray(record.detail)) {
      return record.detail
        .map((item) => (typeof item === 'object' && item && 'msg' in item ? String((item as { msg: unknown }).msg) : String(item)))
        .join('; ');
    }
  }
  return fallback;
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const headers: Record<string, string> = {
    Accept: 'application/json',
    ...(init?.body ? { 'Content-Type': 'application/json' } : {}),
    ...((init?.headers as Record<string, string> | undefined) ?? {}),
  };
  let response: Response;
  try {
    response = await fetch(`${API_BASE}${path}`, {
      ...init,
      headers,
      cache: 'no-store',
    });
  } catch (error) {
    throw new ApiError(0, `Cannot reach the HTF API (${String(error)}). Is \`htf serve\` running?`, error);
  }
  const text = await response.text();
  let payload: unknown = null;
  if (text) {
    try {
      payload = JSON.parse(text);
    } catch {
      payload = text;
    }
  }
  if (!response.ok) {
    const message = extractDetail(payload, `Request failed with HTTP ${response.status}`);
    throw new ApiError(response.status, message, payload);
  }
  return payload as T;
}

export function buildAnalyzeRequest(settings: {
  symbol: string;
  ltf: string;
  htf: string;
  rows: number;
  confluence: number;
  demo?: boolean;
}): AnalyzeRequest {
  return {
    demo: settings.demo ?? true,
    demo_rows: settings.rows,
    symbol: settings.symbol,
    ltf: settings.ltf,
    htf: settings.htf,
    confluence: settings.confluence,
  };
}

/** Convenience wrapper used by the dashboard and tests. */
export function formatApiError(error: unknown): string {
  if (error instanceof ApiError) {
    return `${error.message} (HTTP ${error.status})`;
  }
  if (error instanceof Error) {
    return error.message;
  }
  return String(error);
}

export const api = {
  base: API_BASE,
  health: () => request<HealthResponse>('/health'),
  symbols: () => request<{ symbols: SymbolInfo[] }>('/symbols'),
  analyze: (body: AnalyzeRequest) =>
    request<AnalyzeResponse>('/analyze', { method: 'POST', body: JSON.stringify(body) }),
  backtest: (body: BacktestRequestPayload) =>
    request<Record<string, unknown>>('/backtest', { method: 'POST', body: JSON.stringify(body) }),
  grid: (body: GridRequestPayload) =>
    request<GridResponse>('/grid', { method: 'POST', body: JSON.stringify(body) }),
  runs: (limit = 20) => request<{ runs: RunSummaryRow[]; total: number }>(`/runs?limit=${limit}`),
};
