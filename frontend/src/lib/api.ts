import { useCallback, useEffect, useRef, useState } from 'react';

const TOKEN_KEY = 'travelops.token';

export function getToken(): string | null {
  try {
    return localStorage.getItem(TOKEN_KEY);
  } catch {
    return null;
  }
}
export function setToken(t: string | null) {
  try {
    if (t) localStorage.setItem(TOKEN_KEY, t);
    else localStorage.removeItem(TOKEN_KEY);
  } catch {
    /* ignore */
  }
  // cookie lets live streams (EventSource) authenticate too
  const secure = location.protocol === 'https:' ? '; Secure' : '';
  document.cookie = t ? `travelops_token=${t}; path=/; max-age=86400; SameSite=Lax${secure}` : 'travelops_token=; path=/; max-age=0';
}

export class ApiError extends Error {
  status: number;
  constructor(message: string, status: number) {
    super(message);
    this.status = status;
  }
}

/** Calls the API and unwraps the `{success, data}` envelope when present. */
export async function api<T = any>(path: string, opts: RequestInit & { json?: unknown } = {}): Promise<T> {
  const headers: Record<string, string> = { Accept: 'application/json', ...(opts.headers as Record<string, string>) };
  const token = getToken();
  if (token) headers.Authorization = `Bearer ${token}`;
  let body = opts.body;
  if (opts.json !== undefined) {
    headers['Content-Type'] = 'application/json';
    body = JSON.stringify(opts.json);
  }
  const res = await fetch(path.startsWith('/') ? path : `/api/v1/${path}`, { ...opts, headers, body });
  let payload: any = null;
  const text = await res.text();
  try {
    payload = text ? JSON.parse(text) : null;
  } catch {
    payload = text;
  }
  if (!res.ok) {
    const msg = payload?.detail || payload?.title || payload?.message || `Request failed (${res.status})`;
    throw new ApiError(typeof msg === 'string' ? msg : JSON.stringify(msg), res.status);
  }
  if (payload && typeof payload === 'object' && 'success' in payload && 'data' in payload) return payload.data as T;
  return payload as T;
}

/** Data hook with optional polling and manual refresh. */
export function useApi<T = any>(path: string | null, opts: { poll?: number; deps?: unknown[] } = {}) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState<boolean>(!!path);
  const mounted = useRef(true);

  const load = useCallback(async () => {
    if (!path) return;
    try {
      const d = await api<T>(path);
      if (mounted.current) {
        setData(d);
        setError(null);
      }
    } catch (e: any) {
      if (mounted.current) setError(e?.message || 'Failed to load');
    } finally {
      if (mounted.current) setLoading(false);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [path, ...(opts.deps || [])]);

  useEffect(() => {
    mounted.current = true;
    setLoading(true);
    load();
    let t: number | undefined;
    if (opts.poll) t = window.setInterval(load, opts.poll);
    return () => {
      mounted.current = false;
      if (t) window.clearInterval(t);
    };
  }, [load, opts.poll]);

  return { data, error, loading, reload: load, setData };
}

export type StreamEvent = { id: string; channel: string; type: string; ts: number; payload: any };

/** Subscribe to a Server-Sent Events channel; reconnects automatically. */
export function useEventStream(path: string | null, onEvent: (e: StreamEvent) => void) {
  const cb = useRef(onEvent);
  cb.current = onEvent;
  const [connected, setConnected] = useState(false);
  useEffect(() => {
    if (!path) return;
    let es: EventSource | null = null;
    let retry: number | undefined;
    let closed = false;
    const open = () => {
      es = new EventSource(path);
      es.onopen = () => setConnected(true);
      es.onerror = () => {
        setConnected(false);
        es?.close();
        if (!closed) retry = window.setTimeout(open, 2500);
      };
      es.onmessage = (m) => handle(m.data);
      const types = [
        'disruption.detected', 'disruption.proposed', 'disruption.notified', 'disruption.resolved', 'proposal.decided',
        'run.created', 'run.started', 'run.done', 'run.cancelled', 'step.start', 'step.log', 'step.done', 'metric', 'proposal', 'proposal.applied',
        'chat.completed', 'heartbeat',
      ];
      types.forEach((t) => es!.addEventListener(t, (m: MessageEvent) => handle(m.data)));
      // audit actions use dotted names we can't enumerate; catch them via a generic listener set below
      ['org.created', 'org.updated', 'auth.login', 'api_key.created', 'api_key.revoked', 'member.invited', 'billing.plan_changed', 'forge.run_created', 'forge.run_finished', 'forge.proposal_applied', 'disruption.proposals_created', 'disruption.travelers_notified', 'disruption.proposal_approved', 'disruption.proposal_rejected', 'copilot.chat'].forEach((t) =>
        es!.addEventListener(t, (m: MessageEvent) => handle(m.data)),
      );
    };
    const handle = (raw: string) => {
      try {
        const e = JSON.parse(raw) as StreamEvent;
        if (e.type !== 'heartbeat') cb.current(e);
      } catch {
        /* ignore */
      }
    };
    open();
    return () => {
      closed = true;
      if (retry) window.clearTimeout(retry);
      es?.close();
    };
  }, [path]);
  return connected;
}
