import React, { createContext, useCallback, useContext, useEffect, useRef, useState } from 'react';
import { apiFetch, apiUrl, registerAuthRefresher } from './api';
import type {
  AdminCapabilityKey,
  AuthUser,
  ModuleKey,
  PortalType,
  PreviewContextState,
  PreviewModeType,
  TenantPolicy,
} from './types';

interface ToastMessage {
  id: number;
  text: string;
  variant: 'success' | 'error' | 'info';
}

interface AppContextValue {
  portal: PortalType;
  setPortal: (p: PortalType, opts?: { replace?: boolean }) => void;
  theme: 'light' | 'dark';
  toggleTheme: () => void;
  ownerToken: string | null;
  ownerUser: AuthUser | null;
  adminToken: string | null;
  adminUser: AuthUser | null;
  preview: PreviewContextState | null;
  setOwnerAuth: (token: string, user: AuthUser, refreshToken?: string | null) => void;
  clearOwnerAuth: () => void;
  setAdminAuth: (token: string, user: AuthUser, refreshToken?: string | null) => void;
  clearAdminAuth: () => void;
  enterPreview: (ctx: PreviewContextState) => void;
  setPreviewMode: (mode: PreviewModeType) => void;
  switchPreviewPortal: (portalType: 'admin' | 'student') => void;
  exitPreview: () => void;
  hasCapability: (cap: AdminCapabilityKey, policy?: TenantPolicy | null) => boolean;
  isModuleEnabled: (mod: ModuleKey, policy?: TenantPolicy | null) => boolean;
  toast: (text: string, variant?: 'success' | 'error' | 'info') => void;
}

const AppContext = createContext<AppContextValue | null>(null);

const OWNER_TOKEN_KEY = 'proctor_owner_token';
const OWNER_REFRESH_KEY = 'proctor_owner_refresh';
const OWNER_USER_KEY = 'proctor_owner_user';
const ADMIN_TOKEN_KEY = 'proctor_admin_token';
const ADMIN_REFRESH_KEY = 'proctor_admin_refresh';
const ADMIN_USER_KEY = 'proctor_admin_user';
const PREVIEW_STATE_KEY = 'proctor_preview_context';
const ACTIVE_PORTAL_KEY = 'proctor_active_portal';
const THEME_KEY = 'proctorlite_theme';

const ROUTE_BY_PORTAL: Record<PortalType, string> = {
  landing: '/',
  owner: '/owner',
  admin: '/admin',
  student: '/student',
  student_dashboard: '/student/dashboard',
  exam: '/exam',
};

export const DEFAULT_POLICY: TenantPolicy = {
  modules: {
    live_monitoring: true,
    verification_queue: true,
    department_roster: true,
    coding_module: true,
    screen_share_capture: true,
    audit_reports: true,
  },
  permissions: {
    admin: {
      'exams.manage': true,
      'students.assign': true,
      'verification.review': true,
      'proctoring.remote_actions': true,
      'proctoring.override_verdict': true,
      'reports.export': true,
      'settings.manage': true,
    },
    teacher: {
      'exams.manage': true,
      'students.assign': false,
      'verification.review': true,
      'proctoring.remote_actions': true,
      'proctoring.override_verdict': false,
      'reports.export': true,
      'settings.manage': false,
    },
    student: {
      'portal.dashboard': true,
      'portal.reports': true,
      'portal.profile_edit': true,
      'portal.unassigned_entry': true,
    },
  },
  proctoring_thresholds: {
    flag_threshold: 15.0,
    tab_weight: 2.0,
    screen_share_required: true,
    phone_confirmation_frames: 3,
    cooldown_seconds: 10.0,
  },
};

function readStoredString(key: string): string | null {
  return localStorage.getItem(key) || sessionStorage.getItem(key) || null;
}

function readStoredUser(key: string): AuthUser | null {
  try {
    const raw = readStoredString(key);
    return raw ? JSON.parse(raw) : null;
  } catch {
    return null;
  }
}

function readStoredPreview(): PreviewContextState | null {
  try {
    const raw = readStoredString(PREVIEW_STATE_KEY);
    return raw ? JSON.parse(raw) : null;
  } catch {
    return null;
  }
}

