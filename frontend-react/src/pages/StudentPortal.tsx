import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  Camera,
  CheckCircle2,
  Eye,
  GraduationCap,
  IdCard,
  LayoutDashboard,
  Moon,
  Shield,
  Sun,
  XCircle,
} from 'lucide-react';
import { apiFetch, wsUrl } from '../lib/api';
import { DEFAULT_POLICY, useAppContext } from '../lib/authContext';
import type { ExamItem, TenantPolicy } from '../lib/types';

interface PublicInstitution {
  id: string;
  name: string;
  slug: string;
  domain?: string | null;
  branding: Record<string, any>;
  modules: TenantPolicy['modules'];
  student_capabilities: TenantPolicy['permissions']['student'];
  proctoring_thresholds: TenantPolicy['proctoring_thresholds'];
}

export const StudentPortal: React.FC = () => {
  const { theme, toggleTheme, preview, setPortal, toast } = useAppContext();

  const isStudentPreview = Boolean(preview && preview.portalType === 'student');

  const [institutions, setInstitutions] = useState<PublicInstitution[]>([]);
  const [selectedSlug, setSelectedSlug] = useState<string>(
    () =>
      preview?.tenantSlug ||
      new URLSearchParams(window.location.search).get('tenant') ||
      localStorage.getItem('proctor_selected_tenant') ||
      'apex'
  );
  const [exams, setExams] = useState<ExamItem[]>([]);

  // Form state
  const [email, setEmail] = useState('');
  const [rollNumber, setRollNumber] = useState('');
  const [fullName, setFullName] = useState('');
  const [examCode, setExamCode] = useState('');
  const [consent, setConsent] = useState(false);

  // Camera & ID card state
  const videoRef = useRef<HTMLVideoElement | null>(null);
  const streamRef = useRef<MediaStream | null>(null);
  const [cameraOk, setCameraOk] = useState(false);
  const [faceB64, setFaceB64] = useState<string>('');
  const [idB64, setIdB64] = useState<string>('');
  const [idFileName, setIdFileName] = useState('');
  const [busy, setBusy] = useState(false);

  // Profile completion / Waiting room state
  const [missingModal, setMissingModal] = useState<{
    studentId: string;
    email: string;
    token: string;
    missing: string[];
  } | null>(null);
  const [compName, setCompName] = useState('');
  const [compRoll, setCompRoll] = useState('');
  const [compDept, setCompDept] = useState('Computer Science');

  const [waitingState, setWaitingState] = useState<{
    studentId: string;
    status: string;
    reason?: string;
    candidateName: string;
    email: string;
    examCode: string;
  } | null>(null);

  useEffect(() => {
    if (preview?.tenantSlug) {
      setSelectedSlug(preview.tenantSlug);
    }
  }, [preview?.tenantSlug]);

  const activeInst = useMemo(
    () => institutions.find(i => i.slug === selectedSlug || i.id === selectedSlug) || institutions[0] || null,
    [institutions, selectedSlug]
  );

  const loadInstitutionsAndExams = useCallback(async () => {
    try {
      const pub = await apiFetch<{ institutions: PublicInstitution[] }>('/api/v1/tenants/public');
      setInstitutions(pub.institutions || []);
    } catch {
      setInstitutions([]);
    }
  }, []);

  useEffect(() => {
    loadInstitutionsAndExams();
    return () => {
      streamRef.current?.getTracks().forEach(t => t.stop());
    };
  }, [loadInstitutionsAndExams]);

  useEffect(() => {
    if (!selectedSlug) return;
    localStorage.setItem('proctor_selected_tenant', selectedSlug);
    apiFetch<ExamItem[]>('/api/exams', { tenantSlugOrId: selectedSlug })
      .then(list => setExams(Array.isArray(list) ? list : []))
      .catch(() => setExams([]));
  }, [selectedSlug]);

  // Waiting room WS / poll
  useEffect(() => {
    if (!waitingState || waitingState.status === 'approved') return;
    let ws: WebSocket | null = null;
    try {
      ws = new WebSocket(wsUrl(`/api/v1/verification/ws/${waitingState.studentId}`));
      ws.onmessage = evt => {
        try {
          const msg = JSON.parse(evt.data);
          if (msg.event === 'verification_decision') {
            setWaitingState(prev =>
              prev ? { ...prev, status: msg.decision, reason: msg.reason } : prev
            );
          }
        } catch {
          // ignore
        }
      };
    } catch {
      // ignore
    }

    const poll = setInterval(async () => {
      try {
        const res = await apiFetch<any>(`/api/v1/verification/status?student_id=${encodeURIComponent(waitingState.studentId)}`);
        if (res.verification_status !== waitingState.status) {
          setWaitingState(prev =>
            prev ? { ...prev, status: res.verification_status, reason: res.rejection_reason } : prev
          );
        }
      } catch {
        // ignore
      }
    }, 4000);

    return () => {
      clearInterval(poll);
      ws?.close();
    };
  }, [waitingState]);

  const fillDemo = (name: string, em: string, roll: string) => {
    setFullName(name);
    setEmail(em);
    setRollNumber(roll);
  };

  const handleTestCamera = async () => {
    try {
      streamRef.current?.getTracks().forEach(t => t.stop());
      const stream = await navigator.mediaDevices.getUserMedia({ video: { width: 640, height: 480 }, audio: false });
      streamRef.current = stream;
      if (videoRef.current) {
        videoRef.current.srcObject = stream;
        await videoRef.current.play();
      }
      // Capture clean JPEG frame snapshot
      setTimeout(() => {
        if (videoRef.current && videoRef.current.videoWidth) {
          const canvas = document.createElement('canvas');
          canvas.width = 640;
          canvas.height = 480;
          const ctx = canvas.getContext('2d');
          ctx?.drawImage(videoRef.current, 0, 0, 640, 480);
          setFaceB64(canvas.toDataURL('image/jpeg', 0.82));
        }
      }, 450);
      setCameraOk(true);
      toast('Webcam verified (video-only, audio disabled)');
    } catch (err: any) {
      toast(`Camera access failed: ${err.message}`, 'error');
    }
  };

  const handleIdUpload = (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    setIdFileName(file.name);
    const reader = new FileReader();
    reader.onload = () => setIdB64(String(reader.result || ''));
    reader.readAsDataURL(file);
  };

  const enterExamSession = async (candName: string, stuId: string, stuEmail: string, code: string, stuToken: string, stuRoll: string) => {
    const sess = await apiFetch<any>('/api/login', {
      method: 'POST',
      tenantSlugOrId: selectedSlug,
      body: JSON.stringify({
        candidate_name: candName,
        exam_code: code.toUpperCase(),
        student_id: stuId,
        student_email: stuEmail,
      }),
    });
    sessionStorage.setItem('proctor_session_id', sess.id);
    sessionStorage.setItem('proctor_candidate_name', candName);
    sessionStorage.setItem('proctor_exam_code', code.toUpperCase());
    sessionStorage.setItem('proctor_student_id', stuId);
    sessionStorage.setItem('proctor_student_email', stuEmail);
    localStorage.setItem('proctor_student_token', stuToken);
    localStorage.setItem('proctor_student_email', stuEmail);
    localStorage.setItem('proctor_student_roll', stuRoll);
    localStorage.setItem('proctor_candidate_name', candName);
    streamRef.current?.getTracks().forEach(t => t.stop());
    setPortal('exam');
  };

  const handleSubmitEntry = async (e: React.FormEvent) => {
    e.preventDefault();
    if (isStudentPreview) {
      toast('Representative Student Preview only — real student exams cannot be launched from Owner Preview.', 'info');
      return;
    }
    if (!examCode.trim()) {
      toast('Please select or enter an Exam Code', 'error');
      return;
    }
    if (!cameraOk || !consent) {
      toast('Verify webcam and accept proctoring rules first', 'error');
      return;
    }

    setBusy(true);
    try {
      // Refresh live webcam snapshot right before submitting
      let snap = faceB64;
      if (videoRef.current && videoRef.current.videoWidth) {
        const c = document.createElement('canvas');
        c.width = 640;
        c.height = 480;
        c.getContext('2d')?.drawImage(videoRef.current, 0, 0, 640, 480);
        snap = c.toDataURL('image/jpeg', 0.82);
        setFaceB64(snap);
      }

      const loginData = await apiFetch<any>('/api/student/login', {
        method: 'POST',
        tenantSlugOrId: selectedSlug,
        body: JSON.stringify({
          email: email.trim(),
          roll_number: rollNumber.trim(),
          name: fullName.trim() || undefined,
        }),
      });

      const st = loginData.student;
      localStorage.setItem('proctor_student_token', loginData.token);
      localStorage.setItem('proctor_student_email', st.email);
      localStorage.setItem('proctor_student_roll', st.roll_number || rollNumber);
      localStorage.setItem('proctor_candidate_name', st.name || fullName);

      if (loginData.needs_profile_completion) {
        setCompName(st.name || fullName || '');
        setCompRoll(st.roll_number || rollNumber || '');
        setMissingModal({
          studentId: st.id,
          email: st.email,
          token: loginData.token,
          missing: loginData.missing_fields,
        });
        setBusy(false);
        return;
      }

      if (loginData.is_preassigned && loginData.verification_status === 'approved') {
        await apiFetch('/api/v1/verification/live-face-check', {
          method: 'POST',
          tenantSlugOrId: selectedSlug,
          body: JSON.stringify({
            student_id: st.id,
            email: st.email,
            face_photo_base64: snap,
          }),
        });
        await enterExamSession(st.name || fullName || 'Candidate', st.id, st.email, examCode.trim(), loginData.token, st.roll_number || rollNumber);
      } else {
        if (!idB64) {
          toast('Unassigned or pending credentials require attaching a Photo ID image.', 'error');
          setBusy(false);
          return;
        }
        await apiFetch('/api/v1/verification/submit', {
          method: 'POST',
          tenantSlugOrId: selectedSlug,
          body: JSON.stringify({
            student_id: st.id,
            email: st.email,
            full_name: st.name || fullName,
            enrollment_id: st.roll_number || rollNumber,
            face_photo_base64: snap,
            id_card_photo_base64: idB64,
          }),
        });
        setWaitingState({
          studentId: st.id,
          status: 'pending',
          candidateName: st.name || fullName || 'Candidate',
          email: st.email,
          examCode: examCode.trim().toUpperCase(),
        });
      }
    } catch (err: any) {
      toast(err.message || 'Verification failed', 'error');
    } finally {
      setBusy(false);
    }
  };

  const handleCompleteProfile = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!missingModal) return;
    try {
      await apiFetch('/api/v1/verification/complete-profile', {
        method: 'POST',
        body: JSON.stringify({
          student_id: missingModal.studentId,
          email: missingModal.email,
          full_name: compName.trim(),
          enrollment_id: compRoll.trim(),
          department: compDept.trim(),
        }),
      });
      setFullName(compName.trim());
      setRollNumber(compRoll.trim());
      setMissingModal(null);
      toast('Profile completed! Click "Complete Verification & Enter Exam" to proceed.');
    } catch (err: any) {
      toast(err.message, 'error');
    }
  };

  const instMods = activeInst?.modules || DEFAULT_POLICY.modules;
  const studentCaps = activeInst?.student_capabilities || DEFAULT_POLICY.permissions.student;
  const brandTitle = activeInst?.branding?.institution_name || activeInst?.name || 'ProctorLite';
  const brandTagline = activeInst?.branding?.tagline || 'Proctored Assessment Portal';
  const brandColor = activeInst?.branding?.primary_color || 'var(--accent-primary)';

  return (
    <div style={{ minHeight: '100vh', background: 'var(--bg-primary)', display: 'flex', flexDirection: 'column' }}>
      <header
        style={{
          height: 64,
          background: 'var(--bg-card)',
          borderBottom: '1px solid var(--border-subtle)',
          padding: '0 24px',
          display: 'flex',
          justifyContent: 'space-between',
          alignItems: 'center',
          gap: 12,
          flexWrap: 'wrap',
        }}
      >
        <div style={{ display: 'flex', alignItems: 'center', gap: 11 }}>
          <div
            style={{
              width: 34,
              height: 34,
              background: brandColor,
              borderRadius: 'var(--radius-sm)',
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'center',
              color: '#fff',
              fontWeight: 700,
            }}
          >
            {brandTitle[0]}
          </div>
          <div>
            <span style={{ fontSize: 16, fontWeight: 700, color: 'var(--text-primary)' }}>{brandTitle}</span>
            <span className="badge badge-active" style={{ marginLeft: 8, fontSize: 10 }}>
              {isStudentPreview ? 'REPRESENTATIVE STUDENT PREVIEW' : 'STUDENT PORTAL'}
            </span>
          </div>
        </div>

        <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
          {!isStudentPreview && institutions.length > 0 && (
            <select
              className="form-select"
              aria-label="Select Institution"
              value={selectedSlug}
              onChange={e => setSelectedSlug(e.target.value)}
              style={{ padding: '6px 10px', fontSize: 12.5, minWidth: 190 }}
            >
              {institutions.map(inst => (
                <option key={inst.id} value={inst.slug}>
                  {inst.name}
                </option>
              ))}
            </select>
          )}

          <button type="button" className="theme-toggle-btn" onClick={toggleTheme}>
            {theme === 'dark' ? <Sun size={14} /> : <Moon size={14} />}
            <span>{theme === 'dark' ? 'Light' : 'Dark'}</span>
          </button>

          {studentCaps['portal.dashboard'] && (
            <button type="button" className="btn btn-secondary" style={{ fontSize: 12.5 }} onClick={() => setPortal('student_dashboard')}>
              <LayoutDashboard size={14} />
              <span>Student Dashboard</span>
            </button>
          )}

          {!isStudentPreview && (
            <button type="button" className="btn btn-secondary" style={{ fontSize: 12 }} onClick={() => setPortal('admin')}>
              <Shield size={13} />
              <span>Staff Console</span>
            </button>
          )}
        </div>
      </header>

      <main style={{ flex: 1, maxWidth: 820, width: '100%', margin: '0 auto', padding: '28px 18px' }}>
        {/* Representative Student Preview Banner for Platform Owner */}
        {isStudentPreview && (
          <div
            className="glass-panel"
            style={{
              padding: '16px 20px',
              marginBottom: 18,
              borderColor: 'var(--accent-primary-border)',
              background: 'var(--bg-secondary)',
            }}
          >
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 12, flexWrap: 'wrap' }}>
              <div>
                <div style={{ display: 'flex', alignItems: 'center', gap: 6, fontWeight: 700, fontSize: 14 }}>
                  <Eye size={16} />
                  <span>Representative Candidate View — {brandTitle}</span>
                </div>
                <div style={{ fontSize: 12.5, color: 'var(--text-secondary)', marginTop: 4 }}>
                  Signed-in Owner stays isolated from real student credentials and biometric files. Previewing sanitized candidate{' '}
                  <code>preview.student@{activeInst?.slug || 'campus'}.edu</code>.
                </div>
              </div>
              <span className="badge badge-completed">{brandTagline}</span>
            </div>

            <div style={{ marginTop: 12, display: 'flex', flexWrap: 'wrap', gap: 6 }}>
              {Object.entries(instMods).map(([k, enabled]) => (
                <span key={k} className={`badge ${enabled ? 'badge-clean' : 'badge-flagged'}`} style={{ fontSize: 11 }}>
                  {enabled ? <CheckCircle2 size={11} /> : <XCircle size={11} />}
                  <span style={{ marginLeft: 4 }}>{k.replace('_', ' ')}: {enabled ? 'Available' : 'Restricted'}</span>
                </span>
              ))}
            </div>
          </div>
        )}

        <div className="glass-panel" style={{ padding: 28 }}>
          <div style={{ marginBottom: 20, paddingBottom: 16, borderBottom: '1px solid var(--border-subtle)' }}>
            <h1 style={{ fontSize: 22, fontWeight: 700, margin: 0, display: 'flex', alignItems: 'center', gap: 8 }}>
              <GraduationCap size={22} />
              <span>Student Verification &amp; Exam Entry</span>
            </h1>
            <p style={{ fontSize: 13, color: 'var(--text-secondary)', margin: '6px 0 0' }}>
              Institution: <strong>{brandTitle}</strong> • {brandTagline}
            </p>

            {!isStudentPreview && (
              <div style={{ display: 'flex', gap: 8, marginTop: 12, flexWrap: 'wrap', alignItems: 'center' }}>
                <span style={{ fontSize: 11, fontWeight: 700, color: 'var(--text-muted)', textTransform: 'uppercase' }}>Demo Profiles:</span>
                <button type="button" className="badge badge-clean" style={{ cursor: 'pointer' }} onClick={() => fillDemo('Alex Johnson', 'alex@example.com', 'STU-1001')}>
                  Alex Johnson (Approved)
                </button>
                <button type="button" className="badge badge-clean" style={{ cursor: 'pointer' }} onClick={() => fillDemo('Priya Sharma', 'priya@example.com', 'STU-1002')}>
                  Priya Sharma (Approved)
                </button>
                <button type="button" className="badge badge-warning" style={{ cursor: 'pointer' }} onClick={() => fillDemo('Aarav Patel', 'aarav.p@apex.edu', 'STU-1003')}>
                  Aarav Patel (Pending Review)
                </button>
              </div>
            )}
          </div>

          <form onSubmit={handleSubmitEntry}>
            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(220px, 1fr))', gap: 14 }}>
              <div className="form-group">
                <label className="form-label">Student Email *</label>
                <input
                  type="email"
                  className="form-input"
                  value={isStudentPreview ? `preview.student@${activeInst?.slug || 'campus'}.edu` : email}
                  onChange={e => setEmail(e.target.value)}
                  readOnly={isStudentPreview}
                  placeholder="student@university.edu"
                  required
                />
              </div>
              <div className="form-group">
                <label className="form-label">Roll Number / Enrollment ID</label>
                <input
                  type="text"
                  className="form-input"
                  value={isStudentPreview ? 'PREVIEW-001' : rollNumber}
                  onChange={e => setRollNumber(e.target.value)}
                  readOnly={isStudentPreview}
                  placeholder="STU-1001"
                  style={{ fontFamily: 'var(--font-mono)', textTransform: 'uppercase' }}
                />
              </div>
            </div>

            <div className="form-group">
              <label className="form-label">Candidate Full Name</label>
              <input
                type="text"
                className="form-input"
                value={isStudentPreview ? 'Representative Candidate (Preview)' : fullName}
                onChange={e => setFullName(e.target.value)}
                readOnly={isStudentPreview}
                placeholder="e.g. Alex Johnson"
              />
            </div>

            <div className="form-group">
              <label className="form-label">Published Assessments for {brandTitle} *</label>
              <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
                <select className="form-select" value={examCode} onChange={e => setExamCode(e.target.value)} style={{ flex: 1, minWidth: 220 }}>
                  <option value="">-- Choose exam ({exams.length} available) --</option>
                  {exams.map(ex => (
                    <option key={ex.id} value={ex.code}>
                      {ex.code} — {ex.title} ({ex.duration_mins}m)
                    </option>
                  ))}
                </select>
                <input
                  type="text"
                  className="form-input"
                  value={examCode}
                  onChange={e => setExamCode(e.target.value)}
                  placeholder="or Exam Code (e.g. CS101)"
                  style={{ flex: 1, minWidth: 160, fontFamily: 'var(--font-mono)', textTransform: 'uppercase' }}
                />
              </div>
            </div>

            {/* Hardware & Verification Readiness */}
            <div style={{ background: 'var(--bg-secondary)', border: '1px solid var(--border-subtle)', borderRadius: 6, padding: 16, marginBottom: 16 }}>
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 12 }}>
                <strong style={{ fontSize: 12.5, textTransform: 'uppercase' }}>System &amp; Identity Verification</strong>
                <span className="badge badge-completed">{cameraOk ? 'Camera Ready' : 'Check Pending'}</span>
              </div>

              <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
                <div className="checklist-card" style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 12, flexWrap: 'wrap' }}>
                  <div style={{ display: 'flex', alignItems: 'center', gap: 12 }}>
                    <div style={{ width: 90, height: 64, background: '#05080f', borderRadius: 4, overflow: 'hidden', display: 'flex', alignItems: 'center', justifyContent: 'center' }}>
                      <video ref={videoRef} muted playsInline style={{ width: '100%', height: '100%', objectFit: 'cover', display: cameraOk ? 'block' : 'none' }} />
                      {!cameraOk && <Camera size={20} style={{ color: '#64748b' }} />}
                    </div>
                    <div>
                      <div style={{ fontWeight: 600, fontSize: 13 }}>Webcam Check (Video-Only)</div>
                      <div style={{ fontSize: 12, color: 'var(--text-muted)' }}>Audio capture is disabled; webcam monitors face presence.</div>
                    </div>
                  </div>
                  <button type="button" className="btn btn-secondary" onClick={handleTestCamera} disabled={isStudentPreview}>
                    Test Camera
                  </button>
                </div>

                {instMods.verification_queue ? (
                  <div className="checklist-card" style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 12, flexWrap: 'wrap' }}>
                    <div style={{ display: 'flex', alignItems: 'center', gap: 12 }}>
                      <IdCard size={22} />
                      <div>
                        <div style={{ fontWeight: 600, fontSize: 13 }}>Student / Government Photo ID</div>
                        <div style={{ fontSize: 12, color: 'var(--text-muted)' }}>
                          {idFileName || 'Required for unassigned or changed credentials.'}
                        </div>
                      </div>
                    </div>
                    <label className="btn btn-secondary" style={{ cursor: isStudentPreview ? 'not-allowed' : 'pointer' }}>
                      Attach Photo ID
                      <input type="file" accept="image/*" style={{ display: 'none' }} disabled={isStudentPreview} onChange={handleIdUpload} />
                    </label>
                  </div>
                ) : (
                  <div style={{ fontSize: 12, color: 'var(--text-muted)', padding: '6px 0' }}>
                    Verification Queue module is disabled for this institution.
                  </div>
                )}
              </div>
            </div>

            {!isStudentPreview && (
              <>
                <label style={{ display: 'flex', alignItems: 'center', gap: 10, fontSize: 13, marginBottom: 16, cursor: 'pointer' }}>
                  <input type="checkbox" checked={consent} onChange={e => setConsent(e.target.checked)} style={{ width: 16, height: 16 }} />
                  <span>
                    I consent to video proctoring and the 7-strike tab-switch policy (
                    {activeInst?.proctoring_thresholds?.screen_share_required !== false ? 'screen capture mandatory' : 'screen capture optional'}).
                  </span>
                </label>

                <button type="submit" className="btn btn-primary" style={{ width: '100%', padding: '11px 18px' }} disabled={busy || !cameraOk || !consent}>
                  {busy ? 'Verifying & Launching...' : 'Complete Verification & Enter Exam'}
                </button>
              </>
            )}
          </form>
        </div>
      </main>

      {/* Missing Profile Completion Modal */}
      {missingModal && (
        <div className="modal-overlay active">
          <div className="modal-content" style={{ maxWidth: 460 }}>
            <h2 style={{ fontSize: 18, fontWeight: 700, marginBottom: 6 }}>Complete Assigned Student Profile</h2>
            <p style={{ fontSize: 12.5, color: 'var(--text-muted)', marginBottom: 14 }}>
              Your institution pre-assigned your email; enter the missing fields ({missingModal.missing.join(', ')}) before entering the exam.
            </p>
            <form onSubmit={handleCompleteProfile}>
              <div className="form-group">
                <label className="form-label">Full Name *</label>
                <input type="text" className="form-input" value={compName} onChange={e => setCompName(e.target.value)} required />
              </div>
              <div className="form-group">
                <label className="form-label">Roll Number / Enrollment ID *</label>
                <input type="text" className="form-input" value={compRoll} onChange={e => setCompRoll(e.target.value)} required />
              </div>
              <div className="form-group">
                <label className="form-label">Department</label>
                <input type="text" className="form-input" value={compDept} onChange={e => setCompDept(e.target.value)} required />
              </div>
              <button type="submit" className="btn btn-primary" style={{ width: '100%' }}>
                Save &amp; Continue
              </button>
            </form>
          </div>
        </div>
      )}

      {/* Live Teacher Verification Waiting Room Modal */}
      {waitingState && (
        <div className="modal-overlay active">
          <div className="modal-content" style={{ maxWidth: 460, textAlign: 'center' }}>
            <h2 style={{ fontSize: 19, fontWeight: 700, marginBottom: 8 }}>
              {waitingState.status === 'approved'
                ? 'Verification Approved!'
                : waitingState.status === 'rejected' || waitingState.status === 'reupload'
                ? 'Verification Requires Attention'
                : 'Awaiting Instructor Approval'}
            </h2>
            <p style={{ fontSize: 13, color: 'var(--text-secondary)', marginBottom: 18 }}>
              {waitingState.status === 'approved'
                ? 'Your instructor approved your identity documents. Click below to launch the exam room.'
                : waitingState.reason || 'Your face snapshot and Photo ID have been queued for live review by your proctor.'}
            </p>
            {waitingState.status === 'approved' ? (
              <button
                type="button"
                className="btn btn-primary"
                style={{ width: '100%' }}
                onClick={() =>
                  enterExamSession(
                    waitingState.candidateName,
                    waitingState.studentId,
                    waitingState.email,
                    waitingState.examCode,
                    localStorage.getItem('proctor_student_token') || '',
                    rollNumber
                  )
                }
              >
                Launch Proctored Exam Room
              </button>
            ) : (
              <button type="button" className="btn btn-secondary" onClick={() => setWaitingState(null)}>
                Cancel / Re-Submit
              </button>
            )}
          </div>
        </div>
      )}
    </div>
  );
};
