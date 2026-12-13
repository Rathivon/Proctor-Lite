import React, { createContext, useCallback, useContext, useEffect, useState } from 'react';
import { apiFetch } from './api';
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
  setPortal: (p: PortalType) => void;
  theme: 'light' | 'dark';
  toggleTheme: () => void;
  ownerToken: string | null;
  ownerUser: AuthUser | null;
  adminToken: string | null;
  adminUser: AuthUser | null;
  preview: PreviewContextState | null;
  setOwnerAuth: (token: string, user: AuthUser) => void;
  clearOwnerAuth: () => void;
  setAdminAuth: (token: string, user: AuthUser) => void;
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
const OWNER_USER_KEY = 'proctor_owner_user';
const ADMIN_TOKEN_KEY = 'proctor_admin_token';
const ADMIN_USER_KEY = 'proctor_admin_user';
const PREVIEW_STATE_KEY = 'proctor_preview_context';
const THEME_KEY = 'proctorlite_theme';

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

function readStoredUser(key: string): AuthUser | null {
  try {
    const raw = sessionStorage.getItem(key) || localStorage.getItem(key);
    return raw ? JSON.parse(raw) : null;
  } catch {
    return null;
  }
}

function initialPortalFromUrl(): PortalType {
  const params = new URLSearchParams(window.location.search);
  const view = (params.get('portal') || params.get('view') || '').toLowerCase();
  if (view === 'owner' || window.location.pathname.includes('owner')) return 'owner';
  if (view === 'admin' || window.location.pathname.includes('admin')) return 'admin';
  if (view === 'exam' || window.location.pathname.includes('exam')) return 'exam';
  if (view === 'student_dashboard' || window.location.pathname.includes('student_dashboard')) return 'student_dashboard';
  if (view === 'student' || params.get('tenant')) return 'student';
  return 'student';
}

export const AppProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const [portal, setPortal] = useState<PortalType>(initialPortalFromUrl);
  const [theme, setTheme] = useState<'light' | 'dark'>(
    () => ((localStorage.getItem(THEME_KEY) as 'light' | 'dark') || 'dark')
  );
  const [ownerToken, setOwnerToken] = useState<string | null>(() => sessionStorage.getItem(OWNER_TOKEN_KEY));
  const [ownerUser, setOwnerUser] = useState<AuthUser | null>(() => readStoredUser(OWNER_USER_KEY));
  const [adminToken, setAdminToken] = useState<string | null>(() => sessionStorage.getItem(ADMIN_TOKEN_KEY));
  const [adminUser, setAdminUser] = useState<AuthUser | null>(() => readStoredUser(ADMIN_USER_KEY));
  const [preview, setPreview] = useState<PreviewContextState | null>(() => {
    try {
      const raw = sessionStorage.getItem(PREVIEW_STATE_KEY);
      return raw ? JSON.parse(raw) : null;
    } catch {
      return null;
    }
  });
  const [toasts, setToasts] = useState<ToastMessage[]>([]);

  const toast = useCallback((text: string, variant: 'success' | 'error' | 'info' = 'success') => {
    const id = Date.now() + Math.floor(Math.random() * 1000);
    setToasts(prev => [...prev.slice(-3), { id, text, variant }]);
    setTimeout(() => {
      setToasts(prev => prev.filter(t => t.id !== id));
    }, 4000);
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

  const setOwnerAuth = useCallback((token: string, user: AuthUser) => {
    sessionStorage.setItem(OWNER_TOKEN_KEY, token);
    sessionStorage.setItem(OWNER_USER_KEY, JSON.stringify(user));
    setOwnerToken(token);
    setOwnerUser(user);
  }, []);

  const clearOwnerAuth = useCallback(() => {
    sessionStorage.removeItem(OWNER_TOKEN_KEY);
    sessionStorage.removeItem(OWNER_USER_KEY);
    sessionStorage.removeItem(PREVIEW_STATE_KEY);
    setOwnerToken(null);
    setOwnerUser(null);
    setPreview(null);
  }, []);

  const setAdminAuth = useCallback((token: string, user: AuthUser) => {
    sessionStorage.setItem(ADMIN_TOKEN_KEY, token);
    sessionStorage.setItem(ADMIN_USER_KEY, JSON.stringify(user));
    setAdminToken(token);
    setAdminUser(user);
  }, []);

  const clearAdminAuth = useCallback(() => {
    sessionStorage.removeItem(ADMIN_TOKEN_KEY);
    sessionStorage.removeItem(ADMIN_USER_KEY);
    setAdminToken(null);
    setAdminUser(null);
  }, []);

  const enterPreview = useCallback((ctx: PreviewContextState) => {
    sessionStorage.setItem(PREVIEW_STATE_KEY, JSON.stringify(ctx));
    setPreview(ctx);
    setPortal('owner');
  }, []);

  const setPreviewMode = useCallback((mode: PreviewModeType) => {
    setPreview(prev => {
      if (!prev) return prev;
      const next = { ...prev, mode };
      sessionStorage.setItem(PREVIEW_STATE_KEY, JSON.stringify(next));
      return next;
    });
  }, []);

  const switchPreviewPortal = useCallback((portalType: 'admin' | 'student') => {
    setPreview(prev => {
      if (!prev) return prev;
      const next = { ...prev, portalType };
      sessionStorage.setItem(PREVIEW_STATE_KEY, JSON.stringify(next));
      return next;
    });
  }, []);

  const exitPreview = useCallback(() => {
    sessionStorage.removeItem(PREVIEW_STATE_KEY);
    setPreview(null);
    setPortal('owner');
  }, []);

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