function decodeJwtExpMs(token: string | null): number | null {
  if (!token) return null;
  try {
    const parts = token.split('.');
    if (parts.length !== 3) return null;
    const base64 = parts[1].replace(/-/g, '+').replace(/_/g, '/');
    const json = atob(base64.padEnd(base64.length + ((4 - (base64.length % 4)) % 4), '='));
    const payload = JSON.parse(json);
    return typeof payload.exp === 'number' ? payload.exp * 1000 : null;
  } catch {
    return null;
  }
}

function isTokenExpiringSoon(token: string | null, bufferSeconds = 180): boolean {
  const expMs = decodeJwtExpMs(token);
  if (!expMs) return false;
  return expMs - Date.now() < bufferSeconds * 1000;
}

function buildUrlForPortal(p: PortalType): string {
  const basePath = ROUTE_BY_PORTAL[p] || '/student';
  const params = new URLSearchParams(window.location.search);
  params.delete('portal');
  params.delete('view');
  const qs = params.toString();
  const hash = window.location.hash || '';
  return `${basePath}${qs ? `?${qs}` : ''}${hash}`;
}

function portalFromLocation(): PortalType {
  const path = window.location.pathname.toLowerCase().replace(/\/+$/, '') || '/';
  const params = new URLSearchParams(window.location.search);
  const view = (params.get('portal') || params.get('view') || '').toLowerCase();

  if (view === 'owner' || path === '/owner' || path.startsWith('/owner/')) return 'owner';
  if (view === 'admin' || path === '/admin' || path.startsWith('/admin/')) return 'admin';
  if (view === 'exam' || path === '/exam' || path.startsWith('/exam/')) return 'exam';
  if (
    view === 'student_dashboard' ||
    path === '/student/dashboard' ||
    path === '/student_dashboard'
  ) {
    return 'student_dashboard';
  }
  if (view === 'student' || path === '/student' || params.get('tenant')) return 'student';

  // At root '/': resume existing persistent logged-in workspace rather than forcing back to student
  const savedPreview = readStoredPreview();
  if (savedPreview && readStoredString(OWNER_TOKEN_KEY)) return 'owner';

  const savedPortal = readStoredString(ACTIVE_PORTAL_KEY) as PortalType | null;
  if (savedPortal === 'owner' && readStoredString(OWNER_TOKEN_KEY)) return 'owner';
  if (savedPortal === 'admin' && readStoredString(ADMIN_TOKEN_KEY)) return 'admin';
  if (savedPortal === 'student_dashboard' && localStorage.getItem('proctor_student_token')) {
    return 'student_dashboard';
  }
  if (readStoredString(OWNER_TOKEN_KEY)) return 'owner';
  if (readStoredString(ADMIN_TOKEN_KEY)) return 'admin';
  return 'student';
}

