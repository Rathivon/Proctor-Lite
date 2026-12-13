import React, { useCallback, useEffect, useMemo, useState } from 'react';
import {
  Activity,
  Building2,
  CheckCircle2,
  Eye,
  GraduationCap,
  KeyRound,
  Palette,
  Plus,
  RefreshCw,
  ScrollText,
  Shield,
  Sliders,
  Trash2,
  Users,
} from 'lucide-react';
import { ConsoleShell, type NavItemSpec, type SearchHit } from '../components/ConsoleShell';
import { apiFetch } from '../lib/api';
import { DEFAULT_POLICY, useAppContext } from '../lib/authContext';
import type {
  AdminCapabilityKey,
  AuditLogItem,
  HierarchyUser,
  ModuleKey,
  StudentCapabilityKey,
  TenantPolicy,
  TenantSummary,
} from '../lib/types';

const MODULE_LABELS: Record<ModuleKey, { title: string; desc: string }> = {
  live_monitoring: { title: 'Live Webcam Monitoring', desc: 'Real-time candidate grid and proctor remote controls' },
  verification_queue: { title: 'Biometric Verification Queue', desc: 'Candidate face & photo ID onboarding approvals' },
  department_roster: { title: 'Department Student Roster', desc: 'Department grouping and bulk email assignments' },
  coding_module: { title: 'Python Coding Sandbox', desc: 'In-browser Pyodide + AST coding assessments' },
  screen_share_capture: { title: 'Screen Share Capture', desc: 'Tab-switch & desktop capture enforcement' },
  audit_reports: { title: 'HTML/PDF & CSV Reports', desc: 'Official proctoring certificates and audit exports' },
};

const ADMIN_CAP_LABELS: Record<AdminCapabilityKey, string> = {
  'exams.manage': 'Create & Delete Exams',
  'students.assign': 'Assign Students & Reset Passwords',
  'verification.review': 'Approve / Reject Identity Queue',
  'proctoring.remote_actions': 'Warn, Pause & Terminate Live Exams',
  'proctoring.override_verdict': 'Flag or Clear Cheating Verdicts',
  'reports.export': 'Download HTML/PDF Reports & CSV',
  'settings.manage': 'Configure Proctoring Thresholds',
};

const STUDENT_CAP_LABELS: Record<StudentCapabilityKey, string> = {
  'portal.dashboard': 'Student Exam History & KPI Dashboard',
  'portal.reports': 'Download Own Integrity Reports',
  'portal.profile_edit': 'Complete Missing Profile Details',
  'portal.unassigned_entry': 'Allow Self-Signup / Unassigned Emails to Queue',
};

const BRAND_SWATCHES = ['#1d4ed8', '#0284c7', '#047857', '#b45309', '#991b1b', '#334155'];

