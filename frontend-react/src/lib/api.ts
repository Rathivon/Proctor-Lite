import type { PreviewContextState } from './types';

const ENV_API = (import.meta.env.VITE_API_URL || '').replace(/\/$/, '');
const ENV_WS = (import.meta.env.VITE_WS_URL || '').replace(/\/$/, '');

export function apiUrl(path: string): string {
  if (/^(https?:|data:|blob:)/i.test(path)) return path;
  const clean = path.startsWith('/') ? path : `/${path}`;
  return ENV_API ? `${ENV_API}${clean}` : clean;
}

export function wsUrl(path: string): string {
  const clean = path.startsWith('/') ? path : `/${path}`;
  if (ENV_WS) return `${ENV_WS}${clean}`;
  if (ENV_API) {
    return `${ENV_API.replace(/^http/, 'ws')}${clean}`;
  }
  const proto = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
  return `${proto}//${window.location.host}${clean}`;
}

export type AuthRefreshHandler = (expiredToken: string) => Promise<string | null>;

let _authRefreshHandler: AuthRefreshHandler | null = null;

export function registerAuthRefresher(handler: AuthRefreshHandler | null): void {
  _authRefreshHandler = handler;
}

export interface ApiRequestOptions extends RequestInit {
  token?: string | null;
  preview?: PreviewContextState | null;
  tenantSlugOrId?: string | null;
}

export async function apiFetch<T = any>(path: string, options: ApiRequestOptions = {}): Promise<T> {
  const { token, preview, tenantSlugOrId, headers, ...rest } = options;
  const makeHeaders = (activeToken?: string | null): Record<string, string> => {
    const reqHeaders: Record<string, string> = {
      ...(headers as Record<string, string>),
    };
    if (!(rest.body instanceof FormData) && !reqHeaders['Content-Type'] && rest.body !== undefined) {
      reqHeaders['Content-Type'] = 'application/json';
    }
    if (activeToken) {
      reqHeaders['Authorization'] = `Bearer ${activeToken}`;
    }
    if (preview?.tenantId) {
      reqHeaders['X-Preview-Tenant-ID'] = preview.tenantId;
      reqHeaders['X-Preview-Mode'] = preview.mode || 'read_only';
    }
    if (tenantSlugOrId) {
      reqHeaders['X-Tenant-Slug'] = tenantSlugOrId;
    }
    return reqHeaders;
  };

  let res = await fetch(apiUrl(path), {
    ...rest,
    headers: makeHeaders(token),
  });

  if (
    res.status === 401 &&
    token &&
    _authRefreshHandler &&
    !path.startsWith('/api/v1/auth/login') &&
    !path.startsWith('/api/v1/auth/refresh')
  ) {
    const freshToken = await _authRefreshHandler(token).catch(() => null);
    if (freshToken) {
      res = await fetch(apiUrl(path), {
        ...rest,
        headers: makeHeaders(freshToken),
      });
    }
  }

  if (!res.ok) {
    let detail = `HTTP ${res.status}`;
    try {
      const errBody = await res.json();
      detail = errBody.detail || errBody.message || detail;
    } catch {
      // keep status text
    }
    throw new Error(detail);
  }

  const ct = res.headers.get('content-type') || '';
  if (ct.includes('application/json')) {
    return res.json() as Promise<T>;
  }
  return res.text() as unknown as T;
}