export const AppProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const [portal, setPortalState] = useState<PortalType>(portalFromLocation);
  const [theme, setTheme] = useState<'light' | 'dark'>(
    () => ((localStorage.getItem(THEME_KEY) as 'light' | 'dark') || 'dark')
  );
  const [ownerToken, setOwnerToken] = useState<string | null>(() => readStoredString(OWNER_TOKEN_KEY));
  const [ownerUser, setOwnerUser] = useState<AuthUser | null>(() => readStoredUser(OWNER_USER_KEY));
  const [adminToken, setAdminToken] = useState<string | null>(() => readStoredString(ADMIN_TOKEN_KEY));
  const [adminUser, setAdminUser] = useState<AuthUser | null>(() => readStoredUser(ADMIN_USER_KEY));
  const [preview, setPreview] = useState<PreviewContextState | null>(() => readStoredPreview());
  const [toasts, setToasts] = useState<ToastMessage[]>([]);

  const ownerRefreshInFlight = useRef<Promise<string | null> | null>(null);
  const adminRefreshInFlight = useRef<Promise<string | null> | null>(null);

  const toast = useCallback((text: string, variant: 'success' | 'error' | 'info' = 'success') => {
    const id = Date.now() + Math.floor(Math.random() * 1000);
    setToasts(prev => [...prev.slice(-3), { id, text, variant }]);
    setTimeout(() => {
      setToasts(prev => prev.filter(t => t.id !== id));
    }, 4000);
  }, []);

  const syncHistory = useCallback((target: PortalType, replace = false) => {
    const nextUrl = buildUrlForPortal(target);
    const currentUrl = `${window.location.pathname}${window.location.search}${window.location.hash}`;
    localStorage.setItem(ACTIVE_PORTAL_KEY, target);
    if (currentUrl !== nextUrl) {
      if (replace) {
        window.history.replaceState({ portal: target }, '', nextUrl);
      } else {
        window.history.pushState({ portal: target }, '', nextUrl);
      }
    } else if (replace) {
      window.history.replaceState({ portal: target }, '', nextUrl);
    }
  }, []);

  const setPortal = useCallback(
    (nextPortal: PortalType, opts?: { replace?: boolean }) => {
      setPortalState(nextPortal);
      syncHistory(nextPortal, Boolean(opts?.replace));
    },
    [syncHistory]
  );

  // Canonicalize initial route on load & handle browser Back/Forward without wiping auth
  useEffect(() => {
    syncHistory(portalFromLocation(), true);
    const onPopState = () => {
      const target = portalFromLocation();
      setPortalState(target);
      localStorage.setItem(ACTIVE_PORTAL_KEY, target);
    };
    window.addEventListener('popstate', onPopState);
    return () => window.removeEventListener('popstate', onPopState);
  }, [syncHistory]);

  // Cross-tab auth synchronization (browser-only persistence; sign-out propagates across tabs)
  useEffect(() => {
    const onStorage = (e: StorageEvent) => {
      if (e.key === OWNER_TOKEN_KEY) setOwnerToken(e.newValue);
      if (e.key === OWNER_USER_KEY) setOwnerUser(e.newValue ? JSON.parse(e.newValue) : null);
      if (e.key === ADMIN_TOKEN_KEY) setAdminToken(e.newValue);
      if (e.key === ADMIN_USER_KEY) setAdminUser(e.newValue ? JSON.parse(e.newValue) : null);
      if (e.key === PREVIEW_STATE_KEY) setPreview(e.newValue ? JSON.parse(e.newValue) : null);
      if (e.key === THEME_KEY && (e.newValue === 'light' || e.newValue === 'dark')) {
        setTheme(e.newValue);
      }
    };
    window.addEventListener('storage', onStorage);
    return () => window.removeEventListener('storage', onStorage);
  }, []);

  useEffect(() => {
    document.documentElement.setAttribute('data-theme', theme);
    localStorage.setItem(THEME_KEY, theme);
  }, [theme]);

  useEffect(() => {
    const activeConsole = portal === 'owner' && !preview ? 'owner' : 'default';
    if (activeConsole === 'owner') {
      document.documentElement.setAttribute('data-console', 'owner');
    } else {
      document.documentElement.removeAttribute('data-console');
    }
  }, [portal, preview]);

  // Apply dynamic white-label branding for preview or non-owner portal via backend public endpoint
  useEffect(() => {
    if (portal === 'owner' && !preview) {
      document.documentElement.style.removeProperty('--accent-primary');
      document.documentElement.style.removeProperty('--accent-indigo');
      document.documentElement.style.removeProperty('--sidebar-accent');
      document.documentElement.style.removeProperty('--border-focus');
      return;
    }
    const targetSlug =
      preview?.tenantSlug ||
      preview?.tenantId ||
      new URLSearchParams(window.location.search).get('tenant') ||
      localStorage.getItem('proctor_selected_tenant') ||
      adminUser?.tenant_id ||
      '';

    if (!targetSlug) return;
    apiFetch<{ branding?: Record<string, any> }>(`/api/v1/tenants/public/${encodeURIComponent(targetSlug)}`)
      .then(data => {
        const c = data?.branding?.primary_color;
        if (c) {
          document.documentElement.style.setProperty('--accent-primary', c);
          document.documentElement.style.setProperty('--accent-indigo', c);
          document.documentElement.style.setProperty('--sidebar-accent', c);
          document.documentElement.style.setProperty('--border-focus', c);
        }
      })
      .catch(() => {});
  }, [portal, preview, adminUser?.tenant_id]);

  const toggleTheme = useCallback(() => setTheme(t => (t === 'dark' ? 'light' : 'dark')), []);

  const setOwnerAuth = useCallback(
    (token: string, user: AuthUser, refreshToken?: string | null) => {
      localStorage.setItem(OWNER_TOKEN_KEY, token);
      localStorage.setItem(OWNER_USER_KEY, JSON.stringify(user));
      if (refreshToken) {
        localStorage.setItem(OWNER_REFRESH_KEY, refreshToken);
      }
      sessionStorage.removeItem(OWNER_TOKEN_KEY);
      sessionStorage.removeItem(OWNER_USER_KEY);
      setOwnerToken(token);
      setOwnerUser(user);
      // Replace history entry so browser Back cannot bounce back to pre-login state
      syncHistory('owner', true);
      window.history.pushState({ portal: 'owner', authLocked: true }, '', buildUrlForPortal('owner'));
      setPortalState('owner');
    },
    [syncHistory]
  );

  const clearOwnerAuth = useCallback(() => {
    [OWNER_TOKEN_KEY, OWNER_REFRESH_KEY, OWNER_USER_KEY, PREVIEW_STATE_KEY].forEach(k => {
      localStorage.removeItem(k);
      sessionStorage.removeItem(k);
    });
    setOwnerToken(null);
    setOwnerUser(null);
    setPreview(null);
    syncHistory('owner', true);
  }, [syncHistory]);

  const setAdminAuth = useCallback(
    (token: string, user: AuthUser, refreshToken?: string | null) => {
      localStorage.setItem(ADMIN_TOKEN_KEY, token);
      localStorage.setItem(ADMIN_USER_KEY, JSON.stringify(user));
      if (refreshToken) {
        localStorage.setItem(ADMIN_REFRESH_KEY, refreshToken);
      }
      sessionStorage.removeItem(ADMIN_TOKEN_KEY);
      sessionStorage.removeItem(ADMIN_USER_KEY);
      setAdminToken(token);
      setAdminUser(user);
      syncHistory('admin', true);
      window.history.pushState({ portal: 'admin', authLocked: true }, '', buildUrlForPortal('admin'));
      setPortalState('admin');
    },
    [syncHistory]
  );

  const clearAdminAuth = useCallback(() => {
    [ADMIN_TOKEN_KEY, ADMIN_REFRESH_KEY, ADMIN_USER_KEY].forEach(k => {
      localStorage.removeItem(k);
      sessionStorage.removeItem(k);
    });
    setAdminToken(null);
    setAdminUser(null);
    syncHistory('admin', true);
  }, [syncHistory]);

  const refreshRoleSession = useCallback(
    async (roleKind: 'owner' | 'admin'): Promise<string | null> => {
      const refMap = roleKind === 'owner' ? ownerRefreshInFlight : adminRefreshInFlight;
      if (refMap.current) return refMap.current;

      const refreshTok = localStorage.getItem(roleKind === 'owner' ? OWNER_REFRESH_KEY : ADMIN_REFRESH_KEY);
      if (!refreshTok) return null;

      const promise = (async (): Promise<string | null> => {
        try {
          const res = await fetch(apiUrl('/api/v1/auth/refresh'), {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ refresh_token: refreshTok }),
          });
          if (!res.ok) {
            // Only clear stored auth when refresh token is explicitly rejected (400/401/403)
            if (res.status === 400 || res.status === 401 || res.status === 403) {
              if (roleKind === 'owner') clearOwnerAuth();
              else clearAdminAuth();
            }
            return null;
          }
          const data = await res.json();
          if (!data?.access_token) return null;
          if (roleKind === 'owner') {
            localStorage.setItem(OWNER_TOKEN_KEY, data.access_token);
            if (data.refresh_token) localStorage.setItem(OWNER_REFRESH_KEY, data.refresh_token);
            if (data.user) {
              localStorage.setItem(OWNER_USER_KEY, JSON.stringify(data.user));
              setOwnerUser(data.user);
            }
            setOwnerToken(data.access_token);
          } else {
            localStorage.setItem(ADMIN_TOKEN_KEY, data.access_token);
            if (data.refresh_token) localStorage.setItem(ADMIN_REFRESH_KEY, data.refresh_token);
            if (data.user) {
              localStorage.setItem(ADMIN_USER_KEY, JSON.stringify(data.user));
              setAdminUser(data.user);
            }
            setAdminToken(data.access_token);
          }
          return data.access_token as string;
        } catch {
          // Preserve session during transient offline / Render cold-start errors
          return null;
        } finally {
          refMap.current = null;
        }
      })();

      refMap.current = promise;
      return promise;
    },
    [clearAdminAuth, clearOwnerAuth]
  );

  // Register global 401 token refresher & proactively rotate expiring tokens in browser
  useEffect(() => {
    registerAuthRefresher(async expiredTok => {
      if (expiredTok && expiredTok === ownerToken) return refreshRoleSession('owner');
      if (expiredTok && expiredTok === adminToken) return refreshRoleSession('admin');
      return null;
    });
    return () => registerAuthRefresher(null);
  }, [ownerToken, adminToken, refreshRoleSession]);

  useEffect(() => {
    const checkAndRefresh = () => {
      if (ownerToken && isTokenExpiringSoon(ownerToken, 300)) {
        refreshRoleSession('owner');
      }
      if (adminToken && isTokenExpiringSoon(adminToken, 300)) {
        refreshRoleSession('admin');
      }
    };
    checkAndRefresh();
    const timer = setInterval(checkAndRefresh, 60_000);
    return () => clearInterval(timer);
  }, [ownerToken, adminToken, refreshRoleSession]);

  const enterPreview = useCallback(
    (ctx: PreviewContextState) => {
      localStorage.setItem(PREVIEW_STATE_KEY, JSON.stringify(ctx));
      setPreview(ctx);
      setPortal('owner');
    },
    [setPortal]
  );

  const setPreviewMode = useCallback((mode: PreviewModeType) => {
    setPreview(prev => {
      if (!prev) return prev;
      const next = { ...prev, mode };
      localStorage.setItem(PREVIEW_STATE_KEY, JSON.stringify(next));
      return next;
    });
  }, []);

  const switchPreviewPortal = useCallback((portalType: 'admin' | 'student') => {
    setPreview(prev => {
      if (!prev) return prev;
      const next = { ...prev, portalType };
      localStorage.setItem(PREVIEW_STATE_KEY, JSON.stringify(next));
      return next;
    });
  }, []);

  const exitPreview = useCallback(() => {
    localStorage.removeItem(PREVIEW_STATE_KEY);
    sessionStorage.removeItem(PREVIEW_STATE_KEY);
    setPreview(null);
    setPortal('owner');
  }, [setPortal]);

  const hasCapability = useCallback(
    (cap: AdminCapabilityKey, policy?: TenantPolicy | null): boolean => {
      const pol = policy || DEFAULT_POLICY;
      if (preview) {
        return preview.mode === 'authorized_action';
      }
      if (!adminUser) return false;
      if (adminUser.role === 'owner') return true;
      if (adminUser.role === 'teacher') return Boolean(pol.permissions.teacher[cap]);
      if (adminUser.role === 'super_admin') return Boolean(pol.permissions.admin[cap]);
      return false;
    },
    [adminUser, preview]
  );

  const isModuleEnabled = useCallback((mod: ModuleKey, policy?: TenantPolicy | null): boolean => {
    const pol = policy || DEFAULT_POLICY;
    return pol.modules[mod] !== false;
  }, []);

  return (
    <AppContext.Provider
      value={{
        portal,
        setPortal,
        theme,
        toggleTheme,
        ownerToken,
        ownerUser,
        adminToken,
        adminUser,
        preview,
        setOwnerAuth,
        clearOwnerAuth,
        setAdminAuth,
        clearAdminAuth,
        enterPreview,
        setPreviewMode,
        switchPreviewPortal,
        exitPreview,
        hasCapability,
        isModuleEnabled,
        toast,
      }}
    >
      {children}
      <div className="react-toast-stack" aria-live="polite">
        {toasts.map(t => (
          <div key={t.id} className={`react-toast ${t.variant}`}>
            <span>{t.variant === 'error' ? '✕' : t.variant === 'info' ? 'ℹ' : '✓'}</span>
            <span>{t.text}</span>
          </div>
        ))}
      </div>
    </AppContext.Provider>
  );
};

export function useAppContext(): AppContextValue {
  const ctx = useContext(AppContext);
  if (!ctx) throw new Error('useAppContext must be used inside AppProvider');
  return ctx;
}