export const OwnerConsole: React.FC = () => {
  const { ownerToken, ownerUser, setOwnerAuth, clearOwnerAuth, enterPreview, setPortal, toast } = useAppContext();

  // Auth form
  const [loginEmail, setLoginEmail] = useState('owner@proctorlite.com');
  const [loginPw, setLoginPw] = useState('');
  const [authBusy, setAuthBusy] = useState(false);

  const [activeTab, setActiveTabState] = useState<string>(
    () => localStorage.getItem('proctor_owner_tab') || 'institutions'
  );
  const setActiveTab = useCallback((tab: string) => {
    setActiveTabState(tab);
    localStorage.setItem('proctor_owner_tab', tab);
  }, []);
  const [tenants, setTenants] = useState<TenantSummary[]>([]);
  const [instFilter, setInstFilter] = useState('');
  const [instStatusFilter, setInstStatusFilter] = useState<'all' | 'active' | 'suspended'>('all');

  // Selected institution for Hierarchy / Permissions / Branding
  const [selectedTenantId, setSelectedTenantId] = useState<string>('');
  const [hierarchy, setHierarchy] = useState<{
    admins: HierarchyUser[];
    teachers: HierarchyUser[];
    students: HierarchyUser[];
  }>({ admins: [], teachers: [], students: [] });

  // Permissions editor state
  const [policyDraft, setPolicyDraft] = useState<TenantPolicy>(DEFAULT_POLICY);
  const [savingPolicy, setSavingPolicy] = useState(false);

  // Branding editor state
  const [brandTitle, setBrandTitle] = useState('');
  const [brandTagline, setBrandTagline] = useState('Secure AI-Proctored Academic Examinations');
  const [brandColor, setBrandColor] = useState('#1d4ed8');
  const [brandLogo, setBrandLogo] = useState('');

  // Audit & Retention state
  const [auditLogs, setAuditLogs] = useState<AuditLogItem[]>([]);
  const [auditTenantFilter, setAuditTenantFilter] = useState<string>('all');
  const [healthInfo, setHealthInfo] = useState<any>(null);
  const [retentionInfo, setRetentionInfo] = useState<any>(null);

  // Modals
  const [showRegisterModal, setShowRegisterModal] = useState(false);
  const [regName, setRegName] = useState('');
  const [regSlug, setRegSlug] = useState('');
  const [regMaxStudents, setRegMaxStudents] = useState(500);

  const [showProvisionModal, setShowProvisionModal] = useState(false);
  const [provRole, setProvRole] = useState<'super_admin' | 'teacher' | 'student'>('super_admin');
  const [provName, setProvName] = useState('');
  const [provEmail, setProvEmail] = useState('');
  const [provRoll, setProvRoll] = useState('');
  const [provDept, setProvDept] = useState('Computer Science');
  const [revealedSecret, setRevealedSecret] = useState<{ email: string; password: string; label: string } | null>(null);

  const loadOwnerWorkspace = useCallback(async () => {
    if (!ownerToken) return;
    try {
      const [tList, logsRes, healthRes, retRes] = await Promise.all([
        apiFetch<TenantSummary[]>('/api/v1/tenants', { token: ownerToken }),
        apiFetch<AuditLogItem[]>('/api/v1/audit-logs?limit=120', { token: ownerToken }),
        apiFetch<any>('/api/v1/health'),
        apiFetch<any>('/api/v1/health/retention', { token: ownerToken }),
      ]);
      setTenants(tList);
      setAuditLogs(logsRes);
      setHealthInfo(healthRes);
      setRetentionInfo(retRes);

      if (tList.length > 0 && (!selectedTenantId || !tList.some(t => t.id === selectedTenantId))) {
        setSelectedTenantId(tList[0].id);
      }
    } catch (err: any) {
      toast(err.message || 'Failed to load Owner governance data', 'error');
    }
  }, [ownerToken, selectedTenantId, toast]);

  useEffect(() => {
    loadOwnerWorkspace();
  }, [loadOwnerWorkspace]);

  // Sync selected tenant permissions & branding forms
  const selectedTenant = useMemo(
    () => tenants.find(t => t.id === selectedTenantId) || tenants[0] || null,
    [tenants, selectedTenantId]
  );

  useEffect(() => {
    if (!selectedTenant || !ownerToken) return;
    const b = selectedTenant.branding || {};
    setBrandTitle(b.institution_name || selectedTenant.name);
    setBrandTagline(b.tagline || 'Secure AI-Proctored Academic Examinations');
    setBrandColor(b.primary_color || '#1d4ed8');
    setBrandLogo(b.logo_url || '');

    apiFetch<any>(`/api/v1/tenants/${selectedTenant.id}/hierarchy`, { token: ownerToken })
      .then(h => setHierarchy({ admins: h.admins || [], teachers: h.teachers || [], students: h.students || [] }))
      .catch(() => {});

    apiFetch<TenantPolicy>(`/api/v1/tenants/${selectedTenant.id}/permissions`, { token: ownerToken })
      .then(p => setPolicyDraft(p))
      .catch(() => setPolicyDraft(selectedTenant.policy || DEFAULT_POLICY));
  }, [selectedTenant, ownerToken]);

  const handleLogin = async (e: React.FormEvent) => {
    e.preventDefault();
    setAuthBusy(true);
    try {
      const data = await apiFetch<any>('/api/v1/auth/login', {
        method: 'POST',
        body: JSON.stringify({ email: loginEmail.trim(), password: loginPw }),
      });
      if (data.user?.role !== 'owner') {
        throw new Error('Platform Owner privileges required to access Owner Studio.');
      }
      setOwnerAuth(data.access_token, data.user, data.refresh_token);
      setLoginPw('');
      toast('Signed in to Platform Owner Studio');
    } catch (err: any) {
      toast(err.message || 'Authentication failed', 'error');
    } finally {
      setAuthBusy(false);
    }
  };

  const handleRegisterTenant = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!ownerToken) return;
    try {
      await apiFetch('/api/v1/tenants', {
        method: 'POST',
        token: ownerToken,
        body: JSON.stringify({
          name: regName.trim(),
          slug: regSlug.trim().toLowerCase(),
          max_students: Number(regMaxStudents) || 500,
          config_json: {
            institution_name: regName.trim(),
            primary_color: '#1d4ed8',
            modules: DEFAULT_POLICY.modules,
            permissions: DEFAULT_POLICY.permissions,
          },
        }),
      });
      setShowRegisterModal(false);
      setRegName('');
      setRegSlug('');
      toast('Institution registered successfully');
      loadOwnerWorkspace();
    } catch (err: any) {
      toast(err.message || 'Failed to register institution', 'error');
    }
  };

  const handleToggleTenantStatus = async (t: TenantSummary) => {
    if (!ownerToken) return;
    const action = t.is_active ? 'suspend' : 'approve';
    if (t.is_active && !window.confirm(`Suspend "${t.name}"? Administrators and students will be blocked from signing in.`)) {
      return;
    }
    try {
      await apiFetch(`/api/v1/tenants/${t.id}/${action}`, { method: 'POST', token: ownerToken });
      toast(`${t.name} ${t.is_active ? 'suspended' : 'approved & activated'}`);
      loadOwnerWorkspace();
    } catch (err: any) {
      toast(err.message, 'error');
    }
  };

  const handleSavePermissions = async () => {
    if (!ownerToken || !selectedTenant) return;
    setSavingPolicy(true);
    try {
      const res = await apiFetch<TenantPolicy>(`/api/v1/tenants/${selectedTenant.id}/permissions`, {
        method: 'PUT',
        token: ownerToken,
        body: JSON.stringify({
          modules: policyDraft.modules,
          admin: policyDraft.permissions.admin,
          teacher: policyDraft.permissions.teacher,
          student: policyDraft.permissions.student,
        }),
      });
      setPolicyDraft(res);
      toast(`Permissions & modules updated for ${selectedTenant.name}`);
      loadOwnerWorkspace();
    } catch (err: any) {
      toast(err.message || 'Failed to save permissions', 'error');
    } finally {
      setSavingPolicy(false);
    }
  };

  const handleSaveBranding = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!ownerToken || !selectedTenant) return;
    try {
      await apiFetch(`/api/v1/tenants/${selectedTenant.id}`, {
        method: 'PUT',
        token: ownerToken,
        body: JSON.stringify({
          config_json: {
            institution_name: brandTitle.trim() || selectedTenant.name,
            tagline: brandTagline.trim(),
            primary_color: brandColor,
            logo_url: brandLogo.trim() || null,
          },
        }),
      });
      toast(`White-label branding deployed globally for ${selectedTenant.name}`);
      loadOwnerWorkspace();
    } catch (err: any) {
      toast(err.message, 'error');
    }
  };

  const handleProvisionAccount = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!ownerToken || !selectedTenant) return;
    try {
      const res = await apiFetch<any>('/api/v1/users', {
        method: 'POST',
        token: ownerToken,
        body: JSON.stringify({
          tenant_id: selectedTenant.id,
          role: provRole,
          full_name: provName.trim(),
          email: provEmail.trim(),
          enrollment_id: provRole === 'student' ? provRoll.trim() : undefined,
          department: provRole === 'student' ? provDept.trim() : undefined,
        }),
      });
      setShowProvisionModal(false);
      setRevealedSecret({
        email: res.user.email,
        password: res.generated_password,
        label: `${provRole.toUpperCase()} Account Created`,
      });
      setProvName('');
      setProvEmail('');
      setProvRoll('');
      toast(`Provisioned ${res.user.email} with 10-char password`);
      loadOwnerWorkspace();
    } catch (err: any) {
      toast(err.message, 'error');
    }
  };

  const handleResetPassword = async (u: HierarchyUser) => {
    if (!ownerToken) return;
    if (!window.confirm(`Generate a new 10-character password for ${u.email}?`)) return;
    try {
      const res = await apiFetch<any>(`/api/v1/users/${u.id}/reset-password`, {
        method: 'POST',
        token: ownerToken,
        body: JSON.stringify({}),
      });
      setRevealedSecret({
        email: u.email,
        password: res.generated_password,
        label: '10-Character Password Override',
      });
      toast(`Password reset for ${u.email}`);
    } catch (err: any) {
      toast(err.message, 'error');
    }
  };

  const handleToggleUserActive = async (u: HierarchyUser) => {
    if (!ownerToken) return;
    try {
      await apiFetch(`/api/v1/users/${u.id}/status`, {
        method: 'PATCH',
        token: ownerToken,
        body: JSON.stringify({ is_active: !u.is_active }),
      });
      toast(`${u.email} ${u.is_active ? 'suspended' : 'reactivated'}`);
      loadOwnerWorkspace();
    } catch (err: any) {
      toast(err.message, 'error');
    }
  };

  const handleRunRetentionSweep = async () => {
    if (!ownerToken) return;
    try {
      const res = await apiFetch<any>('/api/v1/health/retention/sweep', {
        method: 'POST',
        token: ownerToken,
      });
      toast(
        `Sweep done: ${res.events_deleted} events, ${res.sessions_deleted} sessions, ${
          (res.evidence_cleanup?.local_deleted || 0) + (res.evidence_cleanup?.s3_deleted || 0)
        } evidence files cleaned`
      );
      loadOwnerWorkspace();
    } catch (err: any) {
      toast(err.message, 'error');
    }
  };

  const launchPreview = (t: TenantSummary, portalType: 'admin' | 'student') => {
    enterPreview({
      tenantId: t.id,
      tenantName: t.name,
      tenantSlug: t.slug,
      portalType,
      mode: 'read_only',
      policy: t.policy,
      branding: t.branding,
    });
  };

  const filteredTenants = useMemo(() => {
    const q = instFilter.trim().toLowerCase();
    return tenants.filter(t => {
      if (instStatusFilter === 'active' && !t.is_active) return false;
      if (instStatusFilter === 'suspended' && t.is_active) return false;
      if (!q) return true;
      return t.name.toLowerCase().includes(q) || t.slug.toLowerCase().includes(q) || (t.domain || '').toLowerCase().includes(q);
    });
  }, [tenants, instFilter, instStatusFilter]);

  const filteredAuditLogs = useMemo(() => {
    if (auditTenantFilter === 'all') return auditLogs;
    return auditLogs.filter(a => a.tenant_id === auditTenantFilter);
  }, [auditLogs, auditTenantFilter]);

  const navItems: NavItemSpec[] = [
    { id: 'institutions', label: 'Institutions', icon: <Building2 size={17} />, badge: tenants.length },
    { id: 'preview_hub', label: 'Institutional Preview Hub', icon: <Eye size={17} /> },
    { id: 'permissions', label: 'Permissions & Modules', icon: <Sliders size={17} /> },
    { id: 'hierarchy', label: 'Hierarchy & Passwords', icon: <Users size={17} /> },
    { id: 'branding', label: 'White-Label Studio', icon: <Palette size={17} /> },
    { id: 'audit', label: 'Audit & Retention', icon: <ScrollText size={17} /> },
  ];

  const searchHits: SearchHit[] = useMemo(() => {
    const hits: SearchHit[] = [];
    tenants.forEach(t => {
      hits.push({
        id: `t-${t.id}`,
        group: 'Institution',
        title: t.name,
        subtitle: `Slug: ${t.slug} • ${t.student_count ?? 0} students • Preview Admin / Permissions`,
        statusText: t.is_active ? 'Active' : 'Suspended',
        onSelect: () => {
          setSelectedTenantId(t.id);
          setActiveTab('preview_hub');
        },
      });
    });
    [...hierarchy.admins, ...hierarchy.teachers, ...hierarchy.students].slice(0, 25).forEach(u => {
      hits.push({
        id: `u-${u.id}`,
        group: 'Account',
        title: u.full_name || u.email,
        subtitle: `${u.email} • ${u.role}`,
        statusText: u.is_active ? 'Active' : 'Suspended',
        onSelect: () => setActiveTab('hierarchy'),
      });
    });
    return hits;
  }, [tenants, hierarchy]);

  if (!ownerToken || !ownerUser) {
    return (
      <div
        data-console="owner"
        style={{
          minHeight: '100vh',
          background: 'var(--bg-primary)',
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'center',
          padding: 20,
        }}
      >
        <div className="glass-panel" style={{ maxWidth: 430, width: '100%', padding: 30 }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: 10, marginBottom: 18 }}>
            <div
              style={{
                width: 38,
                height: 38,
                borderRadius: 'var(--radius-sm)',
                background: 'var(--accent-primary)',
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'center',
                color: '#fff',
              }}
            >
              <Shield size={20} />
            </div>
            <div>
              <h2 style={{ fontSize: 19, fontWeight: 700, margin: 0 }}>Platform Owner Studio</h2>
              <div style={{ fontSize: 12, color: 'var(--text-muted)' }}>Global Multi-Tenant Governance Console</div>
            </div>
          </div>

          <form onSubmit={handleLogin}>
            <div className="form-group">
              <label className="form-label">Owner Email</label>
              <input
                type="email"
                className="form-input"
                value={loginEmail}
                onChange={e => setLoginEmail(e.target.value)}
                required
              />
            </div>
            <div className="form-group">
              <label className="form-label">Password</label>
              <input
                type="password"
                className="form-input"
                value={loginPw}
                onChange={e => setLoginPw(e.target.value)}
                placeholder="Enter Platform Owner password"
                required
              />
            </div>
            <button type="submit" className="btn btn-primary" style={{ width: '100%', marginTop: 8 }} disabled={authBusy}>
              {authBusy ? 'Signing In...' : 'Sign In to Owner Studio'}
            </button>
          </form>

          <div style={{ marginTop: 18, paddingTop: 14, borderTop: '1px solid var(--border-subtle)', display: 'flex', gap: 8, justifyContent: 'space-between' }}>
            <button type="button" className="btn btn-secondary" style={{ fontSize: 12 }} onClick={() => setPortal('admin')}>
              Institution Admin Login
            </button>
            <button type="button" className="btn btn-secondary" style={{ fontSize: 12 }} onClick={() => setPortal('student')}>
              Student Portal
            </button>
          </div>
        </div>
      </div>
    );
  }

  const totalSeats = tenants.reduce((acc, t) => acc + (t.max_students || 0), 0);
  const totalUsers = tenants.reduce((acc, t) => acc + (t.user_count || 0), 0);
  const activeCount = tenants.filter(t => t.is_active).length;

  return (
    <ConsoleShell
      consoleKind="owner"
      brandTitle="ProctorLite"
      brandSubtitle="Platform Owner Studio"
      navItems={navItems}
      activeTab={activeTab}
      onTabChange={setActiveTab}
      roleLabel="PLATFORM OWNER"
      userName={ownerUser.full_name}
      userEmail={ownerUser.email}
      sidebarFooterTitle="Global Governance Root"
      sidebarFooterDesc="Approve institutions, configure module permissions, and preview portals safely."
      searchPlaceholder="Search institutions, accounts, or slugs..."
      searchHits={searchHits}
      onSignOut={clearOwnerAuth}
      topRightExtra={
        <button type="button" className="btn btn-primary" style={{ fontSize: 12.5, padding: '6px 12px' }} onClick={() => setActiveTab('preview_hub')}>
          <Eye size={14} />
          <span>Preview Institution</span>
        </button>
      }
    >
      {/* Header Row */}
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 20, flexWrap: 'wrap', gap: 12 }}>
        <div>
          <h1 style={{ fontSize: 22, fontWeight: 700, margin: 0 }}>
            {navItems.find(n => n.id === activeTab)?.label || 'Platform Governance'}
          </h1>
          <div style={{ fontSize: 13, color: 'var(--text-secondary)', marginTop: 3 }}>
            Central governance authority over registered institutions, RBAC capabilities, and white-label portals.
          </div>
        </div>
        <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
          <button type="button" className="btn btn-secondary" onClick={loadOwnerWorkspace}>
            <RefreshCw size={14} />
            <span>Refresh</span>
          </button>
          <button type="button" className="btn btn-primary" onClick={() => setShowRegisterModal(true)}>
            <Plus size={14} />
            <span>Register Institution</span>
          </button>
        </div>
      </div>

      {/* One-time Password Reveal Banner */}
      {revealedSecret && (
        <div
          className="glass-panel"
          style={{
            marginBottom: 18,
            padding: '14px 18px',
            borderColor: 'var(--accent-emerald-border)',
            background: 'var(--accent-emerald-bg)',
            display: 'flex',
            justifyContent: 'space-between',
            alignItems: 'center',
            gap: 12,
            flexWrap: 'wrap',
          }}
        >
          <div>
            <div style={{ fontWeight: 700, fontSize: 13, color: 'var(--accent-emerald)' }}>
              {revealedSecret.label} — Copy One-Time Credentials
            </div>
            <div style={{ fontSize: 13, marginTop: 4 }}>
              Account: <strong>{revealedSecret.email}</strong> • Temporary Password:{' '}
              <code style={{ fontFamily: 'var(--font-mono)', fontWeight: 700, padding: '2px 6px', background: 'var(--bg-card)', borderRadius: 4 }}>
                {revealedSecret.password}
              </code>
            </div>
          </div>
          <button type="button" className="btn btn-secondary" onClick={() => setRevealedSecret(null)}>
            Dismiss
          </button>
        </div>
      )}

      {/* TAB 1: INSTITUTIONS */}
      {activeTab === 'institutions' && (
        <>
          <div className="kpi-grid" style={{ marginBottom: 20 }}>
            <div className="kpi-card">
              <div className="kpi-label">Active Institutions</div>
              <div className="kpi-value">{activeCount}</div>
              <div style={{ fontSize: 12, color: 'var(--text-muted)' }}>{tenants.length - activeCount} suspended</div>
            </div>
            <div className="kpi-card">
              <div className="kpi-label">Allocated Student Seats</div>
              <div className="kpi-value">{totalSeats.toLocaleString()}</div>
              <div style={{ fontSize: 12, color: 'var(--text-muted)' }}>Licensed multi-tenant capacity</div>
            </div>
            <div className="kpi-card">
              <div className="kpi-label">Registered Accounts</div>
              <div className="kpi-value">{totalUsers}</div>
              <div style={{ fontSize: 12, color: 'var(--text-muted)' }}>Admins, Teachers & Students</div>
            </div>
            <div className="kpi-card">
              <div className="kpi-label">Governance Events</div>
              <div className="kpi-value">{auditLogs.length}</div>
              <div style={{ fontSize: 12, color: 'var(--text-muted)' }}>Immutable audit trail</div>
            </div>
          </div>

          <div className="glass-panel" style={{ padding: 20 }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 12, marginBottom: 16, flexWrap: 'wrap' }}>
              <input
                type="text"
                className="form-input"
                placeholder="Filter institutions by name, slug, or domain..."
                value={instFilter}
                onChange={e => setInstFilter(e.target.value)}
                style={{ maxWidth: 320 }}
              />
              <div style={{ display: 'flex', gap: 6 }}>
                {(['all', 'active', 'suspended'] as const).map(st => (
                  <button
                    key={st}
                    type="button"
                    className={`btn ${instStatusFilter === st ? 'btn-primary' : 'btn-secondary'}`}
                    style={{ fontSize: 12, padding: '6px 12px', textTransform: 'capitalize' }}
                    onClick={() => setInstStatusFilter(st)}
                  >
                    {st}
                  </button>
                ))}
              </div>
            </div>

            <div className="table-scroll-x">
              <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 13 }}>
                <thead>
                  <tr style={{ borderBottom: '1px solid var(--border-subtle)', color: 'var(--text-muted)', textAlign: 'left', fontSize: 11.5, textTransform: 'uppercase' }}>
                    <th style={{ padding: '10px 12px' }}>Institution</th>
                    <th style={{ padding: '10px 12px' }}>Slug / Domain</th>
                    <th style={{ padding: '10px 12px' }}>Students / Admins</th>
                    <th style={{ padding: '10px 12px' }}>Enabled Modules</th>
                    <th style={{ padding: '10px 12px' }}>Status</th>
                    <th style={{ padding: '10px 12px', textAlign: 'right' }}>Governance Actions</th>
                  </tr>
                </thead>
                <tbody>
                  {filteredTenants.map(t => {
                    const mods = t.policy?.modules || DEFAULT_POLICY.modules;
                    const enabledCount = Object.values(mods).filter(Boolean).length;
                    return (
                      <tr key={t.id} style={{ borderBottom: '1px solid var(--border-subtle)' }}>
                        <td style={{ padding: '12px' }}>
                          <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
                            <div
                              style={{
                                width: 32,
                                height: 32,
                                borderRadius: 4,
                                background: t.branding?.primary_color || 'var(--accent-primary)',
                                color: '#fff',
                                display: 'flex',
                                alignItems: 'center',
                                justifyContent: 'center',
                                fontWeight: 700,
                                fontSize: 13,
                              }}
                            >
                              {t.name[0]}
                            </div>
                            <div>
                              <div style={{ fontWeight: 700 }}>{t.name}</div>
                              <div style={{ fontSize: 11, color: 'var(--text-muted)', fontFamily: 'var(--font-mono)' }}>{t.id.slice(0, 8)}...</div>
                            </div>
                          </div>
                        </td>
                        <td style={{ padding: '12px', fontFamily: 'var(--font-mono)', fontSize: 12 }}>
                          <div>{t.slug}</div>
                          <div style={{ fontSize: 11, color: 'var(--text-muted)' }}>{t.domain || 'Default routing'}</div>
                        </td>
                        <td style={{ padding: '12px' }}>
                          <div>{t.student_count ?? 0} students • {t.admin_count ?? 0} staff</div>
                          <div style={{ fontSize: 11, color: 'var(--text-muted)' }}>Quota: {t.max_students}</div>
                        </td>
                        <td style={{ padding: '12px' }}>
                          <span className="badge badge-completed">{enabledCount} / 6 Modules</span>
                        </td>
                        <td style={{ padding: '12px' }}>
                          <span className={`badge ${t.is_active ? 'badge-clean' : 'badge-flagged'}`}>
                            {t.is_active ? 'Active' : 'Suspended'}
                          </span>
                        </td>
                        <td style={{ padding: '12px', textAlign: 'right' }}>
                          <div style={{ display: 'inline-flex', gap: 6, flexWrap: 'wrap', justifyContent: 'flex-end' }}>
                            <button type="button" className="btn btn-primary" style={{ fontSize: 11.5, padding: '5px 10px' }} onClick={() => launchPreview(t, 'admin')}>
                              Preview Admin
                            </button>
                            <button type="button" className="btn btn-secondary" style={{ fontSize: 11.5, padding: '5px 10px' }} onClick={() => launchPreview(t, 'student')}>
                              Preview Student
                            </button>
                            <button
                              type="button"
                              className="btn btn-secondary"
                              style={{ fontSize: 11.5, padding: '5px 10px' }}
                              onClick={() => {
                                setSelectedTenantId(t.id);
                                setActiveTab('permissions');
                              }}
                            >
                              Permissions
                            </button>
                            <button
                              type="button"
                              className="btn btn-secondary"
                              style={{
                                fontSize: 11.5,
                                padding: '5px 10px',
                                color: t.is_active ? 'var(--accent-rose)' : 'var(--accent-emerald)',
                              }}
                              onClick={() => handleToggleTenantStatus(t)}
                            >
                              {t.is_active ? 'Suspend' : 'Approve'}
                            </button>
                          </div>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </div>
        </>
      )}

      {/* TAB 2: INSTITUTIONAL PREVIEW SELECTION HUB */}
      {activeTab === 'preview_hub' && (
        <div className="glass-panel" style={{ padding: 22 }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 18, flexWrap: 'wrap', gap: 12 }}>
            <div>
              <h2 style={{ fontSize: 17, fontWeight: 700, margin: 0 }}>Select Institution to Preview</h2>
              <p style={{ fontSize: 13, color: 'var(--text-secondary)', margin: '4px 0 0' }}>
                Inspect any university&apos;s Admin Console or Student Portal using your preserved Owner identity (Read-Only by default).
              </p>
            </div>
            <input
              type="text"
              className="form-input"
              placeholder="Search institution..."
              value={instFilter}
              onChange={e => setInstFilter(e.target.value)}
              style={{ maxWidth: 280 }}
            />
          </div>

          <div className="inst-grid">
            {filteredTenants.map(t => {
              const mods = t.policy?.modules || DEFAULT_POLICY.modules;
              return (
                <div key={t.id} className="inst-card">
                  <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', gap: 10 }}>
                    <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
                      <div
                        style={{
                          width: 40,
                          height: 40,
                          borderRadius: 6,
                          background: t.branding?.primary_color || 'var(--accent-primary)',
                          color: '#fff',
                          display: 'flex',
                          alignItems: 'center',
                          justifyContent: 'center',
                          fontWeight: 700,
                          fontSize: 16,
                        }}
                      >
                        {t.name[0]}
                      </div>
                      <div>
                        <div style={{ fontWeight: 700, fontSize: 15 }}>{t.name}</div>
                        <div style={{ fontSize: 12, color: 'var(--text-muted)', fontFamily: 'var(--font-mono)' }}>{t.slug}</div>
                      </div>
                    </div>
                    <span className={`badge ${t.is_active ? 'badge-clean' : 'badge-flagged'}`}>
                      {t.is_active ? 'Verified Active' : 'Suspended'}
                    </span>
                  </div>

                  <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 8, fontSize: 12, background: 'var(--bg-secondary)', padding: 10, borderRadius: 4 }}>
                    <div>
                      <span style={{ color: 'var(--text-muted)' }}>Students:</span>{' '}
                      <strong>{t.student_count ?? 0}</strong> / {t.max_students}
                    </div>
                    <div>
                      <span style={{ color: 'var(--text-muted)' }}>Admins/Staff:</span>{' '}
                      <strong>{t.admin_count ?? 0}</strong>
                    </div>
                  </div>

                  <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6 }}>
                    {(Object.keys(mods) as ModuleKey[]).map(m => (
                      <span
                        key={m}
                        className={`badge ${mods[m] ? 'badge-completed' : 'badge-flagged'}`}
                        style={{ fontSize: 10.5, opacity: mods[m] ? 1 : 0.65 }}
                      >
                        {mods[m] ? '✓' : '✕'} {m.replace('_', ' ')}
                      </span>
                    ))}
                  </div>

                  <div style={{ display: 'flex', gap: 8, marginTop: 'auto', paddingTop: 6 }}>
                    <button type="button" className="btn btn-primary" style={{ flex: 1, fontSize: 12.5 }} onClick={() => launchPreview(t, 'admin')}>
                      <Eye size={14} />
                      <span>Admin Preview</span>
                    </button>
                    <button type="button" className="btn btn-secondary" style={{ flex: 1, fontSize: 12.5 }} onClick={() => launchPreview(t, 'student')}>
                      <GraduationCap size={14} />
                      <span>Student Preview</span>
                    </button>
                  </div>
                </div>
              );
            })}
          </div>
        </div>
      )}

      {/* TAB 3: PERMISSIONS & MODULES STUDIO */}
      {activeTab === 'permissions' && selectedTenant && (
        <div className="glass-panel" style={{ padding: 22 }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 18, flexWrap: 'wrap', gap: 12 }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: 12, flexWrap: 'wrap' }}>
              <label className="form-label" style={{ margin: 0 }}>Configuring Institution:</label>
              <select
                className="form-select"
                value={selectedTenant.id}
                onChange={e => setSelectedTenantId(e.target.value)}
                style={{ minWidth: 260 }}
              >
                {tenants.map(t => (
                  <option key={t.id} value={t.id}>
                    {t.name} ({t.slug})
                  </option>
                ))}
              </select>
            </div>
            <button type="button" className="btn btn-primary" onClick={handleSavePermissions} disabled={savingPolicy}>
              <CheckCircle2 size={14} />
              <span>{savingPolicy ? 'Saving Policy...' : 'Save Institutional Policy'}</span>
            </button>
          </div>

          <div className="perm-grid">
            {/* Institution Modules */}
            <div style={{ border: '1px solid var(--border-subtle)', borderRadius: 6, padding: 16 }}>
              <h3 style={{ fontSize: 14, fontWeight: 700, marginBottom: 4 }}>Institution Modules (Platform Owner Controls)</h3>
              <p style={{ fontSize: 12, color: 'var(--text-muted)', marginBottom: 12 }}>
                Disabled modules are enforced server-side (`403`) and hidden in Admin/Student portals.
              </p>
              <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
                {(Object.keys(MODULE_LABELS) as ModuleKey[]).map(key => (
                  <label key={key} className="perm-row">
                    <div>
                      <div style={{ fontWeight: 600, fontSize: 13 }}>{MODULE_LABELS[key].title}</div>
                      <div style={{ fontSize: 11.5, color: 'var(--text-muted)' }}>{MODULE_LABELS[key].desc}</div>
                    </div>
                    <span className="perm-switch">
                      <input
                        type="checkbox"
                        checked={Boolean(policyDraft.modules[key])}
                        onChange={e =>
                          setPolicyDraft(p => ({ ...p, modules: { ...p.modules, [key]: e.target.checked } }))
                        }
                      />
                    </span>
                  </label>
                ))}
              </div>
            </div>

            {/* Admin Capabilities */}
            <div style={{ border: '1px solid var(--border-subtle)', borderRadius: 6, padding: 16 }}>
              <h3 style={{ fontSize: 14, fontWeight: 700, marginBottom: 4 }}>Institution Admin (`super_admin`) Capabilities</h3>
              <p style={{ fontSize: 12, color: 'var(--text-muted)', marginBottom: 12 }}>
                Defines what institutional administrators can create, approve, override, or export.
              </p>
              <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
                {(Object.keys(ADMIN_CAP_LABELS) as AdminCapabilityKey[]).map(cap => (
                  <label key={cap} className="perm-row">
                    <div style={{ fontWeight: 600, fontSize: 13 }}>{ADMIN_CAP_LABELS[cap]}</div>
                    <span className="perm-switch">
                      <input
                        type="checkbox"
                        checked={Boolean(policyDraft.permissions.admin[cap])}
                        onChange={e =>
                          setPolicyDraft(p => ({
                            ...p,
                            permissions: {
                              ...p.permissions,
                              admin: { ...p.permissions.admin, [cap]: e.target.checked },
                            },
                          }))
                        }
                      />
                    </span>
                  </label>
                ))}
              </div>
            </div>

            {/* Teacher Capabilities */}
            <div style={{ border: '1px solid var(--border-subtle)', borderRadius: 6, padding: 16 }}>
              <h3 style={{ fontSize: 14, fontWeight: 700, marginBottom: 4 }}>Teacher / Proctor (`teacher`) Capabilities</h3>
              <p style={{ fontSize: 12, color: 'var(--text-muted)', marginBottom: 12 }}>
                Strict separation between Level 2 Institution Admin and Level 3 Teacher workspace.
              </p>
              <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
                {(Object.keys(ADMIN_CAP_LABELS) as AdminCapabilityKey[]).map(cap => (
                  <label key={cap} className="perm-row">
                    <div style={{ fontWeight: 600, fontSize: 13 }}>{ADMIN_CAP_LABELS[cap]}</div>
                    <span className="perm-switch">
                      <input
                        type="checkbox"
                        checked={Boolean(policyDraft.permissions.teacher[cap])}
                        onChange={e =>
                          setPolicyDraft(p => ({
                            ...p,
                            permissions: {
                              ...p.permissions,
                              teacher: { ...p.permissions.teacher, [cap]: e.target.checked },
                            },
                          }))
                        }
                      />
                    </span>
                  </label>
                ))}
              </div>
            </div>

            {/* Student Capabilities */}
            <div style={{ border: '1px solid var(--border-subtle)', borderRadius: 6, padding: 16 }}>
              <h3 style={{ fontSize: 14, fontWeight: 700, marginBottom: 4 }}>Student Capabilities (`student`)</h3>
              <p style={{ fontSize: 12, color: 'var(--text-muted)', marginBottom: 12 }}>
                Controls self-service student portal services, report access, and unassigned queue entry.
              </p>
              <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
                {(Object.keys(STUDENT_CAP_LABELS) as StudentCapabilityKey[]).map(cap => (
                  <label key={cap} className="perm-row">
                    <div style={{ fontWeight: 600, fontSize: 13 }}>{STUDENT_CAP_LABELS[cap]}</div>
                    <span className="perm-switch">
                      <input
                        type="checkbox"
                        checked={Boolean(policyDraft.permissions.student[cap])}
                        onChange={e =>
                          setPolicyDraft(p => ({
                            ...p,
                            permissions: {
                              ...p.permissions,
                              student: { ...p.permissions.student, [cap]: e.target.checked },
                            },
                          }))
                        }
                      />
                    </span>
                  </label>
                ))}
              </div>
            </div>
          </div>
        </div>
      )}

      {/* TAB 4: HIERARCHY & PASSWORDS */}
      {activeTab === 'hierarchy' && selectedTenant && (
        <div className="glass-panel" style={{ padding: 22 }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 18, flexWrap: 'wrap', gap: 12 }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: 12, flexWrap: 'wrap' }}>
              <label className="form-label" style={{ margin: 0 }}>Institution Hierarchy:</label>
              <select className="form-select" value={selectedTenant.id} onChange={e => setSelectedTenantId(e.target.value)} style={{ minWidth: 260 }}>
                {tenants.map(t => (
                  <option key={t.id} value={t.id}>
                    {t.name} ({t.slug})
                  </option>
                ))}
              </select>
            </div>
            <button type="button" className="btn btn-primary" onClick={() => setShowProvisionModal(true)}>
              <Plus size={14} />
              <span>Provision Account (10-Char Auto Password)</span>
            </button>
          </div>

          {(
            [
              { title: 'Institution Admins (Level 2)', list: hierarchy.admins },
              { title: 'Teachers / Proctors (Level 3)', list: hierarchy.teachers },
              { title: 'Students / Candidates (Level 4)', list: hierarchy.students },
            ] as const
          ).map(section => (
            <div key={section.title} style={{ marginBottom: 20 }}>
              <h3 style={{ fontSize: 14, fontWeight: 700, marginBottom: 10 }}>
                {section.title} ({section.list.length})
              </h3>
              <div className="table-scroll-x">
                <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 13 }}>
                  <thead>
                    <tr style={{ borderBottom: '1px solid var(--border-subtle)', color: 'var(--text-muted)', textAlign: 'left', fontSize: 11.5, textTransform: 'uppercase' }}>
                      <th style={{ padding: '8px 10px' }}>Name</th>
                      <th style={{ padding: '8px 10px' }}>Email</th>
                      <th style={{ padding: '8px 10px' }}>Status</th>
                      <th style={{ padding: '8px 10px', textAlign: 'right' }}>Owner Controls</th>
                    </tr>
                  </thead>
                  <tbody>
                    {section.list.length === 0 ? (
                      <tr>
                        <td colSpan={4} style={{ padding: 14, color: 'var(--text-muted)' }}>
                          No users in this tier.
                        </td>
                      </tr>
                    ) : (
                      section.list.map(u => (
                        <tr key={u.id} style={{ borderBottom: '1px solid var(--border-subtle)' }}>
                          <td style={{ padding: '10px' }}>
                            <strong>{u.full_name}</strong>
                            {u.enrollment_id && (
                              <span style={{ marginLeft: 8, fontSize: 11, fontFamily: 'var(--font-mono)', color: 'var(--text-muted)' }}>
                                {u.enrollment_id}
                              </span>
                            )}
                          </td>
                          <td style={{ padding: '10px', fontFamily: 'var(--font-mono)', fontSize: 12 }}>{u.email}</td>
                          <td style={{ padding: '10px' }}>
                            <span className={`badge ${u.is_active ? 'badge-clean' : 'badge-flagged'}`}>
                              {u.is_active ? 'Active' : 'Suspended'}
                            </span>
                          </td>
                          <td style={{ padding: '10px', textAlign: 'right' }}>
                            <div style={{ display: 'inline-flex', gap: 6 }}>
                              <button type="button" className="btn btn-secondary" style={{ fontSize: 11.5, padding: '4px 10px' }} onClick={() => handleResetPassword(u)}>
                                <KeyRound size={12} />
                                <span>Override Password</span>
                              </button>
                              <button type="button" className="btn btn-secondary" style={{ fontSize: 11.5, padding: '4px 10px' }} onClick={() => handleToggleUserActive(u)}>
                                {u.is_active ? 'Suspend' : 'Activate'}
                              </button>
                            </div>
                          </td>
                        </tr>
                      ))
                    )}
                  </tbody>
                </table>
              </div>
            </div>
          ))}
        </div>
      )}

      {/* TAB 5: WHITE-LABEL STUDIO */}
      {activeTab === 'branding' && selectedTenant && (
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(320px, 1fr))', gap: 20 }}>
          <form className="glass-panel" style={{ padding: 22 }} onSubmit={handleSaveBranding}>
            <h2 style={{ fontSize: 17, fontWeight: 700, marginBottom: 14 }}>White-Label Branding Studio</h2>
            <div className="form-group">
              <label className="form-label">Select Institution</label>
              <select className="form-select" value={selectedTenant.id} onChange={e => setSelectedTenantId(e.target.value)}>
                {tenants.map(t => (
                  <option key={t.id} value={t.id}>
                    {t.name}
                  </option>
                ))}
              </select>
            </div>
            <div className="form-group">
              <label className="form-label">Institution Display Title</label>
              <input type="text" className="form-input" value={brandTitle} onChange={e => setBrandTitle(e.target.value)} required />
            </div>
            <div className="form-group">
              <label className="form-label">Tagline / Subheading</label>
              <input type="text" className="form-input" value={brandTagline} onChange={e => setBrandTagline(e.target.value)} />
            </div>
            <div className="form-group">
              <label className="form-label">Primary Brand Accent</label>
              <div style={{ display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap' }}>
                <input type="color" value={brandColor} onChange={e => setBrandColor(e.target.value)} style={{ width: 40, height: 34, border: 'none', cursor: 'pointer' }} />
                <input type="text" className="form-input" value={brandColor} onChange={e => setBrandColor(e.target.value)} style={{ maxWidth: 120, fontFamily: 'var(--font-mono)' }} />
                {BRAND_SWATCHES.map(hex => (
                  <button
                    key={hex}
                    type="button"
                    onClick={() => setBrandColor(hex)}
                    style={{
                      width: 24,
                      height: 24,
                      borderRadius: '50%',
                      background: hex,
                      border: brandColor === hex ? '2px solid var(--text-primary)' : '1px solid var(--border-subtle)',
                      cursor: 'pointer',
                    }}
                  />
                ))}
              </div>
            </div>
            <div className="form-group">
              <label className="form-label">Logo Image URL (optional)</label>
              <input type="url" className="form-input" value={brandLogo} onChange={e => setBrandLogo(e.target.value)} placeholder="https://university.edu/logo.png" />
            </div>
            <button type="submit" className="btn btn-primary" style={{ width: '100%' }}>
              Deploy Branding Globally
            </button>
          </form>

          <div className="glass-panel" style={{ padding: 22 }}>
            <div style={{ fontSize: 11.5, fontWeight: 700, textTransform: 'uppercase', color: 'var(--text-muted)', marginBottom: 12 }}>
              Live Candidate Portal Preview
            </div>
            <div style={{ background: '#0b111e', color: '#f8fafc', borderRadius: 8, padding: 20, border: '1px solid #1e293b' }}>
              <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: 18 }}>
                <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
                  {brandLogo ? (
                    <img src={brandLogo} alt="Logo" style={{ width: 34, height: 34, borderRadius: 4, objectFit: 'cover' }} />
                  ) : (
                    <div style={{ width: 34, height: 34, borderRadius: 4, background: brandColor, display: 'flex', alignItems: 'center', justifyContent: 'center', fontWeight: 700 }}>
                      {(brandTitle || 'I')[0]}
                    </div>
                  )}
                  <div>
                    <div style={{ fontWeight: 700, fontSize: 15 }}>{brandTitle || selectedTenant.name}</div>
                    <div style={{ fontSize: 11.5, color: '#94a3b8' }}>{brandTagline}</div>
                  </div>
                </div>
                <span style={{ fontSize: 10.5, padding: '3px 8px', borderRadius: 4, background: 'rgba(255,255,255,0.08)' }}>SECURE ROOM</span>
              </div>
              <div style={{ background: '#131c2c', border: '1px solid #212e42', borderRadius: 6, padding: 16 }}>
                <div style={{ fontSize: 11, color: '#94a3b8' }}>Sample Assessment Entry</div>
                <div style={{ fontWeight: 700, fontSize: 15, marginTop: 4 }}>CS101: Computer Science &amp; Algorithmic Principles</div>
                <button type="button" style={{ marginTop: 14, width: '100%', padding: '10px 14px', borderRadius: 4, border: 'none', background: brandColor, color: '#fff', fontWeight: 600 }}>
                  Enter Proctored Exam Room
                </button>
              </div>
            </div>
          </div>
        </div>
      )}

      {/* TAB 6: AUDIT LOGS & FREE-TIER RETENTION */}
      {activeTab === 'audit' && (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 18 }}>
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(220px, 1fr))', gap: 14 }}>
            <div className="kpi-card">
              <div className="kpi-label">Database Engine</div>
              <div className="kpi-value" style={{ fontSize: 17 }}>
                <Activity size={16} style={{ verticalAlign: 'middle', marginRight: 6 }} />
                {healthInfo?.database || 'unknown'}
              </div>
            </div>
            <div className="kpi-card">
              <div className="kpi-label">Upstash Redis Cache</div>
              <div className="kpi-value" style={{ fontSize: 17 }}>{healthInfo?.redis || 'unknown'}</div>
              <div style={{ fontSize: 11.5, color: 'var(--text-muted)' }}>Live Frame TTL: {retentionInfo?.memory_caps?.live_frame_ttl_seconds ?? 15}s</div>
            </div>
            <div className="kpi-card">
              <div className="kpi-label">Evidence Storage</div>
              <div className="kpi-value" style={{ fontSize: 17 }}>{healthInfo?.storage || 'local'}</div>
              <div style={{ fontSize: 11.5, color: 'var(--text-muted)' }}>Auto-purge: {retentionInfo?.retention_days?.evidence_objects ?? 15} days</div>
            </div>
            <div className="kpi-card">
              <div className="kpi-label">Free-Tier Retention Guard</div>
              <button type="button" className="btn btn-primary" style={{ marginTop: 8, fontSize: 12 }} onClick={handleRunRetentionSweep}>
                <Trash2 size={13} />
                <span>Run Cleanup Sweep Now</span>
              </button>
            </div>
          </div>

          <div className="glass-panel" style={{ padding: 20 }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 14, flexWrap: 'wrap', gap: 10 }}>
              <h2 style={{ fontSize: 16, fontWeight: 700, margin: 0 }}>Global Immutable Audit Logs</h2>
              <select className="form-select" value={auditTenantFilter} onChange={e => setAuditTenantFilter(e.target.value)} style={{ maxWidth: 260 }}>
                <option value="all">All Institutions + Global</option>
                {tenants.map(t => (
                  <option key={t.id} value={t.id}>
                    {t.name}
                  </option>
                ))}
              </select>
            </div>

            <div className="table-scroll-x">
              <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 12.5 }}>
                <thead>
                  <tr style={{ borderBottom: '1px solid var(--border-subtle)', color: 'var(--text-muted)', textAlign: 'left', fontSize: 11, textTransform: 'uppercase' }}>
                    <th style={{ padding: '8px 10px' }}>Timestamp</th>
                    <th style={{ padding: '8px 10px' }}>Actor</th>
                    <th style={{ padding: '8px 10px' }}>Action</th>
                    <th style={{ padding: '8px 10px' }}>Resource</th>
                    <th style={{ padding: '8px 10px' }}>Details</th>
                  </tr>
                </thead>
                <tbody>
                  {filteredAuditLogs.map(log => (
                    <tr key={log.id} style={{ borderBottom: '1px solid var(--border-subtle)' }}>
                      <td style={{ padding: '9px 10px', fontFamily: 'var(--font-mono)', fontSize: 11.5 }}>
                        {new Date(log.created_at).toLocaleString()}
                      </td>
                      <td style={{ padding: '9px 10px' }}>
                        <div>{log.actor_email || 'system'}</div>
                        <span className="badge badge-completed" style={{ fontSize: 10 }}>{log.actor_role || 'system'}</span>
                      </td>
                      <td style={{ padding: '9px 10px', fontFamily: 'var(--font-mono)', fontWeight: 600 }}>
                        {log.action}
                        {log.details_json?.owner_preview_override && (
                          <span className="badge badge-warning" style={{ marginLeft: 6, fontSize: 10 }}>OWNER PREVIEW OVERRIDE</span>
                        )}
                      </td>
                      <td style={{ padding: '9px 10px', fontSize: 12 }}>
                        {log.resource_type} {log.resource_id ? `• ${log.resource_id.slice(0, 8)}` : ''}
                      </td>
                      <td style={{ padding: '9px 10px', color: 'var(--text-secondary)', fontSize: 11.5 }}>
                        {JSON.stringify(log.details_json).slice(0, 110)}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        </div>
      )}

      {/* Register Institution Modal */}
      {showRegisterModal && (
        <div className="modal-overlay active" onClick={() => setShowRegisterModal(false)}>
          <div className="modal-content" onClick={e => e.stopPropagation()} style={{ maxWidth: 460 }}>
            <h2 style={{ fontSize: 18, fontWeight: 700, marginBottom: 14 }}>Register New Institution</h2>
            <form onSubmit={handleRegisterTenant}>
              <div className="form-group">
                <label className="form-label">Institution Name</label>
                <input type="text" className="form-input" value={regName} onChange={e => setRegName(e.target.value)} required placeholder="e.g. Oxford Tech Institute" />
              </div>
              <div className="form-group">
                <label className="form-label">URL Slug (lowercase)</label>
                <input type="text" className="form-input" value={regSlug} onChange={e => setRegSlug(e.target.value)} required placeholder="oxford-tech" />
              </div>
              <div className="form-group">
                <label className="form-label">Seat Quota (Max Students)</label>
                <input type="number" className="form-input" value={regMaxStudents} onChange={e => setRegMaxStudents(Number(e.target.value))} min={10} />
              </div>
              <div style={{ display: 'flex', gap: 10, justifyContent: 'flex-end', marginTop: 18 }}>
                <button type="button" className="btn btn-secondary" onClick={() => setShowRegisterModal(false)}>Cancel</button>
                <button type="submit" className="btn btn-primary">Create Institution</button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* Provision Account Modal */}
      {showProvisionModal && selectedTenant && (
        <div className="modal-overlay active" onClick={() => setShowProvisionModal(false)}>
          <div className="modal-content" onClick={e => e.stopPropagation()} style={{ maxWidth: 460 }}>
            <h2 style={{ fontSize: 18, fontWeight: 700, marginBottom: 6 }}>Provision Institutional Account</h2>
            <p style={{ fontSize: 12.5, color: 'var(--text-muted)', marginBottom: 14 }}>
              Creates a user inside <strong>{selectedTenant.name}</strong> with a cryptographically generated 10-character password.
            </p>
            <form onSubmit={handleProvisionAccount}>
              <div className="form-group">
                <label className="form-label">Role</label>
                <select className="form-select" value={provRole} onChange={e => setProvRole(e.target.value as any)}>
                  <option value="super_admin">Institution Admin (Level 2)</option>
                  <option value="teacher">Teacher / Proctor (Level 3)</option>
                  <option value="student">Student / Candidate (Level 4)</option>
                </select>
              </div>
              <div className="form-group">
                <label className="form-label">Full Name</label>
                <input type="text" className="form-input" value={provName} onChange={e => setProvName(e.target.value)} required />
              </div>
              <div className="form-group">
                <label className="form-label">Email Address</label>
                <input type="email" className="form-input" value={provEmail} onChange={e => setProvEmail(e.target.value)} required />
              </div>
              {provRole === 'student' && (
                <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 10 }}>
                  <div className="form-group">
                    <label className="form-label">Enrollment ID</label>
                    <input type="text" className="form-input" value={provRoll} onChange={e => setProvRoll(e.target.value)} placeholder="STU-2001" />
                  </div>
                  <div className="form-group">
                    <label className="form-label">Department</label>
                    <input type="text" className="form-input" value={provDept} onChange={e => setProvDept(e.target.value)} />
                  </div>
                </div>
              )}
              <div style={{ display: 'flex', gap: 10, justifyContent: 'flex-end', marginTop: 18 }}>
                <button type="button" className="btn btn-secondary" onClick={() => setShowProvisionModal(false)}>Cancel</button>
                <button type="submit" className="btn btn-primary">Create &amp; Generate Password</button>
              </div>
            </form>
          </div>
        </div>
      )}
    </ConsoleShell>
  );
};
