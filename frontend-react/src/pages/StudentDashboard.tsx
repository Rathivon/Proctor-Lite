import React, { useCallback, useEffect, useState } from 'react';
import { ArrowLeft, ExternalLink, Moon, RefreshCw, Sun } from 'lucide-react';
import { apiFetch, apiUrl } from '../lib/api';
import { useAppContext } from '../lib/authContext';
import type { SessionItem } from '../lib/types';

export const StudentDashboard: React.FC = () => {
  const { theme, toggleTheme, setPortal, toast } = useAppContext();

  const [email, setEmail] = useState(localStorage.getItem('proctor_student_email') || '');
  const [roll, setRoll] = useState(localStorage.getItem('proctor_student_roll') || '');
  const [token, setToken] = useState(localStorage.getItem('proctor_student_token') || '');
  const [data, setData] = useState<any>(null);
  const [loading, setLoading] = useState(false);
  const [flagModalSession, setFlagModalSession] = useState<SessionItem | null>(null);

  const loadDashboard = useCallback(async () => {
    if (!token && (!email.trim() || !roll.trim())) {
      return;
    }
    setLoading(true);
    try {
      let activeTok = token;
      if (!activeTok && email.trim() && roll.trim()) {
        const loginRes = await apiFetch<any>('/api/student/login', {
          method: 'POST',
          body: JSON.stringify({ email: email.trim(), roll_number: roll.trim() }),
        });
        activeTok = loginRes.token;
        setToken(activeTok);
        localStorage.setItem('proctor_student_token', activeTok);
        localStorage.setItem('proctor_student_email', email.trim());
        localStorage.setItem('proctor_student_roll', roll.trim());
      }
      const res = await apiFetch<any>('/api/student/dashboard', { token: activeTok });
      setData(res);
    } catch (err: any) {
      toast(err.message || 'Sign in from Student Portal to view your dashboard', 'error');
    } finally {
      setLoading(false);
    }
  }, [email, roll, token, toast]);

  useEffect(() => {
    loadDashboard();
  }, [loadDashboard]);

  const handleOpenReport = (sessionId: string) => {
    if (!token) {
      toast('Authenticated student session required to download report', 'error');
      return;
    }
    window.open(
      apiUrl(`/api/student/sessions/${sessionId}/report?format=html&token=${encodeURIComponent(token)}`),
      '_blank',
      'noopener'
    );
  };

  const stats = data?.stats || {};
  const history: SessionItem[] = data?.history || [];

  return (
    <div style={{ minHeight: '100vh', background: 'var(--bg-primary)' }}>
      <header
        style={{
          height: 64,
          background: 'var(--bg-card)',
          borderBottom: '1px solid var(--border-subtle)',
          padding: '0 24px',
          display: 'flex',
          justifyContent: 'space-between',
          alignItems: 'center',
        }}
      >
        <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
          <button type="button" className="btn btn-secondary" onClick={() => setPortal('student')}>
            <ArrowLeft size={14} />
            <span>Back to Exam Entry</span>
          </button>
          <span style={{ fontWeight: 700, fontSize: 16 }}>Student Integrity &amp; Score Dashboard</span>
        </div>
        <div style={{ display: 'flex', gap: 8 }}>
          <button type="button" className="btn btn-secondary" onClick={loadDashboard} disabled={loading}>
            <RefreshCw size={14} />
            <span>Refresh</span>
          </button>
          {token && (
            <button
              type="button"
              className="btn btn-secondary"
              style={{ color: 'var(--accent-rose)' }}
              onClick={() => {
                localStorage.removeItem('proctor_student_token');
                localStorage.removeItem('proctor_student_email');
                localStorage.removeItem('proctor_student_roll');
                setToken('');
                setData(null);
                toast('Signed out of Student Dashboard', 'info');
                setPortal('student', { replace: true });
              }}
            >
              Sign Out
            </button>
          )}
          <button type="button" className="theme-toggle-btn" onClick={toggleTheme}>
            {theme === 'dark' ? <Sun size={14} /> : <Moon size={14} />}
          </button>
        </div>
      </header>

      <main style={{ maxWidth: 1100, margin: '0 auto', padding: '24px 18px' }}>
        <div className="glass-panel" style={{ padding: 18, marginBottom: 18, display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 12 }}>
          <div>
            <div style={{ fontSize: 19, fontWeight: 700 }}>{data?.student?.name || email}</div>
            <div style={{ fontSize: 12.5, color: 'var(--text-muted)', fontFamily: 'var(--font-mono)' }}>
              {email} • {roll}
            </div>
          </div>
          <div style={{ display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap' }}>
            <input type="email" className="form-input" value={email} onChange={e => setEmail(e.target.value)} style={{ maxWidth: 210 }} />
            <input type="text" className="form-input" value={roll} onChange={e => setRoll(e.target.value)} style={{ maxWidth: 120 }} />
            <button
              type="button"
              className="btn btn-primary"
              onClick={() => {
                setToken('');
                localStorage.setItem('proctor_student_email', email);
                localStorage.setItem('proctor_student_roll', roll);
                loadDashboard();
              }}
            >
              Switch Student
            </button>
          </div>
        </div>

        <div className="kpi-grid" style={{ marginBottom: 18 }}>
          <div className="kpi-card">
            <div className="kpi-label">Completed Exams</div>
            <div className="kpi-value">{stats.completed_count ?? 0}</div>
          </div>
          <div className="kpi-card">
            <div className="kpi-label">Average Score</div>
            <div className="kpi-value">{stats.avg_percentage ?? 0}%</div>
          </div>
          <div className="kpi-card">
            <div className="kpi-label">Clean Verdicts</div>
            <div className="kpi-value" style={{ color: 'var(--accent-emerald)' }}>{stats.clean_count ?? 0}</div>
          </div>
          <div className="kpi-card">
            <div className="kpi-label">Total Infractions</div>
            <div className="kpi-value" style={{ color: 'var(--accent-rose)' }}>{stats.total_violations ?? 0}</div>
          </div>
        </div>

        <div className="glass-panel" style={{ padding: 20 }}>
          <h2 style={{ fontSize: 17, fontWeight: 700, marginBottom: 14 }}>Past Assessment History</h2>
          <div className="table-scroll-x">
            <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 13 }}>
              <thead>
                <tr style={{ borderBottom: '1px solid var(--border-subtle)', color: 'var(--text-muted)', textAlign: 'left', fontSize: 11, textTransform: 'uppercase' }}>
                  <th style={{ padding: '10px 12px' }}>Exam</th>
                  <th style={{ padding: '10px 12px' }}>Started</th>
                  <th style={{ padding: '10px 12px' }}>Score</th>
                  <th style={{ padding: '10px 12px' }}>Integrity</th>
                  <th style={{ padding: '10px 12px' }}>Infractions</th>
                  <th style={{ padding: '10px 12px', textAlign: 'right' }}>Certificate</th>
                </tr>
              </thead>
              <tbody>
                {history.length === 0 ? (
                  <tr>
                    <td colSpan={6} style={{ padding: 28, textAlign: 'center', color: 'var(--text-muted)' }}>
                      No completed sessions found for this student.
                    </td>
                  </tr>
                ) : (
                  history.map(s => (
                    <tr key={s.id} style={{ borderBottom: '1px solid var(--border-subtle)' }}>
                      <td style={{ padding: '10px 12px' }}>
                        <strong>{s.exam_code}</strong>
                        <div style={{ fontSize: 12, color: 'var(--text-muted)' }}>{s.exam_title}</div>
                      </td>
                      <td style={{ padding: '10px 12px', fontFamily: 'var(--font-mono)', fontSize: 12 }}>
                        {new Date(s.started_at).toLocaleString()}
                      </td>
                      <td style={{ padding: '10px 12px' }}>
                        {s.percentage !== null && s.percentage !== undefined ? `${s.percentage}%` : '--'}
                      </td>
                      <td style={{ padding: '10px 12px' }}>
                        <span className={`badge ${s.cheating_status === 'clean' ? 'badge-clean' : 'badge-flagged'}`}>
                          {s.cheating_status}
                        </span>
                      </td>
                      <td style={{ padding: '10px 12px' }}>
                        {(s.violation_count || 0) > 0 ? (
                          <button type="button" className="btn btn-secondary" style={{ fontSize: 11.5, padding: '4px 8px', color: 'var(--accent-rose)' }} onClick={() => setFlagModalSession(s)}>
                            {s.violation_count} logged
                          </button>
                        ) : (
                          <span style={{ color: 'var(--accent-emerald)', fontWeight: 600 }}>Clean</span>
                        )}
                      </td>
                      <td style={{ padding: '10px 12px', textAlign: 'right' }}>
                        <button type="button" className="btn btn-secondary" style={{ fontSize: 11.5, padding: '4px 10px' }} onClick={() => handleOpenReport(s.id)}>
                          <span>Report</span>
                          <ExternalLink size={12} />
                        </button>
                      </td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>
        </div>
      </main>

      {flagModalSession && (
        <div className="modal-overlay active" onClick={() => setFlagModalSession(null)}>
          <div className="modal-content" onClick={e => e.stopPropagation()} style={{ maxWidth: 540 }}>
            <h2 style={{ fontSize: 17, fontWeight: 700, marginBottom: 10 }}>Violation Timeline — {flagModalSession.exam_code}</h2>
            <div style={{ maxHeight: 300, overflowY: 'auto', display: 'flex', flexDirection: 'column', gap: 8 }}>
              {(flagModalSession.events || []).map((ev, idx) => (
                <div key={idx} style={{ padding: 10, border: '1px solid var(--border-subtle)', borderRadius: 4 }}>
                  <div style={{ fontWeight: 700, fontSize: 12.5 }}>{ev.type} ({ev.severity})</div>
                  <div style={{ fontSize: 12, color: 'var(--text-secondary)' }}>{ev.detail}</div>
                  <div style={{ fontSize: 11, color: 'var(--text-muted)', fontFamily: 'var(--font-mono)' }}>{ev.timestamp}</div>
                </div>
              ))}
            </div>
            <div style={{ display: 'flex', justifyContent: 'flex-end', marginTop: 14 }}>
              <button type="button" className="btn btn-secondary" onClick={() => setFlagModalSession(null)}>Close</button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
