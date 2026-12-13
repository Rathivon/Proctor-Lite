import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { Maximize2, Play, ShieldAlert, Star } from 'lucide-react';
import { apiFetch, wsUrl } from '../lib/api';
import { useAppContext } from '../lib/authContext';
import { BrowserMediaPipeMonitor } from '../lib/browserProctorAI';
import { runPythonSampleTests, type CodeRunResult } from '../lib/pyodideRunner';
import type { ExamItem } from '../lib/types';

const MAX_TAB_SWITCHES = 7;

export const ExamRoom: React.FC = () => {
  const { setPortal, toast } = useAppContext();

  const sessionId = sessionStorage.getItem('proctor_session_id') || '';
  const candidateName = sessionStorage.getItem('proctor_candidate_name') || 'Candidate';
  const examCode = sessionStorage.getItem('proctor_exam_code') || 'CS101';
  const selectedTenant = localStorage.getItem('proctor_selected_tenant') || 'apex';

  const [exam, setExam] = useState<ExamItem | null>(null);
  const [answers, setAnswers] = useState<Record<string, string>>({});
  const [reviewMarks, setReviewMarks] = useState<Record<string, boolean>>({});
  const [secondsLeft, setSecondsLeft] = useState(30 * 60);
  const [riskScore, setRiskScore] = useState(0);
  const [warningCount, setWarningCount] = useState(0);
  const [tabStrikes, setTabStrikes] = useState(0);
  const [bannerText, setBannerText] = useState<string | null>(null);
  const [wsConnected, setWsConnected] = useState(false);
  const [proctorModalMsg, setProctorModalMsg] = useState<string | null>(null);
  const [confirmOpen, setConfirmOpen] = useState(false);
  const [resultModal, setResultModal] = useState<any>(null);
  const [codeOutputs, setCodeOutputs] = useState<Record<string, CodeRunResult>>({});
  const [runningCodeId, setRunningCodeId] = useState<string | null>(null);

  const videoRef = useRef<HTMLVideoElement | null>(null);
  const webcamStreamRef = useRef<MediaStream | null>(null);
  const screenVideoRef = useRef<HTMLVideoElement | null>(null);
  const screenStreamRef = useRef<MediaStream | null>(null);
  const screenGraceRef = useRef(false);
  const startMsRef = useRef(Date.now());
  const lastTabAtRef = useRef(0);
  const terminatedRef = useRef(false);

  const stopAllMedia = useCallback(() => {
    webcamStreamRef.current?.getTracks().forEach(t => t.stop());
    screenStreamRef.current?.getTracks().forEach(t => t.stop());
  }, []);

  const reportEvent = useCallback(
    async (eventType: string, detail: string, frameB64?: string | null) => {
      if (!sessionId || terminatedRef.current) return;
      try {
        const res = await apiFetch<any>(`/api/session/${sessionId}/event`, {
          method: 'POST',
          body: JSON.stringify({ event_type: eventType, detail, frame_b64: frameB64 || null }),
        });
        setWarningCount(w => w + 1);
        setBannerText(`${eventType.replace(/_/g, ' ').toUpperCase()}: ${detail}`);
        if (typeof res.risk_score === 'number') setRiskScore(res.risk_score);
      } catch {
        // ignore network hiccup
      }
    },
    [sessionId]
  );

  const submitExam = useCallback(
    async (reasonOverride?: string) => {
      if (!sessionId || terminatedRef.current) return;
      terminatedRef.current = true;
      stopAllMedia();
      try {
        const res = await apiFetch<any>(`/api/session/${sessionId}/submit`, {
          method: 'POST',
          body: JSON.stringify({ answers, exam_code: examCode }),
        });
        setResultModal({
          ...res,
          terminatedReason: reasonOverride,
        });
      } catch (err: any) {
        toast(err.message || 'Submission failed', 'error');
      }
    },
    [sessionId, answers, examCode, stopAllMedia, toast]
  );

  useEffect(() => {
    if (!sessionId) {
      toast('No active exam session found. Returning to Student Portal.', 'error');
      setPortal('student');
      return;
    }

    // 1. Load Exam Questions
    apiFetch<ExamItem>(`/api/exams/${encodeURIComponent(examCode)}`, { tenantSlugOrId: selectedTenant })
      .then(ex => {
        setExam(ex);
        setSecondsLeft((ex.duration_mins || 30) * 60);
        const initial: Record<string, string> = {};
        (ex.questions || []).forEach(q => {
          if (q.type === 'coding' && q.starter_code) initial[q.id] = q.starter_code;
        });
        setAnswers(prev => ({ ...initial, ...prev }));
      })
      .catch(() => {});

    // 2. Request Fullscreen cleanly
    document.documentElement.requestFullscreen?.().catch(() => {});

    // 3. Init Video-Only Webcam (Audio disabled per confirmed product spec)
    let mpMonitor: BrowserMediaPipeMonitor | null = null;
    navigator.mediaDevices
      .getUserMedia({ video: { width: 640, height: 480, frameRate: { max: 15 } }, audio: false })
      .then(async stream => {
        webcamStreamRef.current = stream;
        if (videoRef.current) {
          videoRef.current.srcObject = stream;
          await videoRef.current.play();
        }
        mpMonitor = new BrowserMediaPipeMonitor();
        await mpMonitor.init();
      })
      .catch(() => {});

    // 4. Optional/Mandatory Screen Share prompt with 4s grace window
    screenGraceRef.current = true;
    navigator.mediaDevices
      .getDisplayMedia({ video: true, audio: false })
      .then(async sStream => {
        screenStreamRef.current = sStream;
        const v = document.createElement('video');
        v.srcObject = sStream;
        v.muted = true;
        await v.play();
        screenVideoRef.current = v;
      })
      .catch(() => {})
      .finally(() => {
        setTimeout(() => {
          screenGraceRef.current = false;
        }, 4000);
      });

    // 5. WebSocket Telemetry + Proctor Commands
    const ws = new WebSocket(wsUrl(`/ws/exam/${sessionId}`));
    ws.onopen = () => setWsConnected(true);
    ws.onclose = () => setWsConnected(false);
    ws.onmessage = evt => {
      try {
        const msg = JSON.parse(evt.data);
        if (msg.type === 'WARNING') {
          setWarningCount(w => w + 1);
          setBannerText(msg.detail || msg.event_type);
          if (typeof msg.risk_score === 'number') setRiskScore(msg.risk_score);
        } else if (msg.type === 'PROCTOR_MESSAGE' || msg.type === 'EXAM_PAUSED') {
          setProctorModalMsg(msg.message);
        } else if (msg.type === 'EXAM_TERMINATED') {
          terminatedRef.current = true;
          stopAllMedia();
          setResultModal({
            terminatedReason: msg.reason || 'Terminated by Proctor',
            cheating_status: 'cheated',
            risk_score: msg.risk_score,
          });
        }
      } catch {
        // ignore
      }
    };

    // 6. Frame stream + Browser MediaPipe AI tick (1.5s interval)
    const tick = setInterval(() => {
      if (terminatedRef.current || !videoRef.current || !videoRef.current.videoWidth) return;
      const canvas = document.createElement('canvas');
      canvas.width = 480;
      canvas.height = 360;
      canvas.getContext('2d')?.drawImage(videoRef.current, 0, 0, 480, 360);
      const b64 = canvas.toDataURL('image/jpeg', 0.65);

      if (ws.readyState === WebSocket.OPEN) {
        ws.send(JSON.stringify({ frame: b64, audio_level: 0.0 }));
      }
      if (mpMonitor) {
        const sig = mpMonitor.analyzeVideoFrame(videoRef.current, performance.now());
        if (sig) {
          reportEvent(sig.type, sig.detail, b64);
        }
      }
    }, 1500);

    return () => {
      clearInterval(tick);
      ws.close();
      mpMonitor?.dispose();
      stopAllMedia();
    };
  }, [sessionId, examCode, selectedTenant, setPortal, stopAllMedia, toast, reportEvent]);

  // Countdown timer
  useEffect(() => {
    const t = setInterval(() => {
      setSecondsLeft(prev => {
        if (prev <= 1) {
          clearInterval(t);
          submitExam('Time Expired — Auto Submitted');
          return 0;
        }
        return prev - 1;
      });
    }, 1000);
    return () => clearInterval(t);
  }, [submitExam]);

  // 7-Strike Tab Switch & Window Blur Guard (with 8s startup + 4s screen picker grace periods)
  useEffect(() => {
    const captureSnap = (): string | null => {
      try {
        const c = document.createElement('canvas');
        if (screenVideoRef.current && screenVideoRef.current.videoWidth) {
          c.width = 960;
          c.height = 540;
          c.getContext('2d')?.drawImage(screenVideoRef.current, 0, 0, 960, 540);
          return c.toDataURL('image/jpeg', 0.72);
        }
        if (videoRef.current && videoRef.current.videoWidth) {
          c.width = 640;
          c.height = 480;
          c.getContext('2d')?.drawImage(videoRef.current, 0, 0, 640, 480);
          return c.toDataURL('image/jpeg', 0.72);
        }
      } catch {
        // ignore
      }
      return null;
    };

    const onVisibility = () => {
      if (!document.hidden || terminatedRef.current) return;
      if (Date.now() - startMsRef.current < 8000 || screenGraceRef.current) return;
      if (Date.now() - lastTabAtRef.current < 1500) return;
      lastTabAtRef.current = Date.now();

      setTabStrikes(prev => {
        const next = prev + 1;
        const shot = captureSnap();
        reportEvent('tab_switch', `Tab switch strike ${next} of ${MAX_TAB_SWITCHES}`, shot);
        if (next >= MAX_TAB_SWITCHES) {
          submitExam(`Exceeded maximum allowed tab switches (${MAX_TAB_SWITCHES})`);
        }
        return next;
      });
    };

    document.addEventListener('visibilitychange', onVisibility);
    return () => document.removeEventListener('visibilitychange', onVisibility);
  }, [reportEvent, submitExam]);

  const handleRunSampleCode = async (qId: string, testCases: any[]) => {
    setRunningCodeId(qId);
    try {
      const res = await runPythonSampleTests(answers[qId] || '', testCases || [], selectedTenant);
      setCodeOutputs(prev => ({ ...prev, [qId]: res }));
    } catch (err: any) {
      toast(err.message || 'Code execution failed', 'error');
    } finally {
      setRunningCodeId(null);
    }
  };

  const questions = exam?.questions || [];
  const answeredCount = useMemo(
    () => questions.filter(q => Boolean((answers[q.id] || '').trim())).length,
    [questions, answers]
  );
  const reviewCount = Object.values(reviewMarks).filter(Boolean).length;
  const minsStr = String(Math.floor(secondsLeft / 60)).padStart(2, '0');
  const secsStr = String(secondsLeft % 60).padStart(2, '0');

  return (
    <div style={{ minHeight: '100vh', background: 'var(--bg-primary)', display: 'flex', flexDirection: 'column' }}>
      <header
        style={{
          height: 62,
          background: 'var(--bg-card)',
          borderBottom: '1px solid var(--border-subtle)',
          padding: '0 22px',
          display: 'flex',
          justifyContent: 'space-between',
          alignItems: 'center',
          position: 'sticky',
          top: 0,
          zIndex: 40,
        }}
      >
        <div>
          <strong style={{ fontSize: 15 }}>{exam?.title || examCode}</strong>
          <span style={{ marginLeft: 10, fontSize: 12, color: 'var(--text-muted)' }}>
            {candidateName} • Tab Strikes: {tabStrikes}/{MAX_TAB_SWITCHES}
          </span>
        </div>

        <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
          <span className={`badge ${wsConnected ? 'badge-clean' : 'badge-warning'}`}>
            {wsConnected ? 'AI Monitoring Live' : 'Reconnecting'}
          </span>
          <span style={{ fontFamily: 'var(--font-mono)', fontWeight: 700, fontSize: 16 }}>
            {minsStr}:{secsStr}
          </span>
          <button type="button" className="btn btn-secondary" onClick={() => document.documentElement.requestFullscreen?.().catch(() => {})}>
            <Maximize2 size={14} />
          </button>
          <button type="button" className="btn btn-primary" onClick={() => setConfirmOpen(true)}>
            Submit Exam
          </button>
        </div>
      </header>

      {bannerText && (
        <div
          style={{
            background: 'var(--accent-rose-bg)',
            borderBottom: '1px solid var(--accent-rose-border)',
            color: 'var(--accent-rose)',
            padding: '10px 22px',
            display: 'flex',
            alignItems: 'center',
            gap: 8,
            fontSize: 13,
            fontWeight: 600,
          }}
        >
          <ShieldAlert size={16} />
          <span>{bannerText}</span>
        </div>
      )}

      <div style={{ maxWidth: 1220, width: '100%', margin: '0 auto', padding: '22px 18px', display: 'grid', gridTemplateColumns: 'minmax(0, 1fr) 300px', gap: 20 }}>
        {/* Questions Column */}
        <div style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
          {questions.map((q, idx) => (
            <div key={q.id} id={`q_${q.id}`} className="glass-panel" style={{ padding: 20 }}>
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', gap: 10, marginBottom: 12 }}>
                <div style={{ fontWeight: 700, fontSize: 15.5 }}>
                  Question {idx + 1}. {q.question}
                </div>
                <button
                  type="button"
                  className={`btn ${reviewMarks[q.id] ? 'btn-primary' : 'btn-secondary'}`}
                  style={{ fontSize: 11.5, padding: '4px 10px' }}
                  onClick={() => setReviewMarks(r => ({ ...r, [q.id]: !r[q.id] }))}
                >
                  <Star size={12} />
                  <span>{reviewMarks[q.id] ? 'Marked' : 'Review'}</span>
                </button>
              </div>

              {q.type === 'coding' ? (
                <div>
                  <textarea
                    className="form-input"
                    rows={8}
                    spellCheck={false}
                    style={{ fontFamily: 'var(--font-mono)', fontSize: 13 }}
                    value={answers[q.id] || ''}
                    onChange={e => setAnswers(a => ({ ...a, [q.id]: e.target.value }))}
                  />
                  <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginTop: 8 }}>
                    <span style={{ fontSize: 11.5, color: 'var(--text-muted)' }}>Executed safely via in-browser Pyodide WASM Worker</span>
                    <button
                      type="button"
                      className="btn btn-secondary"
                      disabled={runningCodeId === q.id}
                      onClick={() => handleRunSampleCode(q.id, q.test_cases || [])}
                    >
                      <Play size={13} />
                      <span>{runningCodeId === q.id ? 'Running...' : 'Run Sample Tests'}</span>
                    </button>
                  </div>
                  {codeOutputs[q.id] && (
                    <div style={{ marginTop: 10, padding: 10, borderRadius: 4, background: 'var(--bg-secondary)', fontSize: 12 }}>
                      <strong>
                        Passed {codeOutputs[q.id].passed_tests}/{codeOutputs[q.id].total_tests} ({codeOutputs[q.id].engine})
                      </strong>
                      {codeOutputs[q.id].results.map(r => (
                        <div key={r.test_number} style={{ marginTop: 4, color: r.passed ? 'var(--accent-emerald)' : 'var(--accent-rose)' }}>
                          Test {r.test_number}: {r.passed ? 'PASS' : `FAIL (got ${r.actual || r.error})`}
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              ) : (
                <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
                  {(q.options || []).map(opt => (
                    <label key={opt.key} className="option-item" style={{ display: 'flex', alignItems: 'center', gap: 10, cursor: 'pointer' }}>
                      <input
                        type="radio"
                        name={`q_${q.id}`}
                        checked={answers[q.id] === opt.key}
                        onChange={() => setAnswers(a => ({ ...a, [q.id]: opt.key }))}
                      />
                      <span>
                        <strong>{opt.key})</strong> {opt.text}
                      </span>
                    </label>
                  ))}
                </div>
              )}
            </div>
          ))}
        </div>

        {/* Right Proctoring & Navigator Rail */}
        <div style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
          <div className="glass-panel" style={{ padding: 14 }}>
            <div style={{ fontSize: 11.5, fontWeight: 700, textTransform: 'uppercase', color: 'var(--text-muted)', marginBottom: 8 }}>
              Live AI Proctor Camera
            </div>
            <video ref={videoRef} muted playsInline style={{ width: '100%', height: 180, objectFit: 'cover', borderRadius: 4, background: '#05080f' }} />
            <div style={{ marginTop: 10, display: 'flex', justifyContent: 'space-between', fontSize: 12 }}>
              <span>Risk Score: <strong>{riskScore.toFixed(1)}</strong></span>
              <span>Warnings: <strong>{warningCount}</strong></span>
            </div>
          </div>

          <div className="glass-panel" style={{ padding: 14 }}>
            <div style={{ fontSize: 11.5, fontWeight: 700, textTransform: 'uppercase', color: 'var(--text-muted)', marginBottom: 8 }}>
              Question Navigator
            </div>
            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(4, 1fr)', gap: 6, marginBottom: 10 }}>
              {questions.map((q, idx) => {
                const isAns = Boolean((answers[q.id] || '').trim());
                const isRev = Boolean(reviewMarks[q.id]);
                return (
                  <button
                    key={q.id}
                    type="button"
                    className={`btn ${isRev ? 'btn-secondary' : isAns ? 'btn-primary' : 'btn-secondary'}`}
                    style={{
                      padding: '6px 0',
                      fontSize: 12,
                      borderColor: isRev ? 'var(--accent-amber)' : undefined,
                    }}
                    onClick={() => document.getElementById(`q_${q.id}`)?.scrollIntoView({ behavior: 'smooth' })}
                  >
                    {idx + 1}
                  </button>
                );
              })}
            </div>
            <div style={{ fontSize: 11.5, color: 'var(--text-muted)' }}>
              Answered: {answeredCount}/{questions.length} • Marked: {reviewCount}
            </div>
          </div>
        </div>
      </div>

      {/* Proctor Message Modal */}
      {proctorModalMsg && (
        <div className="modal-overlay active">
          <div className="modal-content" style={{ maxWidth: 440 }}>
            <h2 style={{ fontSize: 18, fontWeight: 700, marginBottom: 8 }}>Message from Live Proctor</h2>
            <p style={{ fontSize: 13.5, color: 'var(--text-secondary)', marginBottom: 16 }}>{proctorModalMsg}</p>
            <button type="button" className="btn btn-primary" style={{ width: '100%' }} onClick={() => setProctorModalMsg(null)}>
              Acknowledge &amp; Continue
            </button>
          </div>
        </div>
      )}

      {/* Submit Confirmation Modal */}
      {confirmOpen && (
        <div className="modal-overlay active">
          <div className="modal-content" style={{ maxWidth: 440 }}>
            <h2 style={{ fontSize: 18, fontWeight: 700, marginBottom: 8 }}>Confirm Exam Submission</h2>
            <p style={{ fontSize: 13, color: 'var(--text-secondary)', marginBottom: 16 }}>
              Answered: <strong>{answeredCount}</strong> of <strong>{questions.length}</strong> • Remaining: <strong>{questions.length - answeredCount}</strong>
            </p>
            <div style={{ display: 'flex', gap: 10, justifyContent: 'flex-end' }}>
              <button type="button" className="btn btn-secondary" onClick={() => setConfirmOpen(false)}>Return</button>
              <button
                type="button"
                className="btn btn-primary"
                onClick={() => {
                  setConfirmOpen(false);
                  submitExam();
                }}
              >
                Confirm &amp; Submit
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Result Modal */}
      {resultModal && (
        <div className="modal-overlay active">
          <div className="modal-content" style={{ maxWidth: 460, textAlign: 'center' }}>
            <h2 style={{ fontSize: 20, fontWeight: 700, marginBottom: 8 }}>
              {resultModal.terminatedReason ? 'Exam Session Closed' : 'Exam Submitted Successfully'}
            </h2>
            <p style={{ fontSize: 13, color: 'var(--text-secondary)', marginBottom: 14 }}>
              {resultModal.terminatedReason || `Academic Score: ${resultModal.percentage ?? '--'}% (${resultModal.cheating_status})`}
            </p>
            <button type="button" className="btn btn-primary" style={{ width: '100%' }} onClick={() => setPortal('student_dashboard')}>
              Go to Student Dashboard
            </button>
          </div>
        </div>
      )}
    </div>
  );
};
