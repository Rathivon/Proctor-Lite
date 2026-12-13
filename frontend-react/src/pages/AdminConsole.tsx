import React, { useCallback, useEffect, useMemo, useState } from 'react';
import {
  AlertTriangle,
  BookOpen,
  CheckCircle2,
  Download,
  Eye,
  FileBarChart2,
  KeyRound,
  LayoutDashboard,
  Lock,
  Monitor,
  Plus,
  RefreshCw,
  Settings,
  Shield,
  Trash2,
  UserCheck,
  Users,
} from 'lucide-react';
import { ConsoleShell, type NavItemSpec, type SearchHit } from '../components/ConsoleShell';
import { apiFetch, apiUrl, wsUrl } from '../lib/api';
import { DEFAULT_POLICY, useAppContext } from '../lib/authContext';
import type { ExamItem, SessionItem, TenantPolicy, VerificationItem } from '../lib/types';

export const AdminConsole: React.FC = () => {
  const {
    ownerToken,
    ownerUser,
    adminToken,
    adminUser,
    preview,
    setAdminAuth,
    clearAdminAuth,
    hasCapability,
    isModuleEnabled,
    setPortal,
    toast,
  } = useAppContext();

  const activeToken = preview ? ownerToken : adminToken;
  const activeUser = preview ? ownerUser : adminUser;
  const activeTenantId = preview ? preview.tenantId : adminUser?.tenant_id || null;
  const isReadOnlyPreview = Boolean(preview && preview.mode !== 'authorized_action');

  // Standalone login state
  const [loginEmail, setLoginEmail] = useState('admin@apex.edu');
  const [loginPw, setLoginPw] = useState('');
  const [loginBusy, setLoginBusy] = useState(false);

  // Navigation & policy
  const [activeTab, setActiveTabState] = useState<string>(
    () => localStorage.getItem('proctor_admin_tab') || 'dashboard'
  );
  const setActiveTab = useCallback((tab: string) => {
    setActiveTabState(tab);
    localStorage.setItem('proctor_admin_tab', tab);
  }, []);
  const [policy, setPolicy] = useState<TenantPolicy>(preview?.policy || DEFAULT_POLICY);
  const [tenantName, setTenantName] = useState<string>(preview?.tenantName || 'Campus Admin Center');

  // Core datasets
  const [stats, setStats] = useState<any>({});
  const [sessions, setSessions] = useState<SessionItem[]>([]);
  const [exams, setExams] = useState<ExamItem[]>([]);
  const [verQueue, setVerQueue] = useState<VerificationItem[]>([]);
  const [verFilter, setVerFilter] = useState<'pending' | 'approved' | 'rejected' | 'all'>('pending');
  const [liveFrames, setLiveFrames] = useState<Record<string, string>>({});

  // Dashboard filters
  const [dashFilter, setDashFilter] = useState<'active' | 'flagged' | 'completed' | 'all'>('active');
  const [dashSearch, setDashSearch] = useState('');

  // Department Roster state
  const [departments, setDepartments] = useState<{ name: string; student_count: number }[]>([]);
  const [selectedDept, setSelectedDept] = useState('all');
  const [deptSearch, setDeptSearch] = useState('');
  const [deptStudents, setDeptStudents] = useState<any[]>([]);
  const [selectedStudentDetail, setSelectedStudentDetail] = useState<any | null>(null);

  // Assign students modal
  const [showAssignModal, setShowAssignModal] = useState(false);
  const [assignDept, setAssignDept] = useState('Computer Science');
  const [assignLines, setAssignLines] = useState('');
  const [assignResults, setAssignResults] = useState<any[] | null>(null);

  // Create exam modal
  const [showExamModal, setShowExamModal] = useState(false);
  const [examTitle, setExamTitle] = useState('');
  const [examCode, setExamCode] = useState('');
  const [examDuration, setExamDuration] = useState(30);
  const [examDesc, setExamDesc] = useState('');
  const [qText, setQText] = useState('Which algorithm guarantees O(n log n) worst-case sorting?');
  const [qOptA, setQOptA] = useState('QuickSort');
  const [qOptB, setQOptB] = useState('MergeSort');
  const [qCorrect, setQCorrect] = useState('B');

  // Session inspection modal
  const [inspectedDetail, setInspectedDetail] = useState<{ session: SessionItem; events: any[] } | null>(null);

  // Threshold settings & password change
  const [flagThreshold, setFlagThreshold] = useState(15);
  const [tabWeight, setTabWeight] = useState(2);
  const [screenShareReq, setScreenShareReq] = useState(true);
  const [cooldownSecs, setCooldownSecs] = useState(10);
  const [curPw, setCurPw] = useState('');
  const [newPw, setNewPw] = useState('');

  const loadPolicyAndData = useCallback(async () => {
    if (!activeToken) return;
    try {
      const opts = { token: activeToken, preview };
      if (activeTenantId) {
        try {
          const pData = await apiFetch<any>(`/api/v1/tenants/${activeTenantId}/permissions`, opts);
          setPolicy(pData);
          if (pData.name) setTenantName(pData.name);
          setFlagThreshold(pData.proctoring_thresholds?.flag_threshold ?? 15);
          setTabWeight(pData.proctoring_thresholds?.tab_weight ?? 2);
          setScreenShareReq(pData.proctoring_thresholds?.screen_share_required ?? true);
          setCooldownSecs(pData.proctoring_thresholds?.cooldown_seconds ?? 10);
        } catch {
          // use default policy
        }
      }

      const [stRes, sessRes, exRes] = await Promise.all([
        apiFetch('/api/stats', opts),
        apiFetch<SessionItem[]>('/api/sessions', opts),
        apiFetch<ExamItem[]>('/api/exams', opts),
      ]);
      setStats(stRes || {});
      setSessions(Array.isArray(sessRes) ? sessRes : []);
      setExams(Array.isArray(exRes) ? exRes : []);

      // Load verification queue if module enabled
      try {
        const qRes = await apiFetch<any>(`/api/v1/verification/queue?status=${verFilter}`, opts);
        setVerQueue(qRes.queue || []);
      } catch {
        setVerQueue([]);
      }

      // Load departments
      try {
        const dRes = await apiFetch<any>('/api/v1/users/departments', opts);
        setDepartments(dRes.departments || []);
      } catch {
        setDepartments([]);
      }
    } catch (err: any) {
      toast(err.message || 'Failed to load console data', 'error');
    }
  }, [activeToken, activeTenantId, preview, verFilter, toast]);

  useEffect(() => {
    loadPolicyAndData();
  }, [loadPolicyAndData]);

  // Load department students when roster filter changes
  const loadDeptStudents = useCallback(async () => {
    if (!activeToken) return;
    try {
      const qs = new URLSearchParams();
      if (selectedDept && selectedDept !== 'all') qs.set('department', selectedDept);
      if (deptSearch.trim()) qs.set('search', deptSearch.trim());
      const res = await apiFetch<any>(`/api/v1/users/students?${qs.toString()}`, { token: activeToken, preview });
      setDeptStudents(res.students || []);
    } catch {
      setDeptStudents([]);
    }
  }, [activeToken, preview, selectedDept, deptSearch]);

  useEffect(() => {
    if (activeTab === 'candidates') {
      loadDeptStudents();
    }
  }, [activeTab, loadDeptStudents]);

  // Live monitoring polling + WS stream when viewing Monitoring or Dashboard
  useEffect(() => {
    if (!activeToken) return;
    let ws: WebSocket | null = null;
    try {
      ws = new WebSocket(wsUrl(`/ws/admin?token=${encodeURIComponent(activeToken)}`));
      ws.onmessage = evt => {
        try {
          const msg = JSON.parse(evt.data);
          if (msg.type === 'CANDIDATE_FRAME' && msg.session_id && msg.frame) {
            setLiveFrames(prev => ({ ...prev, [msg.session_id]: msg.frame }));
          } else if (msg.type === 'CANDIDATE_OFFLINE' && msg.session_id) {
            setLiveFrames(prev => {
              const next = { ...prev };
              delete next[msg.session_id];
              return next;
            });
          } else if (
            msg.type === 'SESSION_CREATED' ||
            msg.type === 'SESSION_ENDED' ||
            msg.type === 'SESSION_UPDATED' ||
            msg.type === 'EXAM_SUBMITTED' ||
            msg.type === 'NEW_VIOLATION'
          ) {
            loadPolicyAndData();
          }
        } catch {
          // ignore malformed WS frames
        }
      };
    } catch {
      // silent fallback
    }

    const frameTimer = setInterval(() => {
      if (activeTab === 'monitoring' || activeTab === 'dashboard') {
        apiFetch<Record<string, string>>('/api/sessions/live-frames', { token: activeToken, preview })
          .then(f => setLiveFrames(f || {}))
          .catch(() => {});
      }
    }, 5000);

    return () => {
      clearInterval(frameTimer);
      if (ws) ws.close();
    };
  }, [activeToken, preview, activeTab, loadPolicyAndData]);

  const handleStandaloneLogin = async (e: React.FormEvent) => {
    e.preventDefault();
    setLoginBusy(true);
    try {
      const data = await apiFetch<any>('/api/v1/auth/login', {
        method: 'POST',
        body: JSON.stringify({ email: loginEmail.trim(), password: loginPw }),
      });
      if (!['owner', 'super_admin', 'teacher'].includes(data.user?.role)) {
        throw new Error('Administrative or Instructor privileges required.');
      }
      setAdminAuth(data.access_token, data.user, data.refresh_token);
      setLoginPw('');
      toast(`Signed in as ${data.user.full_name} (${data.user.role})`);
    } catch (err: any) {
      toast(err.message || 'Sign-in failed', 'error');
    } finally {
      setLoginBusy(false);
    }
  };

  const guardPreviewWrite = (): boolean => {
    if (isReadOnlyPreview) {
      toast('Read-Only Preview active. Click "Read-Only (Unlock Actions)" in the banner above to edit.', 'error');
      return false;
    }
    return true;
  };

  const handleInspectSession = async (sessionId: string) => {
    if (!activeToken) return;
    try {
      const data = await apiFetch<{ session: SessionItem; events: any[] }>(`/api/sessions/${sessionId}`, {
        token: activeToken,
        preview,
      });
      setInspectedDetail(data);
    } catch (err: any) {
      toast(err.message || 'Failed to inspect session', 'error');
    }
  };

  const handleRemoteAction = async (sessionId: string, action: 'pause' | 'terminate' | 'message') => {
    if (!guardPreviewWrite() || !activeToken) return;
    let body: any = {};
    if (action === 'message') {
      const msg = window.prompt('Enter real-time warning message for the candidate:', 'Please keep your face centered in the camera frame.');
      if (!msg) return;
      body = { message: msg };
    } else if (action === 'terminate') {
      const reason = window.prompt('Reason for remote termination:', 'Proctoring integrity violation');
      if (!reason) return;
      body = { reason };
    }
    try {
      await apiFetch(`/api/session/${sessionId}/${action}`, {
        method: 'POST',
        token: activeToken,
        preview,
        body: JSON.stringify(body),
      });
      toast(`Sent remote ${action} action`);
      loadPolicyAndData();
    } catch (err: any) {
      toast(err.message, 'error');
    }
  };

  const handleVerdictOverride = async (sessionId: string, status: string, cheating_status: string) => {
    if (!guardPreviewWrite() || !activeToken) return;
    try {
      await apiFetch(`/api/session/${sessionId}/status`, {
        method: 'POST',
        token: activeToken,
        preview,
        body: JSON.stringify({ status, cheating_status }),
      });
      toast(`Session updated to ${cheating_status.toUpperCase()}`);
      handleInspectSession(sessionId);
      loadPolicyAndData();
    } catch (err: any) {
      toast(err.message, 'error');
    }
  };

  const handleVerificationDecision = async (studentId: string, decision: 'approved' | 'rejected' | 'reupload') => {
    if (!guardPreviewWrite() || !activeToken) return;
    let rejection_reason: string | undefined;
    if (decision !== 'approved') {
      const reason = window.prompt(`Reason for ${decision}:`, 'ID photo unclear — please recapture');
      if (reason === null) return;
      rejection_reason = reason;
    }
    try {
      await apiFetch(`/api/v1/verification/${studentId}/review`, {
        method: 'POST',
        token: activeToken,
        preview,
        body: JSON.stringify({ decision, rejection_reason }),
      });
      toast(`Candidate verification marked ${decision}`);
      loadPolicyAndData();
    } catch (err: any) {
      toast(err.message, 'error');
    }
  };

  const handleCreateExam = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!guardPreviewWrite() || !activeToken) return;
    try {
      await apiFetch('/api/exams', {
        method: 'POST',
        token: activeToken,
        preview,
        body: JSON.stringify({
          title: examTitle.trim(),
          code: examCode.trim().toUpperCase(),
          duration_mins: Number(examDuration) || 30,
          total_marks: 100,
          pass_marks: 50,
          description: examDesc.trim(),
          questions: [
            {
              id: 'q1',
              question: qText,
              type: 'mcq',
              points: 100,
              options: [
                { key: 'A', text: qOptA },
                { key: 'B', text: qOptB },
              ],
              correct: qCorrect,
            },
          ],
        }),
      });
      setShowExamModal(false);
      setExamTitle('');
      setExamCode('');
      setExamDesc('');
      toast('Exam created & published');
      loadPolicyAndData();
    } catch (err: any) {
      toast(err.message, 'error');
    }
  };

  const handleDeleteExam = async (ex: ExamItem) => {
    if (!guardPreviewWrite() || !activeToken) return;
    if (!window.confirm(`Delete exam ${ex.code} (${ex.title})?`)) return;
    try {
      await apiFetch(`/api/exams/${ex.id}`, { method: 'DELETE', token: activeToken, preview });
      toast(`Deleted exam ${ex.code}`);
      loadPolicyAndData();
    } catch (err: any) {
      toast(err.message, 'error');
    }
  };

  const handleAssignStudents = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!guardPreviewWrite() || !activeToken) return;
    const rows = assignLines
      .split('\n')
      .map(l => l.trim())
      .filter(Boolean)
      .map(line => {
        const parts = line.split(',').map(p => p.trim());
        return { email: parts[0], full_name: parts[1] || '', enrollment_id: parts[2] || '' };
      });
    if (rows.length === 0) {
      toast('Enter at least one student email line', 'error');
      return;
    }
    try {
      const res = await apiFetch<any>('/api/v1/users/students/assign', {
        method: 'POST',
        token: activeToken,
        preview,
        body: JSON.stringify({
          department: assignDept.trim(),
          tenant_id: activeTenantId || undefined,
          students: rows,
        }),
      });
      setAssignResults(res.results || []);
      toast(`Assigned ${res.assigned_count} student(s) to ${res.department}`);
      loadDeptStudents();
      loadPolicyAndData();
    } catch (err: any) {
      toast(err.message, 'error');
    }
  };

  const handleResetStudentPassword = async (studentId: string, email: string) => {
    if (!guardPreviewWrite() || !activeToken) return;
    if (!window.confirm(`Generate new 10-character password for ${email}?`)) return;
    try {
      const res = await apiFetch<any>(`/api/v1/users/${studentId}/reset-password`, {
        method: 'POST',
        token: activeToken,
        preview,
        body: JSON.stringify({}),
      });
      window.alert(`New temporary password for ${email}:\n\n${res.generated_password}\n\nShare securely with the student.`);
    } catch (err: any) {
      toast(err.message, 'error');
    }
  };

  const handleExportCsv = () => {
    if (!hasCapability('reports.export', policy) && !preview) {
      toast('CSV export capability is restricted by institution policy.', 'error');
      return;
    }
    const headers = ['Session ID', 'Candidate', 'Email', 'Exam Code', 'Status', 'Cheating Verdict', 'Risk Score', 'Score %', 'Started At'];
    const csvRows = [
      headers.join(','),
      ...sessions.map(s =>
        [
          s.id,
          `"${(s.candidate_name || '').replace(/"/g, '""')}"`,
          `"${(s.student_email || '').replace(/"/g, '""')}"`,
          s.exam_code,
          s.status,
          s.cheating_status,
          s.risk_score,
          s.percentage ?? '',
          s.started_at,
        ].join(',')
      ),
    ];
    const blob = new Blob([csvRows.join('\n')], { type: 'text/csv;charset=utf-8;' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `proctorlite_sessions_${new Date().toISOString().slice(0, 10)}.csv`;
    a.click();
    URL.revokeObjectURL(url);
    toast(`Exported ${sessions.length} session(s) to CSV`);
  };

  const handleSaveThresholds = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!guardPreviewWrite() || !activeToken || !activeTenantId) return;
    try {
      await apiFetch(`/api/v1/tenants/${activeTenantId}/settings`, {
        method: 'PUT',
        token: activeToken,
        preview,
        body: JSON.stringify({
          flag_threshold: Number(flagThreshold),
          tab_weight: Number(tabWeight),
          screen_share_required: Boolean(screenShareReq),
          cooldown_seconds: Number(cooldownSecs),
        }),
      });
      toast('Proctoring thresholds persisted');
      loadPolicyAndData();
    } catch (err: any) {
      toast(err.message, 'error');
    }
  };

  const handleChangeOwnPassword = async (e: React.FormEvent) => {
    e.preventDefault();
    if (isReadOnlyPreview || preview) {
      toast('Change own password is only active on standalone sign-in.', 'info');
      return;
    }
    if (!activeToken) return;
    try {
      await apiFetch('/api/v1/auth/change-password', {
        method: 'POST',
        token: activeToken,
        body: JSON.stringify({ current_password: curPw, new_password: newPw }),
      });
      setCurPw('');
      setNewPw('');
      toast('Password updated successfully');
    } catch (err: any) {
      toast(err.message, 'error');
    }
  };

  const openOfficialReport = async (sessionId: string, format: 'html' | 'pdf') => {
    if (!activeToken) return;
    const params = new URLSearchParams({ format, token: activeToken });
    if (preview?.tenantId) {
      // Pass fetch with X-Preview-Tenant-ID and open blob so Preview headers work seamlessly on reports too
      try {
        const res = await fetch(apiUrl(`/api/sessions/${sessionId}/report?format=${format}`), {
          headers: {
            Authorization: `Bearer ${activeToken}`,
            'X-Preview-Tenant-ID': preview.tenantId,
            'X-Preview-Mode': preview.mode,
          },
        });
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        const blob = await res.blob();
        const url = URL.createObjectURL(blob);
        window.open(url, '_blank', 'noopener');
      } catch (err: any) {
        toast(err.message || 'Failed to open report', 'error');
      }
      return;
    }
    window.open(apiUrl(`/api/sessions/${sessionId}/report?${params.toString()}`), '_blank', 'noopener');
  };

  const filteredSessions = useMemo(() => {
    const q = dashSearch.trim().toLowerCase();
    return sessions.filter(s => {
      if (dashFilter === 'active' && s.status !== 'active') return false;
      if (dashFilter === 'flagged' && s.status !== 'flagged' && s.cheating_status !== 'cheated') return false;
      if (dashFilter === 'completed' && s.status !== 'completed') return false;
      if (!q) return true;
      return (
        (s.candidate_name || '').toLowerCase().includes(q) ||
        (s.exam_code || '').toLowerCase().includes(q) ||
        (s.student_email || '').toLowerCase().includes(q) ||
        s.id.toLowerCase().includes(q)
      );
    });
  }, [sessions, dashFilter, dashSearch]);

  const flaggedSessions = useMemo(
    () => sessions.filter(s => s.status === 'flagged' || s.cheating_status === 'cheated'),
    [sessions]
  );

  // Build visible navigation items respecting Level 2 (Admin) vs Level 3 (Teacher) & enabled modules
  const navItems: NavItemSpec[] = useMemo(() => {
    const items: NavItemSpec[] = [
      { id: 'dashboard', label: 'Dashboard', icon: <LayoutDashboard size={17} /> },
    ];
    if (isModuleEnabled('live_monitoring', policy)) {
      items.push({ id: 'monitoring', label: 'Live Monitoring', icon: <Monitor size={17} />, badge: stats.active_sessions });
    }
    if (isModuleEnabled('verification_queue', policy)) {
      items.push({ id: 'verification', label: 'Verification Queue', icon: <UserCheck size={17} />, badge: verQueue.filter(v => v.verification_status === 'pending').length, badgeTone: 'warn' });
    }
    items.push({ id: 'exams', label: 'Exams', icon: <BookOpen size={17} /> });
    if (isModuleEnabled('department_roster', policy) && (hasCapability('students.assign', policy) || Boolean(preview) || activeUser?.role !== 'teacher')) {
      items.push({ id: 'candidates', label: 'Department Roster', icon: <Users size={17} /> });
    }
    items.push({ id: 'flagged', label: 'Flagged Activity', icon: <AlertTriangle size={17} />, badge: flaggedSessions.length, badgeTone: 'danger' });
    if (isModuleEnabled('audit_reports', policy)) {
      items.push({ id: 'reports', label: 'Reports & Export', icon: <FileBarChart2 size={17} /> });
    }
    if (hasCapability('settings.manage', policy) || Boolean(preview)) {
      items.push({ id: 'settings', label: 'Settings', icon: <Settings size={17} /> });
    }
    return items;
  }, [policy, stats.active_sessions, verQueue, flaggedSessions.length, preview, activeUser?.role, hasCapability, isModuleEnabled]);

  const searchHits: SearchHit[] = useMemo(() => {
    const hits: SearchHit[] = [];
    sessions.slice(0, 25).forEach(s => {
      hits.push({
        id: `s-${s.id}`,
        group: 'Session',
        title: s.candidate_name,
        subtitle: `${s.exam_code} • Risk ${s.risk_score}`,
        statusText: s.status.toUpperCase(),
        onSelect: () => handleInspectSession(s.id),
      });
    });
    exams.forEach(ex => {
      hits.push({
        id: `ex-${ex.id}`,
        group: 'Exam',
        title: `${ex.code} — ${ex.title}`,
        subtitle: `${ex.duration_mins} mins • ${ex.question_count ?? ex.questions?.length ?? 0} questions`,
        onSelect: () => setActiveTab('exams'),
      });
    });
    return hits;
  }, [sessions, exams]);

  // Standalone login gate
  if (!activeToken || !activeUser) {
    return (
      <div style={{ minHeight: '100vh', background: 'var(--bg-primary)', display: 'flex', alignItems: 'center', justifyContent: 'center', padding: 20 }}>
        <div className="glass-panel" style={{ maxWidth: 430, width: '100%', padding: 30 }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: 10, marginBottom: 18 }}>
            <div style={{ width: 38, height: 38, borderRadius: 'var(--radius-sm)', background: 'var(--accent-primary)', color: '#fff', display: 'flex', alignItems: 'center', justifyContent: 'center' }}>
              <Shield size={20} />
            </div>
            <div>
              <h2 style={{ fontSize: 19, fontWeight: 700, margin: 0 }}>Institution Admin &amp; Teacher</h2>
              <div style={{ fontSize: 12, color: 'var(--text-muted)' }}>Authenticated Multi-Tenant Proctoring Center</div>
            </div>
          </div>
          <form onSubmit={handleStandaloneLogin}>
            <div className="form-group">
              <label className="form-label">Institutional Email</label>
              <input type="email" className="form-input" value={loginEmail} onChange={e => setLoginEmail(e.target.value)} required />
            </div>
            <div className="form-group">
              <label className="form-label">Password</label>
              <input type="password" className="form-input" value={loginPw} onChange={e => setLoginPw(e.target.value)} placeholder="Enter password" required />
            </div>
            <button type="submit" className="btn btn-primary" style={{ width: '100%', marginTop: 8 }} disabled={loginBusy}>
              {loginBusy ? 'Signing In...' : 'Sign In to Campus Center'}
            </button>
          </form>
          <div style={{ marginTop: 18, paddingTop: 14, borderTop: '1px solid var(--border-subtle)', display: 'flex', justifyContent: 'space-between' }}>
            <button type="button" className="btn btn-secondary" style={{ fontSize: 12 }} onClick={() => setPortal('owner')}>
              Owner Studio
            </button>
            <button type="button" className="btn btn-secondary" style={{ fontSize: 12 }} onClick={() => setPortal('student')}>
              Student Portal
            </button>
          </div>
        </div>
      </div>
    );
  }

  const isTeacher = activeUser.role === 'teacher' && !preview;
  const roleLabel = preview
    ? isReadOnlyPreview
      ? 'OWNER PREVIEW (READ-ONLY)'
      : 'OWNER PREVIEW (AUTHORIZED)'
    : isTeacher
    ? 'TEACHER / INVIGILATOR'
    : 'INSTITUTION ADMIN';

  return (
    <ConsoleShell
      consoleKind="admin"
      brandTitle={tenantName}
      brandSubtitle={isTeacher ? 'Teacher Proctoring Console' : 'Campus Admin Center'}
      navItems={navItems}
      activeTab={activeTab}
      onTabChange={setActiveTab}
      roleLabel={roleLabel}
      userName={activeUser.full_name}
      userEmail={activeUser.email}
      sidebarFooterTitle={tenantName}
      sidebarFooterDesc={
        isReadOnlyPreview
          ? 'Inspecting institution configuration safely without impersonation.'
          : isTeacher
          ? 'Scoped to institution verification queue, live monitoring, and reports.'
          : 'Full institutional authority within your organization boundaries.'
      }
      searchPlaceholder="Search candidates, exams, or session IDs..."
      searchHits={searchHits}
      onSignOut={clearAdminAuth}
      topRightExtra={
        hasCapability('exams.manage', policy) && (
          <button type="button" className="btn btn-primary" style={{ fontSize: 12.5, padding: '6px 12px' }} onClick={() => setShowExamModal(true)}>
            <Plus size={14} />
            <span>Create Exam</span>
          </button>
        )
      }
    >
      {/* VIEW 1: DASHBOARD */}
      {activeTab === 'dashboard' && (
        <>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 18, flexWrap: 'wrap', gap: 12 }}>
            <div>
              <h1 style={{ fontSize: 22, fontWeight: 700, margin: 0 }}>Operations Overview</h1>
              <div style={{ fontSize: 13, color: 'var(--text-secondary)', marginTop: 3 }}>
                Real-time assessment integrity metrics and active proctored sessions for {tenantName}.
              </div>
            </div>
            <button type="button" className="btn btn-secondary" onClick={loadPolicyAndData}>
              <RefreshCw size={14} />
              <span>Refresh</span>
            </button>
          </div>

          <div className="kpi-grid" style={{ marginBottom: 20 }}>
            <div className="kpi-card">
              <div className="kpi-label">Total Sessions</div>
              <div className="kpi-value">{stats.total_sessions ?? 0}</div>
            </div>
            <div className="kpi-card">
              <div className="kpi-label">Active Monitoring</div>
              <div className="kpi-value" style={{ color: 'var(--accent-emerald)' }}>{stats.active_sessions ?? 0}</div>
            </div>
            <div className="kpi-card">
              <div className="kpi-label">Flagged High Risk</div>
              <div className="kpi-value" style={{ color: 'var(--accent-rose)' }}>{stats.flagged_sessions ?? 0}</div>
            </div>
            <div className="kpi-card">
              <div className="kpi-label">Completed</div>
              <div className="kpi-value">{stats.completed_sessions ?? 0}</div>
            </div>
          </div>

          <div style={{ display: 'grid', gridTemplateColumns: 'minmax(0, 2.2fr) minmax(260px, 1fr)', gap: 18 }}>
            <div className="glass-panel" style={{ padding: 20 }}>
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 14, flexWrap: 'wrap', gap: 10 }}>
                <input
                  type="text"
                  className="form-input"
                  placeholder="Filter candidate or exam..."
                  value={dashSearch}
                  onChange={e => setDashSearch(e.target.value)}
                  style={{ maxWidth: 260 }}
                />
                <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
                  {(['active', 'flagged', 'completed', 'all'] as const).map(f => (
                    <button
                      key={f}
                      type="button"
                      className={`btn ${dashFilter === f ? 'btn-primary' : 'btn-secondary'}`}
                      style={{ fontSize: 12, padding: '5px 10px', textTransform: 'capitalize' }}
                      onClick={() => setDashFilter(f)}
                    >
                      {f}
                    </button>
                  ))}
                </div>
              </div>

              <div className="table-scroll-x">
                <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 13 }}>
                  <thead>
                    <tr style={{ borderBottom: '1px solid var(--border-subtle)', color: 'var(--text-muted)', textAlign: 'left', fontSize: 11.5, textTransform: 'uppercase' }}>
                      <th style={{ padding: '8px 10px' }}>Candidate</th>
                      <th style={{ padding: '8px 10px' }}>Exam</th>
                      <th style={{ padding: '8px 10px' }}>Status</th>
                      <th style={{ padding: '8px 10px' }}>Risk</th>
                      <th style={{ padding: '8px 10px' }}>Score</th>
                      <th style={{ padding: '8px 10px', textAlign: 'right' }}>Action</th>
                    </tr>
                  </thead>
                  <tbody>
                    {filteredSessions.length === 0 ? (
                      <tr>
                        <td colSpan={6} style={{ padding: 28, textAlign: 'center', color: 'var(--text-muted)' }}>
                          No {dashFilter === 'all' ? '' : dashFilter} sessions found.
                        </td>
                      </tr>
                    ) : (
                      filteredSessions.slice(0, 25).map(s => (
                        <tr key={s.id} style={{ borderBottom: '1px solid var(--border-subtle)' }}>
                          <td style={{ padding: '10px' }}>
                            <div style={{ fontWeight: 600 }}>{s.candidate_name}</div>
                            <div style={{ fontSize: 11, fontFamily: 'var(--font-mono)', color: 'var(--text-muted)' }}>{s.id.slice(0, 8)}</div>
                          </td>
                          <td style={{ padding: '10px', fontFamily: 'var(--font-mono)' }}>{s.exam_code}</td>
                          <td style={{ padding: '10px' }}>
                            <span className={`badge ${s.status === 'flagged' ? 'badge-flagged' : s.status === 'active' ? 'badge-active' : 'badge-completed'}`}>
                              {s.status}
                            </span>
                          </td>
                          <td style={{ padding: '10px', fontWeight: 700, color: s.risk_score >= flagThreshold ? 'var(--accent-rose)' : 'var(--text-primary)' }}>
                            {s.risk_score.toFixed(1)}
                          </td>
                          <td style={{ padding: '10px' }}>{s.percentage !== null && s.percentage !== undefined ? `${s.percentage}%` : '--'}</td>
                          <td style={{ padding: '10px', textAlign: 'right' }}>
                            <button type="button" className="btn btn-primary" style={{ fontSize: 11.5, padding: '4px 10px' }} onClick={() => handleInspectSession(s.id)}>
                              <Eye size={12} />
                              <span>Inspect</span>
                            </button>
                          </td>
                        </tr>
                      ))
                    )}
                  </tbody>
                </table>
              </div>
            </div>

            {/* Meaningful Policy & Queue Alert Card (replaces redirect-only Quick Actions) */}
            <div style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
              <div className="glass-panel" style={{ padding: 18 }}>
                <h3 style={{ fontSize: 14, fontWeight: 700, marginBottom: 10 }}>Institution Policy Snapshot</h3>
                <div style={{ display: 'flex', flexDirection: 'column', gap: 8, fontSize: 12.5 }}>
                  <div style={{ display: 'flex', justifyContent: 'space-between' }}>
                    <span style={{ color: 'var(--text-muted)' }}>Flag Threshold:</span>
                    <strong>{policy.proctoring_thresholds.flag_threshold} pts</strong>
                  </div>
                  <div style={{ display: 'flex', justifyContent: 'space-between' }}>
                    <span style={{ color: 'var(--text-muted)' }}>Screen Share Required:</span>
                    <strong>{policy.proctoring_thresholds.screen_share_required ? 'Enforced' : 'Optional'}</strong>
                  </div>
                  <div style={{ display: 'flex', justifyContent: 'space-between' }}>
                    <span style={{ color: 'var(--text-muted)' }}>Coding Module:</span>
                    <strong>{policy.modules.coding_module ? 'Enabled' : 'Disabled'}</strong>
                  </div>
                  <div style={{ display: 'flex', justifyContent: 'space-between' }}>
                    <span style={{ color: 'var(--text-muted)' }}>Self-Signup Queue:</span>
                    <strong>{policy.permissions.student['portal.unassigned_entry'] ? 'Allowed' : 'Pre-Assigned Only'}</strong>
                  </div>
                </div>
              </div>

              <div className="glass-panel" style={{ padding: 18 }}>
                <h3 style={{ fontSize: 14, fontWeight: 700, marginBottom: 8 }}>Verification Attention</h3>
                <div style={{ fontSize: 26, fontWeight: 700, color: 'var(--accent-amber)' }}>
                  {verQueue.filter(v => v.verification_status === 'pending').length}
                </div>
                <div style={{ fontSize: 12, color: 'var(--text-muted)', marginBottom: 12 }}>
                  Candidate identity submissions awaiting instructor review.
                </div>
                {verQueue.slice(0, 3).map(v => (
                  <div key={v.student_id} style={{ padding: '8px 0', borderTop: '1px solid var(--border-subtle)', fontSize: 12 }}>
                    <strong>{v.full_name}</strong> • <span style={{ color: 'var(--text-muted)' }}>{v.enrollment_id}</span>
                  </div>
                ))}
              </div>
            </div>
          </div>
        </>
      )}

      {/* VIEW 2: LIVE MONITORING */}
      {activeTab === 'monitoring' && (
        <div className="glass-panel" style={{ padding: 20 }}>
          <h2 style={{ fontSize: 18, fontWeight: 700, marginBottom: 14 }}>Live Candidate Monitoring Feeds</h2>
          {sessions.filter(s => s.status === 'active').length === 0 ? (
            <div style={{ padding: 36, textAlign: 'center', color: 'var(--text-muted)' }}>
              No active candidate sessions currently streaming.
            </div>
          ) : (
            <div className="inst-grid">
              {sessions
                .filter(s => s.status === 'active')
                .map(s => {
                  const frame = liveFrames[s.id];
                  return (
                    <div key={s.id} className="inst-card">
                      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                        <div>
                          <div style={{ fontWeight: 700 }}>{s.candidate_name}</div>
                          <div style={{ fontSize: 12, color: 'var(--text-muted)', fontFamily: 'var(--font-mono)' }}>{s.exam_code}</div>
                        </div>
                        <span className="badge badge-active">Risk: {s.risk_score.toFixed(1)}</span>
                      </div>
                      <div style={{ height: 170, background: '#05080f', borderRadius: 4, overflow: 'hidden', display: 'flex', alignItems: 'center', justifyContent: 'center' }}>
                        {frame ? (
                          <img src={frame.startsWith('data:') ? frame : `data:image/jpeg;base64,${frame}`} alt={s.candidate_name} style={{ width: '100%', height: '100%', objectFit: 'cover' }} />
                        ) : (
                          <span style={{ fontSize: 12, color: '#64748b' }}>Awaiting webcam telemetry...</span>
                        )}
                      </div>
                      {hasCapability('proctoring.remote_actions', policy) && (
                        <div style={{ display: 'flex', gap: 6 }}>
                          <button type="button" className="btn btn-secondary" style={{ flex: 1, fontSize: 11.5 }} onClick={() => handleRemoteAction(s.id, 'message')}>
                            Warn
                          </button>
                          <button type="button" className="btn btn-secondary" style={{ flex: 1, fontSize: 11.5 }} onClick={() => handleRemoteAction(s.id, 'pause')}>
                            Pause
                          </button>
                          <button type="button" className="btn btn-secondary" style={{ flex: 1, fontSize: 11.5, color: 'var(--accent-rose)' }} onClick={() => handleRemoteAction(s.id, 'terminate')}>
                            Terminate
                          </button>
                        </div>
                      )}
                    </div>
                  );
                })}
            </div>
          )}
        </div>
      )}

      {/* VIEW 3: VERIFICATION QUEUE */}
      {activeTab === 'verification' && (
        <div className="glass-panel" style={{ padding: 20 }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 16, flexWrap: 'wrap', gap: 10 }}>
            <h2 style={{ fontSize: 18, fontWeight: 700, margin: 0 }}>Candidate Identity &amp; Biometric Queue</h2>
            <div style={{ display: 'flex', gap: 6 }}>
              {(['pending', 'approved', 'rejected', 'all'] as const).map(f => (
                <button
                  key={f}
                  type="button"
                  className={`btn ${verFilter === f ? 'btn-primary' : 'btn-secondary'}`}
                  style={{ fontSize: 12, padding: '5px 10px', textTransform: 'capitalize' }}
                  onClick={() => setVerFilter(f)}
                >
                  {f}
                </button>
              ))}
            </div>
          </div>

          {verQueue.length === 0 ? (
            <div style={{ padding: 36, textAlign: 'center', color: 'var(--text-muted)' }}>No verification submissions in this filter.</div>
          ) : (
            <div className="inst-grid">
              {verQueue.map(v => (
                <div key={v.student_id} className="inst-card">
                  <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start' }}>
                    <div>
                      <div style={{ fontWeight: 700 }}>{v.full_name}</div>
                      <div style={{ fontSize: 12, color: 'var(--text-muted)' }}>
                        {v.email} • {v.enrollment_id}
                      </div>
                    </div>
                    <span className={`badge ${v.verification_status === 'approved' ? 'badge-clean' : v.verification_status === 'pending' ? 'badge-warning' : 'badge-flagged'}`}>
                      {v.verification_status}
                    </span>
                  </div>

                  <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 8 }}>
                    <div style={{ background: 'var(--bg-secondary)', borderRadius: 4, padding: 6, textAlign: 'center' }}>
                      <div style={{ fontSize: 10.5, color: 'var(--text-muted)', marginBottom: 4 }}>Live Face</div>
                      {v.photo_url ? (
                        <img src={apiUrl(v.photo_url)} alt="Face" style={{ width: '100%', height: 110, objectFit: 'cover', borderRadius: 4 }} />
                      ) : (
                        <div style={{ height: 110, display: 'flex', alignItems: 'center', justifyContent: 'center', fontSize: 11, color: 'var(--text-muted)' }}>No Photo</div>
                      )}
                    </div>
                    <div style={{ background: 'var(--bg-secondary)', borderRadius: 4, padding: 6, textAlign: 'center' }}>
                      <div style={{ fontSize: 10.5, color: 'var(--text-muted)', marginBottom: 4 }}>Photo ID Card</div>
                      {v.id_card_url ? (
                        <img src={apiUrl(v.id_card_url)} alt="ID Card" style={{ width: '100%', height: 110, objectFit: 'cover', borderRadius: 4 }} />
                      ) : (
                        <div style={{ height: 110, display: 'flex', alignItems: 'center', justifyContent: 'center', fontSize: 11, color: 'var(--text-muted)' }}>No ID Card</div>
                      )}
                    </div>
                  </div>

                  {hasCapability('verification.review', policy) && (
                    <div style={{ display: 'flex', gap: 6 }}>
                      <button type="button" className="btn btn-primary" style={{ flex: 1, fontSize: 12 }} onClick={() => handleVerificationDecision(v.student_id, 'approved')}>
                        Approve
                      </button>
                      <button type="button" className="btn btn-secondary" style={{ flex: 1, fontSize: 12 }} onClick={() => handleVerificationDecision(v.student_id, 'reupload')}>
                        Re-Capture
                      </button>
                      <button type="button" className="btn btn-secondary" style={{ fontSize: 12, color: 'var(--accent-rose)' }} onClick={() => handleVerificationDecision(v.student_id, 'rejected')}>
                        Reject
                      </button>
                    </div>
                  )}
                </div>
              ))}
            </div>
          )}
        </div>
      )}

      {/* VIEW 4: EXAMS */}
      {activeTab === 'exams' && (
        <div className="glass-panel" style={{ padding: 20 }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 16 }}>
            <h2 style={{ fontSize: 18, fontWeight: 700, margin: 0 }}>Institution Examinations</h2>
            {hasCapability('exams.manage', policy) && (
              <button type="button" className="btn btn-primary" onClick={() => setShowExamModal(true)}>
                <Plus size={14} />
                <span>Create Exam</span>
              </button>
            )}
          </div>
          <div className="inst-grid">
            {exams.map(ex => (
              <div key={ex.id} className="inst-card">
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start' }}>
                  <div>
                    <span className="badge badge-completed" style={{ fontFamily: 'var(--font-mono)', marginBottom: 6 }}>
                      {ex.code}
                    </span>
                    <div style={{ fontWeight: 700, fontSize: 15 }}>{ex.title}</div>
                  </div>
                  {hasCapability('exams.manage', policy) && (
                    <button type="button" className="btn btn-secondary" style={{ padding: 6, color: 'var(--accent-rose)' }} onClick={() => handleDeleteExam(ex)} title="Delete Exam">
                      <Trash2 size={14} />
                    </button>
                  )}
                </div>
                <div style={{ fontSize: 12.5, color: 'var(--text-secondary)' }}>{ex.description || 'Assessment ready'}</div>
                <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 12, color: 'var(--text-muted)', paddingTop: 8, borderTop: '1px solid var(--border-subtle)' }}>
                  <span>{ex.duration_mins} mins • {ex.question_count ?? ex.questions?.length ?? 0} questions</span>
                  <span>{ex.total_submissions ?? 0} submissions</span>
                </div>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* VIEW 5: CONSOLIDATED DEPARTMENT STUDENT ROSTER & LIFECYCLE */}
      {activeTab === 'candidates' && (
        <div className="glass-panel" style={{ padding: 20 }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 16, flexWrap: 'wrap', gap: 10 }}>
            <div>
              <h2 style={{ fontSize: 18, fontWeight: 700, margin: 0 }}>Department Student Roster</h2>
              <div style={{ fontSize: 12.5, color: 'var(--text-muted)' }}>
                Assign students by email, inspect profiles/session history, and reset 10-character passwords.
              </div>
            </div>
            {hasCapability('students.assign', policy) && (
              <button
                type="button"
                className="btn btn-primary"
                onClick={() => {
                  setAssignResults(null);
                  setShowAssignModal(true);
                }}
              >
                <Plus size={14} />
                <span>Assign Students by Department</span>
              </button>
            )}
          </div>

          <div style={{ display: 'grid', gridTemplateColumns: '220px minmax(0, 1fr)', gap: 16 }}>
            <div style={{ border: '1px solid var(--border-subtle)', borderRadius: 6, padding: 10, height: 'fit-content' }}>
              <div style={{ fontSize: 11, fontWeight: 700, textTransform: 'uppercase', color: 'var(--text-muted)', marginBottom: 8 }}>Departments</div>
              <button
                type="button"
                className={`btn ${selectedDept === 'all' ? 'btn-primary' : 'btn-secondary'}`}
                style={{ width: '100%', justifyContent: 'space-between', marginBottom: 6, fontSize: 12.5 }}
                onClick={() => setSelectedDept('all')}
              >
                <span>All Departments</span>
              </button>
              {departments.map(d => (
                <button
                  key={d.name}
                  type="button"
                  className={`btn ${selectedDept === d.name ? 'btn-primary' : 'btn-secondary'}`}
                  style={{ width: '100%', justifyContent: 'space-between', marginBottom: 6, fontSize: 12.5 }}
                  onClick={() => setSelectedDept(d.name)}
                >
                  <span>{d.name}</span>
                  <span>{d.student_count}</span>
                </button>
              ))}
            </div>

            <div>
              <input
                type="text"
                className="form-input"
                placeholder="Search student name, email, or enrollment ID..."
                value={deptSearch}
                onChange={e => setDeptSearch(e.target.value)}
                style={{ marginBottom: 12, maxWidth: 340 }}
              />
              <div className="table-scroll-x">
                <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 13 }}>
                  <thead>
                    <tr style={{ borderBottom: '1px solid var(--border-subtle)', color: 'var(--text-muted)', textAlign: 'left', fontSize: 11, textTransform: 'uppercase' }}>
                      <th style={{ padding: '8px 10px' }}>Student</th>
                      <th style={{ padding: '8px 10px' }}>Enrollment</th>
                      <th style={{ padding: '8px 10px' }}>Department</th>
                      <th style={{ padding: '8px 10px' }}>Profile State</th>
                      <th style={{ padding: '8px 10px', textAlign: 'right' }}>Actions</th>
                    </tr>
                  </thead>
                  <tbody>
                    {deptStudents.map(st => (
                      <tr key={st.id} style={{ borderBottom: '1px solid var(--border-subtle)' }}>
                        <td style={{ padding: '10px' }}>
                          <div style={{ fontWeight: 600 }}>{st.full_name || 'Pending Name'}</div>
                          <div style={{ fontSize: 11.5, fontFamily: 'var(--font-mono)', color: 'var(--text-muted)' }}>{st.email}</div>
                        </td>
                        <td style={{ padding: '10px', fontFamily: 'var(--font-mono)' }}>{st.enrollment_id || 'Missing'}</td>
                        <td style={{ padding: '10px' }}>{st.department}</td>
                        <td style={{ padding: '10px' }}>
                          {st.missing_fields?.length > 0 ? (
                            <span className="badge badge-warning">Missing: {st.missing_fields.join(', ')}</span>
                          ) : (
                            <span className="badge badge-clean">{st.verification_status}</span>
                          )}
                        </td>
                        <td style={{ padding: '10px', textAlign: 'right' }}>
                          <div style={{ display: 'inline-flex', gap: 6 }}>
                            <button type="button" className="btn btn-secondary" style={{ fontSize: 11.5, padding: '4px 8px' }} onClick={() => setSelectedStudentDetail(st)}>
                              History
                            </button>
                            {hasCapability('students.assign', policy) && (
                              <button type="button" className="btn btn-secondary" style={{ fontSize: 11.5, padding: '4px 8px' }} onClick={() => handleResetStudentPassword(st.id, st.email)}>
                                <KeyRound size={12} />
                                <span>Reset PW</span>
                              </button>
                            )}
                          </div>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          </div>
        </div>
      )}

      {/* VIEW 6: FLAGGED ACTIVITY */}
      {activeTab === 'flagged' && (
        <div className="glass-panel" style={{ padding: 20 }}>
          <h2 style={{ fontSize: 18, fontWeight: 700, marginBottom: 14 }}>Flagged High-Risk Integrity Cases</h2>
          <div className="table-scroll-x">
            <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 13 }}>
              <thead>
                <tr style={{ borderBottom: '1px solid var(--border-subtle)', color: 'var(--text-muted)', textAlign: 'left', fontSize: 11.5, textTransform: 'uppercase' }}>
                  <th style={{ padding: '8px 10px' }}>Candidate</th>
                  <th style={{ padding: '8px 10px' }}>Exam</th>
                  <th style={{ padding: '8px 10px' }}>Risk Score</th>
                  <th style={{ padding: '8px 10px' }}>Violations</th>
                  <th style={{ padding: '8px 10px', textAlign: 'right' }}>Review</th>
                </tr>
              </thead>
              <tbody>
                {flaggedSessions.map(s => (
                  <tr key={s.id} style={{ borderBottom: '1px solid var(--border-subtle)' }}>
                    <td style={{ padding: '10px', fontWeight: 600 }}>{s.candidate_name}</td>
                    <td style={{ padding: '10px', fontFamily: 'var(--font-mono)' }}>{s.exam_code}</td>
                    <td style={{ padding: '10px', color: 'var(--accent-rose)', fontWeight: 700 }}>{s.risk_score.toFixed(1)}</td>
                    <td style={{ padding: '10px' }}>{s.violation_count ?? 0} events</td>
                    <td style={{ padding: '10px', textAlign: 'right' }}>
                      <button type="button" className="btn btn-primary" style={{ fontSize: 11.5, padding: '4px 10px' }} onClick={() => handleInspectSession(s.id)}>
                        Inspect Evidence
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* VIEW 7: REPORTS & EXPORTS */}
      {activeTab === 'reports' && (
        <div className="glass-panel" style={{ padding: 20 }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 16, flexWrap: 'wrap', gap: 10 }}>
            <div>
              <h2 style={{ fontSize: 18, fontWeight: 700, margin: 0 }}>Official Reports &amp; CSV Export</h2>
              <div style={{ fontSize: 12.5, color: 'var(--text-muted)' }}>Download signed HTML/PDF certificates or export filtered CSV records.</div>
            </div>
            <button type="button" className="btn btn-primary" onClick={handleExportCsv}>
              <Download size={14} />
              <span>Export Sessions CSV</span>
            </button>
          </div>
          <div className="table-scroll-x">
            <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 13 }}>
              <thead>
                <tr style={{ borderBottom: '1px solid var(--border-subtle)', color: 'var(--text-muted)', textAlign: 'left', fontSize: 11.5, textTransform: 'uppercase' }}>
                  <th style={{ padding: '8px 10px' }}>Candidate</th>
                  <th style={{ padding: '8px 10px' }}>Exam</th>
                  <th style={{ padding: '8px 10px' }}>Result</th>
                  <th style={{ padding: '8px 10px' }}>Integrity</th>
                  <th style={{ padding: '8px 10px', textAlign: 'right' }}>Download</th>
                </tr>
              </thead>
              <tbody>
                {sessions.slice(0, 50).map(s => (
                  <tr key={s.id} style={{ borderBottom: '1px solid var(--border-subtle)' }}>
                    <td style={{ padding: '10px', fontWeight: 600 }}>{s.candidate_name}</td>
                    <td style={{ padding: '10px', fontFamily: 'var(--font-mono)' }}>{s.exam_code}</td>
                    <td style={{ padding: '10px' }}>{s.percentage !== null && s.percentage !== undefined ? `${s.percentage}%` : '--'}</td>
                    <td style={{ padding: '10px' }}>
                      <span className={`badge ${s.cheating_status === 'clean' ? 'badge-clean' : 'badge-flagged'}`}>{s.cheating_status}</span>
                    </td>
                    <td style={{ padding: '10px', textAlign: 'right' }}>
                      <div style={{ display: 'inline-flex', gap: 6 }}>
                        <button type="button" className="btn btn-secondary" style={{ fontSize: 11.5, padding: '4px 10px' }} onClick={() => openOfficialReport(s.id, 'html')}>
                          HTML
                        </button>
                        <button type="button" className="btn btn-secondary" style={{ fontSize: 11.5, padding: '4px 10px' }} onClick={() => openOfficialReport(s.id, 'pdf')}>
                          PDF
                        </button>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* VIEW 8: INSTITUTION SETTINGS */}
      {activeTab === 'settings' && (
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(300px, 1fr))', gap: 18 }}>
          <form className="glass-panel" style={{ padding: 22 }} onSubmit={handleSaveThresholds}>
            <h2 style={{ fontSize: 17, fontWeight: 700, marginBottom: 14 }}>Proctoring Thresholds ({tenantName})</h2>
            <div className="form-group">
              <label className="form-label">Auto-Flag Risk Threshold</label>
              <input type="number" step="0.5" className="form-input" value={flagThreshold} onChange={e => setFlagThreshold(Number(e.target.value))} />
            </div>
            <div className="form-group">
              <label className="form-label">Tab-Switch Weight</label>
              <input type="number" step="0.5" className="form-input" value={tabWeight} onChange={e => setTabWeight(Number(e.target.value))} />
            </div>
            <div className="form-group">
              <label className="form-label">Violation Cooldown (seconds)</label>
              <input type="number" step="1" className="form-input" value={cooldownSecs} onChange={e => setCooldownSecs(Number(e.target.value))} />
            </div>
            <div className="form-group">
              <label className="form-label">Screen Share Enforcement</label>
              <select className="form-select" value={screenShareReq ? 'required' : 'optional'} onChange={e => setScreenShareReq(e.target.value === 'required')}>
                <option value="required">Mandatory Fullscreen / Tab Share Prompt</option>
                <option value="optional">Optional (Viewport Snapshot Fallback)</option>
              </select>
            </div>
            <button type="submit" className="btn btn-primary" disabled={isReadOnlyPreview}>
              {isReadOnlyPreview ? <Lock size={14} /> : <CheckCircle2 size={14} />}
              <span>{isReadOnlyPreview ? 'Locked in Read-Only Preview' : 'Save Thresholds'}</span>
            </button>
          </form>

          <form className="glass-panel" style={{ padding: 22 }} onSubmit={handleChangeOwnPassword}>
            <h2 style={{ fontSize: 17, fontWeight: 700, marginBottom: 14 }}>Change My Password</h2>
            <div className="form-group">
              <label className="form-label">Current Password</label>
              <input type="password" className="form-input" value={curPw} onChange={e => setCurPw(e.target.value)} required />
            </div>
            <div className="form-group">
              <label className="form-label">New Password (min 8 characters)</label>
              <input type="password" className="form-input" value={newPw} onChange={e => setNewPw(e.target.value)} minLength={8} required />
            </div>
            <button type="submit" className="btn btn-secondary" disabled={Boolean(preview)}>
              Update Account Password
            </button>
          </form>
        </div>
      )}

      {/* Create Exam Modal */}
      {showExamModal && (
        <div className="modal-overlay active" onClick={() => setShowExamModal(false)}>
          <div className="modal-content" onClick={e => e.stopPropagation()} style={{ maxWidth: 520 }}>
            <h2 style={{ fontSize: 18, fontWeight: 700, marginBottom: 14 }}>Create New Examination</h2>
            <form onSubmit={handleCreateExam}>
              <div style={{ display: 'grid', gridTemplateColumns: '2fr 1fr 1fr', gap: 10 }}>
                <div className="form-group">
                  <label className="form-label">Title</label>
                  <input type="text" className="form-input" value={examTitle} onChange={e => setExamTitle(e.target.value)} required placeholder="Algorithms Quiz" />
                </div>
                <div className="form-group">
                  <label className="form-label">Code</label>
                  <input type="text" className="form-input" value={examCode} onChange={e => setExamCode(e.target.value)} required placeholder="ALG301" />
                </div>
                <div className="form-group">
                  <label className="form-label">Mins</label>
                  <input type="number" className="form-input" value={examDuration} onChange={e => setExamDuration(Number(e.target.value))} min={5} />
                </div>
              </div>
              <div className="form-group">
                <label className="form-label">Description</label>
                <input type="text" className="form-input" value={examDesc} onChange={e => setExamDesc(e.target.value)} />
              </div>
              <div className="form-group">
                <label className="form-label">Starter Question</label>
                <input type="text" className="form-input" value={qText} onChange={e => setQText(e.target.value)} required />
              </div>
              <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr 90px', gap: 8 }}>
                <input type="text" className="form-input" value={qOptA} onChange={e => setQOptA(e.target.value)} placeholder="Option A" />
                <input type="text" className="form-input" value={qOptB} onChange={e => setQOptB(e.target.value)} placeholder="Option B" />
                <select className="form-select" value={qCorrect} onChange={e => setQCorrect(e.target.value)}>
                  <option value="A">A</option>
                  <option value="B">B</option>
                </select>
              </div>
              <div style={{ display: 'flex', gap: 10, justifyContent: 'flex-end', marginTop: 18 }}>
                <button type="button" className="btn btn-secondary" onClick={() => setShowExamModal(false)}>Cancel</button>
                <button type="submit" className="btn btn-primary">Publish Exam</button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* Assign Department Students Modal */}
      {showAssignModal && (
        <div className="modal-overlay active" onClick={() => setShowAssignModal(false)}>
          <div className="modal-content" onClick={e => e.stopPropagation()} style={{ maxWidth: 560 }}>
            <h2 style={{ fontSize: 18, fontWeight: 700, marginBottom: 6 }}>Assign Students to Department</h2>
            <p style={{ fontSize: 12.5, color: 'var(--text-muted)', marginBottom: 12 }}>
              One per line: <code>email, full_name, enrollment_id</code> (name/ID optional — missing fields prompt completion on student login).
            </p>
            <form onSubmit={handleAssignStudents}>
              <div className="form-group">
                <label className="form-label">Department Name</label>
                <input type="text" className="form-input" value={assignDept} onChange={e => setAssignDept(e.target.value)} required />
              </div>
              <div className="form-group">
                <label className="form-label">Student Roster Entries</label>
                <textarea
                  className="form-input"
                  rows={5}
                  value={assignLines}
                  onChange={e => setAssignLines(e.target.value)}
                  placeholder={'riya@apex.edu, Riya Singh, CS-201\nnewstudent@apex.edu'}
                />
              </div>
              {assignResults && (
                <div style={{ maxHeight: 150, overflowY: 'auto', background: 'var(--bg-secondary)', padding: 10, borderRadius: 4, marginBottom: 12, fontSize: 12 }}>
                  {assignResults.map(r => (
                    <div key={r.email} style={{ padding: '4px 0' }}>
                      <strong>{r.email}</strong>
                      {r.generated_password && (
                        <>
                          {' '}
                          • PW: <code>{r.generated_password}</code>
                        </>
                      )}
                      {r.missing_fields?.length > 0 && (
                        <span style={{ color: 'var(--accent-amber)', marginLeft: 6 }}>(Missing: {r.missing_fields.join(', ')})</span>
                      )}
                    </div>
                  ))}
                </div>
              )}
              <div style={{ display: 'flex', gap: 10, justifyContent: 'flex-end' }}>
                <button type="button" className="btn btn-secondary" onClick={() => setShowAssignModal(false)}>Close</button>
                <button type="submit" className="btn btn-primary">Assign Roster</button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* Inspect Session Modal */}
      {inspectedDetail && (
        <div className="modal-overlay active" onClick={() => setInspectedDetail(null)}>
          <div className="modal-content" onClick={e => e.stopPropagation()} style={{ maxWidth: 680 }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 12 }}>
              <div>
                <h2 style={{ fontSize: 18, fontWeight: 700, margin: 0 }}>{inspectedDetail.session.candidate_name}</h2>
                <div style={{ fontSize: 12, color: 'var(--text-muted)' }}>
                  Exam: {inspectedDetail.session.exam_code} • Risk Score: {inspectedDetail.session.risk_score}
                </div>
              </div>
              <button type="button" className="btn btn-secondary" onClick={() => setInspectedDetail(null)}>Close</button>
            </div>

            {hasCapability('proctoring.override_verdict', policy) && (
              <div style={{ display: 'flex', gap: 8, marginBottom: 14, flexWrap: 'wrap' }}>
                <button type="button" className="btn btn-secondary" onClick={() => handleVerdictOverride(inspectedDetail.session.id, 'completed', 'clean')}>
                  Mark Clean
                </button>
                <button type="button" className="btn btn-secondary" style={{ color: 'var(--accent-rose)' }} onClick={() => handleVerdictOverride(inspectedDetail.session.id, 'flagged', 'cheated')}>
                  Confirm Flagged Cheating
                </button>
                <button type="button" className="btn btn-primary" onClick={() => openOfficialReport(inspectedDetail.session.id, 'html')}>
                  Open Full Report
                </button>
              </div>
            )}

            <div style={{ maxHeight: 340, overflowY: 'auto', display: 'flex', flexDirection: 'column', gap: 10 }}>
              {inspectedDetail.events.length === 0 ? (
                <div style={{ color: 'var(--text-muted)', padding: 16 }}>No violation events logged in this session.</div>
              ) : (
                inspectedDetail.events.map((ev, i) => (
                  <div key={i} style={{ padding: 10, border: '1px solid var(--border-subtle)', borderRadius: 4, display: 'flex', justifyContent: 'space-between', gap: 10, alignItems: 'center' }}>
                    <div>
                      <div style={{ fontWeight: 700, fontSize: 12.5 }}>{ev.type} ({ev.severity})</div>
                      <div style={{ fontSize: 12, color: 'var(--text-secondary)' }}>{ev.detail}</div>
                      <div style={{ fontSize: 11, color: 'var(--text-muted)', fontFamily: 'var(--font-mono)' }}>{ev.timestamp}</div>
                    </div>
                    {ev.evidence_path && (
                      <img src={apiUrl(ev.evidence_path)} alt="Evidence" style={{ width: 96, height: 64, objectFit: 'cover', borderRadius: 4, border: '1px solid var(--border-subtle)' }} />
                    )}
                  </div>
                ))
              )}
            </div>
          </div>
        </div>
      )}

      {/* Student Detail Drawer Modal */}
      {selectedStudentDetail && (
        <div className="modal-overlay active" onClick={() => setSelectedStudentDetail(null)}>
          <div className="modal-content" onClick={e => e.stopPropagation()} style={{ maxWidth: 560 }}>
            <h2 style={{ fontSize: 18, fontWeight: 700, marginBottom: 4 }}>{selectedStudentDetail.full_name}</h2>
            <div style={{ fontSize: 12.5, color: 'var(--text-muted)', marginBottom: 14 }}>
              {selectedStudentDetail.email} • {selectedStudentDetail.enrollment_id} • {selectedStudentDetail.department}
            </div>
            <div style={{ maxHeight: 280, overflowY: 'auto' }}>
              {sessions.filter(s => s.student_id === selectedStudentDetail.id || s.student_email === selectedStudentDetail.email).length === 0 ? (
                <div style={{ color: 'var(--text-muted)' }}>No past exam attempts recorded for this student.</div>
              ) : (
                sessions
                  .filter(s => s.student_id === selectedStudentDetail.id || s.student_email === selectedStudentDetail.email)
                  .map(s => (
                    <div key={s.id} style={{ padding: 10, borderBottom: '1px solid var(--border-subtle)', display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                      <div>
                        <strong>{s.exam_code}</strong> • Risk {s.risk_score} • {s.cheating_status}
                      </div>
                      <button type="button" className="btn btn-secondary" style={{ fontSize: 11.5 }} onClick={() => openOfficialReport(s.id, 'html')}>
                        Report
                      </button>
                    </div>
                  ))
              )}
            </div>
            <div style={{ display: 'flex', justifyContent: 'flex-end', marginTop: 14 }}>
              <button type="button" className="btn btn-secondary" onClick={() => setSelectedStudentDetail(null)}>Close</button>
            </div>
          </div>
        </div>
      )}
    </ConsoleShell>
  );
};
