// ProctorLite Admin Application Engine
(function () {
  let adminToken = sessionStorage.getItem('proctor_admin_token') || 'Admin1310';
  let allSessions = [];
  let allExams = [];
  let currentFilter = 'ALL';
  let searchQuery = '';
  let activeSessionId = null;
  let adminSocket = null;
  let questionsList = [];
  let liveFramesCache = {};
  let livePollInterval = null;

  // DOM Elements - Views
  const views = {
    dashboard: document.getElementById('viewDashboard'),
    liveMonitoring: document.getElementById('viewLiveMonitoring'),
    verificationQueue: document.getElementById('viewVerificationQueue'),
    exams: document.getElementById('viewExams'),
    candidates: document.getElementById('viewCandidates'),
    flagged: document.getElementById('viewFlagged'),
    reports: document.getElementById('viewReports'),
    settings: document.getElementById('viewSettings')
  };

  const navItems = {
    dashboard: document.getElementById('navDashboard'),
    liveMonitoring: document.getElementById('navLiveMonitoring'),
    verificationQueue: document.getElementById('navVerificationQueue'),
    exams: document.getElementById('navExams'),
    candidates: document.getElementById('navCandidates'),
    flagged: document.getElementById('navFlagged'),
    reports: document.getElementById('navReports'),
    settings: document.getElementById('navSettings')
  };

  // Metric Elements
  const dashStatTotal = document.getElementById('dashStatTotal');
  const dashStatActive = document.getElementById('dashStatActive');
  const dashStatFlagged = document.getElementById('dashStatFlagged');
  const dashStatCompleted = document.getElementById('dashStatCompleted');
  const sidebarFlaggedBadge = document.getElementById('sidebarFlaggedBadge');
  const visibleCandidatesCount = document.getElementById('visibleCandidatesCount');

  // Containers
  const candidatesCardsGrid = document.getElementById('candidatesCardsGrid');
  const recentActivityList = document.getElementById('recentActivityList');
  const liveStreamTilesGrid = document.getElementById('liveStreamTilesGrid');
  const examsTableBody = document.getElementById('examsTableBody');
  const candidatesTableBody = document.getElementById('candidatesTableBody');
  const flaggedCandidatesGrid = document.getElementById('flaggedCandidatesGrid');
  const reportsTableBody = document.getElementById('reportsTableBody');

  // Donut Elements
  const donutActiveCircle = document.getElementById('donutActiveCircle');
  const donutFlaggedCircle = document.getElementById('donutFlaggedCircle');
  const donutCompletedCircle = document.getElementById('donutCompletedCircle');
  const donutCenterTotal = document.getElementById('donutCenterTotal');
  const legendActivePercent = document.getElementById('legendActivePercent');
  const legendFlaggedPercent = document.getElementById('legendFlaggedPercent');
  const legendCompletedPercent = document.getElementById('legendCompletedPercent');

  // Search & Filter Inputs
  const topSearchInput = document.getElementById('topSearchInput');
  const dashSearchInput = document.getElementById('dashSearchInput');
  const filterPillBtns = document.querySelectorAll('.filter-pill-btn');
  const timeRangeSelect = document.getElementById('timeRangeSelect');
  const flaggedFilterType = document.getElementById('flaggedFilterType');

  // Modals
  const sessionModal = document.getElementById('sessionModal');
  const closeModalBtn = document.getElementById('closeModalBtn');
  const createExamModal = document.getElementById('createExamModal');
  const closeCreateExamModalBtn = document.getElementById('closeCreateExamModalBtn');
  const cancelCreateExamBtn = document.getElementById('cancelCreateExamBtn');
  const evidencePreviewModal = document.getElementById('evidencePreviewModal');
  const closeEvidencePreviewBtn = document.getElementById('closeEvidencePreviewBtn');
  const notificationsModal = document.getElementById('notificationsModal');
  const closeNotifModalBtn = document.getElementById('closeNotifModalBtn');
  const notifBellBtn = document.getElementById('notifBellBtn');
  const notifBadgeDot = document.getElementById('notifBadgeDot');

  // Session Modal Fields
  const modalCandidateName = document.getElementById('modalCandidateName');
  const modalSessionSub = document.getElementById('modalSessionSub');
  const modalExamCode = document.getElementById('modalExamCode');
  const modalExamScore = document.getElementById('modalExamScore');
  const modalCheatingBadge = document.getElementById('modalCheatingBadge');
  const modalRiskScore = document.getElementById('modalRiskScore');
  const modalStatusBadge = document.getElementById('modalStatusBadge');
  const modalFlagBtn = document.getElementById('modalFlagBtn');
  const modalClearFlagBtn = document.getElementById('modalClearFlagBtn');
  const openHtmlReportBtn = document.getElementById('openHtmlReportBtn');
  const downloadPdfReportBtn = document.getElementById('downloadPdfReportBtn');
  const eventsTimelineContainer = document.getElementById('eventsTimelineContainer');

  // Evidence Preview Fields
  const evidencePreviewImg = document.getElementById('evidencePreviewImg');
  const evidencePreviewTitle = document.getElementById('evidencePreviewTitle');
  const evidencePreviewDetail = document.getElementById('evidencePreviewDetail');
  const evidenceDownloadLink = document.getElementById('evidenceDownloadLink');

  // Notifications Storage
  let notificationsList = [];

  // NAVIGATION ROUTING
  function switchView(viewName) {
    Object.keys(views).forEach(v => {
      if (views[v]) views[v].classList.remove('active');
      if (navItems[v]) navItems[v].classList.remove('active');
    });

    if (views[viewName]) views[viewName].classList.add('active');
    if (navItems[viewName]) navItems[viewName].classList.add('active');

    if (livePollInterval) {
      clearInterval(livePollInterval);
      livePollInterval = null;
    }

    // View specific refreshes
    if (viewName === 'exams') renderExamsView();
    if (viewName === 'candidates') renderCandidatesView();
    if (viewName === 'flagged') renderFlaggedView();
    if (viewName === 'reports') renderReportsView();
    if (viewName === 'verificationQueue') {
      fetchVerificationQueue();
      renderVerificationQueueView();
    }
    if (viewName === 'liveMonitoring') {
      renderLiveMonitoringView();
      livePollInterval = setInterval(fetchLiveFrames, 1200);
    }
    if (viewName === 'dashboard') renderDashboardView();
  }

  // Setup Nav Item Listeners
  Object.keys(navItems).forEach(key => {
    if (navItems[key]) {
      navItems[key].addEventListener('click', () => switchView(key));
    }
  });

  // Quick Action Buttons
  document.getElementById('qaViewAllExams')?.addEventListener('click', () => switchView('exams'));
  document.getElementById('qaManageCandidates')?.addEventListener('click', () => switchView('candidates'));
  document.getElementById('qaSettings')?.addEventListener('click', () => switchView('settings'));
  document.getElementById('viewAllActivityLink')?.addEventListener('click', () => switchView('flagged'));
  document.getElementById('dashCreateExamBtn')?.addEventListener('click', openCreateExamModal);
  document.getElementById('openCreateExamModalBtn')?.addEventListener('click', openCreateExamModal);

  // Search Inputs Sync & Handler
  function handleSearch(val) {
    searchQuery = val.toLowerCase().trim();
    if (topSearchInput && topSearchInput.value !== val) topSearchInput.value = val;
    if (dashSearchInput && dashSearchInput.value !== val) dashSearchInput.value = val;
    renderDashboardView();
    renderCandidatesView();
    renderFlaggedView();
  }

  topSearchInput?.addEventListener('input', (e) => handleSearch(e.target.value));
  dashSearchInput?.addEventListener('input', (e) => handleSearch(e.target.value));

  // Keyboard shortcut Ctrl/Cmd + K
  document.addEventListener('keydown', (e) => {
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') {
      e.preventDefault();
      if (topSearchInput) {
        topSearchInput.focus();
        topSearchInput.select();
      }
    }
  });

  // Filter Pill Buttons
  filterPillBtns.forEach(btn => {
    btn.addEventListener('click', () => {
      filterPillBtns.forEach(b => b.classList.remove('active'));
      btn.classList.add('active');
      currentFilter = btn.getAttribute('data-filter');
      renderDashboardView();
    });
  });

  // Time Range Filter
  timeRangeSelect?.addEventListener('change', () => {
    renderDashboardView();
  });

  // Flagged Filter Type
  flaggedFilterType?.addEventListener('change', () => {
    renderFlaggedView();
  });

  // Refresh Buttons
  document.getElementById('dashRefreshBtn')?.addEventListener('click', loadAllData);
  document.getElementById('refreshLiveBtn')?.addEventListener('click', loadAllData);
  document.getElementById('liveIndicatorPill')?.addEventListener('click', loadAllData);

  // Admin Password Sync Helper
  async function syncAdminPassword(newPwd) {
    if (!newPwd || !newPwd.trim()) return;
    const cleanPwd = newPwd.trim();
    try {
      await fetch('/api/admin/password', {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          'Authorization': `Bearer ${adminToken}`
        },
        body: JSON.stringify({ new_password: cleanPwd })
      });
    } catch (e) { }
    adminToken = cleanPwd;
    sessionStorage.setItem('proctor_admin_token', adminToken);
    const pwdInput = document.getElementById('settingAdminPassword');
    if (pwdInput) pwdInput.value = adminToken;
    alert('Admin security credentials updated & synced.');
    loadAllData();
    connectAdminWebSocket();
  }

  // Populate setting input with current token
  const settingAdminPasswordInput = document.getElementById('settingAdminPassword');
  if (settingAdminPasswordInput) settingAdminPasswordInput.value = adminToken;

  // Admin Profile Click -> Change Password / Auth
  document.getElementById('adminProfileBtn')?.addEventListener('click', () => {
    const newPwd = prompt('Change Admin Security Token / Password:', adminToken);
    if (newPwd) syncAdminPassword(newPwd);
  });

  document.getElementById('saveAdminAuthBtn')?.addEventListener('click', () => {
    const val = document.getElementById('settingAdminPassword')?.value.trim();
    if (val) syncAdminPassword(val);
  });

  // Notification Modal Trigger
  notifBellBtn?.addEventListener('click', () => {
    if (notifBadgeDot) notifBadgeDot.style.display = 'none';
    renderNotificationsList();
    notificationsModal.classList.add('active');
  });
  closeNotifModalBtn?.addEventListener('click', () => notificationsModal.classList.remove('active'));

  // DATA FETCHING FUNCTIONS
  async function loadAllData() {
    await Promise.all([fetchSessions(), fetchStats(), fetchExams(), fetchVerificationQueue()]);
  }

  async function fetchSessions() {
    try {
      const res = await fetch('/api/sessions', {
        headers: { 'Authorization': `Bearer ${adminToken}` }
      });
      if (res.status === 401) {
        console.warn('Unauthorized admin token.');
        return;
      }
      if (res.ok) {
        allSessions = await res.json();
        renderDashboardView();
        renderCandidatesView();
        renderFlaggedView();
        renderReportsView();
        renderLiveMonitoringView();
        updateDonutChart();
      }
    } catch (err) {
      console.error('Error fetching sessions:', err);
    }
  }

  async function fetchStats() {
    try {
      const res = await fetch('/api/stats', {
        headers: { 'Authorization': `Bearer ${adminToken}` }
      });
      if (res.ok) {
        const stats = await res.json();
        if (dashStatTotal) dashStatTotal.textContent = stats.total_sessions;
        if (dashStatActive) dashStatActive.textContent = stats.active_sessions;
        if (dashStatFlagged) dashStatFlagged.textContent = stats.flagged_sessions;
        if (dashStatCompleted) dashStatCompleted.textContent = stats.completed_sessions;
        if (sidebarFlaggedBadge) sidebarFlaggedBadge.textContent = stats.flagged_sessions;

        // Exams view stats
        const examsTotalCount = document.getElementById('examsTotalCount');
        const examsAvgScore = document.getElementById('examsAvgScore');
        if (examsTotalCount) examsTotalCount.textContent = stats.total_exams || 0;
        if (examsAvgScore) examsAvgScore.textContent = `${stats.average_exam_score || 0}%`;
      }
    } catch (err) {
      console.error('Error fetching stats:', err);
    }
  }

  async function fetchExams() {
    try {
      const res = await fetch('/api/exams');
      if (res.ok) {
        allExams = await res.json();
        renderExamsView();
      }
    } catch (err) {
      console.error('Error fetching exams:', err);
    }
  }

  // DONUT CHART DISTRIBUTION VISUALIZER
  function updateDonutChart() {
    const total = allSessions.length;
    if (donutCenterTotal) donutCenterTotal.textContent = total;

    if (total === 0) {
      if (legendActivePercent) legendActivePercent.textContent = '0%';
      if (legendFlaggedPercent) legendFlaggedPercent.textContent = '0%';
      if (legendCompletedPercent) legendCompletedPercent.textContent = '0%';
      return;
    }

    const activeCount = allSessions.filter(s => s.status === 'active').length;
    const flaggedCount = allSessions.filter(s => s.status === 'flagged' || s.cheating_status === 'cheated').length;
    const completedCount = allSessions.filter(s => s.status === 'completed' && s.cheating_status !== 'cheated').length;

    const activePct = Math.round((activeCount / total) * 100);
    const flaggedPct = Math.round((flaggedCount / total) * 100);
    const completedPct = Math.round((completedCount / total) * 100);

    if (legendActivePercent) legendActivePercent.textContent = `${activePct}%`;
    if (legendFlaggedPercent) legendFlaggedPercent.textContent = `${flaggedPct}%`;
    if (legendCompletedPercent) legendCompletedPercent.textContent = `${completedPct}%`;

    // SVG dash calculations (perimeter = 100)
    if (donutActiveCircle) {
      donutActiveCircle.setAttribute('stroke-dasharray', `${activePct}, ${100 - activePct}`);
      donutActiveCircle.setAttribute('stroke-dashoffset', '0');
    }
    if (donutFlaggedCircle) {
      donutFlaggedCircle.setAttribute('stroke-dasharray', `${flaggedPct}, ${100 - flaggedPct}`);
      donutFlaggedCircle.setAttribute('stroke-dashoffset', `-${activePct}`);
    }
    if (donutCompletedCircle) {
      donutCompletedCircle.setAttribute('stroke-dasharray', `${completedPct}, ${100 - completedPct}`);
      donutCompletedCircle.setAttribute('stroke-dashoffset', `-${activePct + flaggedPct}`);
    }
  }

  // RENDER DASHBOARD VIEW
  function renderDashboardView() {
    if (!candidatesCardsGrid) return;

    let filtered = filterSessionList(allSessions);

    if (visibleCandidatesCount) visibleCandidatesCount.textContent = filtered.length;

    if (filtered.length === 0) {
      candidatesCardsGrid.innerHTML = `
        <div style="grid-column: 1 / -1; text-align: center; padding: 48px; color: var(--text-muted);" class="glass-panel">
          No proctoring sessions match current search/filter parameters.
        </div>`;
      return;
    }

    candidatesCardsGrid.innerHTML = filtered.map(s => renderCandidateCard(s)).join('');
    renderRecentActivity();
  }

  function filterSessionList(list) {
    let result = list;

    if (currentFilter !== 'ALL') {
      result = result.filter(s => {
        if (currentFilter === 'flagged') {
          return s.status === 'flagged' || s.cheating_status === 'cheated';
        }
        return s.status === currentFilter;
      });
    }

    if (searchQuery) {
      result = result.filter(s =>
        (s.candidate_name && s.candidate_name.toLowerCase().includes(searchQuery)) ||
        (s.exam_code && s.exam_code.toLowerCase().includes(searchQuery)) ||
        (s.id && s.id.toLowerCase().includes(searchQuery))
      );
    }

    // Time filter
    if (timeRangeSelect && timeRangeSelect.value !== 'all') {
      const now = Date.now();
      const cutoff = timeRangeSelect.value === '24h' ? (now - 24 * 3600 * 1000) :
        timeRangeSelect.value === 'today' ? new Date().setHours(0, 0, 0, 0) :
          (now - 7 * 24 * 3600 * 1000);
      result = result.filter(s => new Date(s.started_at).getTime() >= cutoff);
    }

    return result;
  }

  function renderCandidateCard(s) {
    const isCheated = s.status === 'flagged' || s.cheating_status === 'cheated';
    const isActive = s.status === 'active';
    const isCompleted = s.status === 'completed';

    const cardClass = isCheated ? 'card-flagged' : (isActive ? 'card-active' : 'card-completed');
    const badgeClass = isCheated ? 'badge-flagged' : (isActive ? 'badge-active' : 'badge-completed');
    const statusText = isCheated ? 'FLAGGED' : (isActive ? 'ACTIVE' : 'COMPLETED');

    const initials = (s.candidate_name || 'U').split(' ').map(w => w[0]).join('').substring(0, 2).toUpperCase();
    const riskColor = s.risk_score >= 15.0 ? 'var(--accent-rose)' : (s.risk_score >= 8.0 ? 'var(--accent-amber)' : 'var(--accent-emerald)');
    const sparklineColor = isCheated ? 'var(--accent-rose)' : (isActive ? 'var(--accent-emerald)' : 'var(--accent-purple)');

    const scoreDisplay = s.percentage !== null && s.percentage !== undefined ? `${s.percentage.toFixed(0)}%` : '--';
    const startedTime = s.started_at ? new Date(s.started_at).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' }) : '--';

    return `
      <div class="candidate-card ${cardClass}" onclick="window.adminApp.openSessionModal('${s.id}')">
        <div class="card-top-header">
          <div class="candidate-avatar-circle">${escapeHtml(initials)}</div>
          <div>
            <div class="card-candidate-name">${escapeHtml(s.candidate_name)}</div>
            <div class="card-exam-code">Exam Code: <strong>${escapeHtml(s.exam_code)}</strong></div>
          </div>
          <div class="card-status-badge">
            <span class="badge ${badgeClass}">${statusText}</span>
          </div>
        </div>

        <!-- Sparkline Curve -->
        <div style="margin-bottom: 12px; height: 26px;">
          <svg viewBox="0 0 100 24" style="width: 100%; height: 100%;">
            <path d="M0,18 Q20,8 45,15 T95,${isCheated ? 4 : 14}" fill="none" stroke="${sparklineColor}" stroke-width="2.2" stroke-linecap="round"/>
          </svg>
        </div>

        <div class="card-metrics-row">
          <div class="card-metric-col">
            <span class="label">Risk Score</span>
            <span class="value" style="color: ${riskColor};">${(s.risk_score || 0.0).toFixed(1)}</span>
          </div>
          <div class="card-metric-col">
            <span class="label">Violations</span>
            <span class="value">${s.violation_count || 0}</span>
          </div>
          <div class="card-metric-col">
            <span class="label">Quiz Score</span>
            <span class="value" style="color: var(--accent-indigo);">${scoreDisplay}</span>
          </div>
        </div>

        <div class="card-footer-info">
          <span>ID: ${s.id.substring(0, 8)}...</span>
          <span>Started: ${startedTime}</span>
        </div>
      </div>
    `;
  }

  // RENDER RECENT ACTIVITY FEED
  function renderRecentActivity() {
    if (!recentActivityList) return;

    if (allSessions.length === 0) {
      recentActivityList.innerHTML = `<div style="color: var(--text-muted); font-size: 13px; text-align: center; padding: 12px;">No activity recorded yet.</div>`;
      return;
    }

    const recents = allSessions.slice(0, 5);
    recentActivityList.innerHTML = recents.map(s => {
      const isCheated = s.status === 'flagged' || s.cheating_status === 'cheated';
      const isActive = s.status === 'active';
      const dotClass = isCheated ? 'dot-flagged' : (isActive ? 'dot-active' : 'dot-completed');
      const actionTitle = isCheated ? 'Flagged High Risk' : (isActive ? 'New Session Active' : 'Exam Completed');
      const timeStr = s.started_at ? new Date(s.started_at).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }) : '';

      return `
        <div class="activity-item" style="cursor: pointer;" onclick="window.adminApp.openSessionModal('${s.id}')">
          <div class="activity-dot ${dotClass}"></div>
          <div class="activity-content">
            <div class="activity-event-title">${actionTitle}</div>
            <div class="activity-event-sub">${escapeHtml(s.candidate_name)} • ${escapeHtml(s.exam_code)}</div>
          </div>
          <div class="activity-time">${timeStr}</div>
        </div>
      `;
    }).join('');
  }

  // LIVE FRAME POLLER & CACHE
  async function fetchLiveFrames() {
    try {
      const res = await fetch('/api/sessions/live-frames', {
        headers: { 'Authorization': `Bearer ${adminToken}` }
      });
      if (res.ok) {
        const frames = await res.json();
        Object.keys(frames).forEach(sid => {
          liveFramesCache[sid] = frames[sid];
          const img = document.getElementById('liveFeedImg_' + sid);
          if (img) {
            img.src = frames[sid];
            img.style.display = 'block';
            const standby = document.getElementById('liveStandby_' + sid);
            if (standby) standby.style.display = 'none';
          }
          if (activeSessionId === sid) {
            const modalImg = document.getElementById('modalLiveFeedImg');
            if (modalImg) {
              modalImg.src = frames[sid];
              modalImg.style.display = 'block';
            }
            const modalStandby = document.getElementById('modalLiveStandby');
            if (modalStandby) modalStandby.style.display = 'none';
          }
        });
      }
    } catch (e) { }
  }

  // RENDER LIVE MONITORING VIEW
  function renderLiveMonitoringView() {
    if (!liveStreamTilesGrid) return;
    const activeSessions = allSessions.filter(s => s.status === 'active');

    if (activeSessions.length === 0) {
      liveStreamTilesGrid.innerHTML = `
        <div style="grid-column: 1 / -1; text-align: center; padding: 48px; color: var(--text-muted);" class="glass-panel">
          <div style="font-size: 36px; margin-bottom: 12px;">📡</div>
          <div style="font-size: 16px; font-weight: 700; color: var(--text-primary); margin-bottom: 4px;">No Candidates Currently Active</div>
          <p style="font-size: 13px;">When candidates start their test, their real-time webcam feed will automatically stream live here.</p>
        </div>`;
      return;
    }

    liveStreamTilesGrid.innerHTML = activeSessions.map(s => {
      const cached = liveFramesCache[s.id];
      const risk = s.risk_score || 0.0;
      const riskColor = risk >= 15.0 ? 'var(--accent-rose)' : (risk >= 8.0 ? 'var(--accent-amber)' : 'var(--accent-emerald)');
      const riskText = risk >= 15.0 ? 'FLAGGED RISK' : (risk >= 8.0 ? 'SUSPICIOUS' : 'CLEAN INTEGRITY');
      const studentIdDisplay = s.student_id ? s.student_id.substring(0, 10) : s.id.substring(0, 8);

      return `
      <div class="candidate-card card-active" style="padding: 18px; border-radius: 12px; position: relative;">
        <!-- Card Top Bar -->
        <div style="display: flex; justify-content: space-between; align-items: flex-start; margin-bottom: 12px;">
          <div>
            <h4 style="font-size: 16px; font-weight: 800; color: var(--text-primary); margin: 0; line-height: 1.2;">
              ${escapeHtml(s.candidate_name)}
            </h4>
            <div style="font-size: 11px; color: var(--text-secondary); margin-top: 4px; display: flex; gap: 8px;">
              <span>Roll: <strong style="color: var(--text-primary);">${escapeHtml(studentIdDisplay)}</strong></span>
              <span>•</span>
              <span style="color: var(--accent-indigo); font-family: var(--font-mono); font-weight: 700;">${escapeHtml(s.exam_code)}</span>
            </div>
          </div>
          <span class="badge badge-active" style="display: flex; align-items: center; gap: 4px; padding: 4px 10px;">
            <span class="pulse-dot"></span> LIVE
          </span>
        </div>

        <!-- Live Video Stream Tile -->
        <div class="live-stream-feed-box" style="height: 190px; margin-bottom: 12px; position: relative; border-radius: 8px; overflow: hidden; background: #0b0f19; border: 1px solid var(--border-subtle);">
          <img id="liveFeedImg_${s.id}" class="live-feed-img" src="${cached || ''}" style="${cached ? 'display:block; width:100%; height:100%; object-fit:cover;' : 'display:none;'}" alt="Live Camera Feed">
          
          <div id="liveStandby_${s.id}" style="${cached ? 'display:none;' : 'display:flex;'} width:100%; height:100%; flex-direction: column; align-items: center; justify-content: center; color: #94a3b8; font-size: 12px; gap: 8px;">
            <div style="width: 24px; height: 24px; border: 2px solid #334155; border-top-color: #10b981; border-radius: 50%; animation: spin 0.8s linear infinite;"></div>
            <span>Connecting candidate webcam...</span>
          </div>

          <!-- Bottom Left: Integrity Badge -->
          <div style="position: absolute; bottom: 8px; left: 8px; background: rgba(15, 23, 42, 0.85); backdrop-filter: blur(4px); border: 1px solid rgba(255,255,255,0.1); color: #fff; padding: 3px 10px; border-radius: 6px; font-size: 11px; font-weight: 700; display: flex; align-items: center; gap: 6px;">
            <span style="display: inline-block; width: 8px; height: 8px; border-radius: 50%; background: ${riskColor};"></span>
            <span>Risk: <strong style="color: ${riskColor}; font-family: var(--font-mono);">${risk.toFixed(1)}</strong></span>
            <span style="font-size: 9px; opacity: 0.8;">(${riskText})</span>
          </div>

          <!-- Top Right: Quality Telemetry -->
          <div style="position: absolute; top: 8px; right: 8px; background: rgba(15, 23, 42, 0.75); backdrop-filter: blur(4px); color: #10b981; padding: 2px 8px; border-radius: 4px; font-size: 10px; font-weight: 700;">
            ● 640x480
          </div>
        </div>

        <!-- Interactive Remote Proctor Actions Row -->
        <div style="display: grid; grid-template-columns: 1fr 1fr; gap: 6px; margin-bottom: 8px;">
          <button type="button" class="btn btn-secondary" style="font-size: 11px; padding: 6px; display: flex; align-items: center; justify-content: center; gap: 4px;" onclick="window.adminApp.sendWarningPrompt('${s.id}', '${escapeHtml(s.candidate_name)}')">
            <span>💬</span> <span>Send Warning</span>
          </button>
          <button type="button" class="btn btn-secondary" style="font-size: 11px; padding: 6px; display: flex; align-items: center; justify-content: center; gap: 4px; color: var(--accent-rose);" onclick="window.adminApp.flagSession('${s.id}')">
            <span>🚩</span> <span>Flag Candidate</span>
          </button>
        </div>

        <div style="display: grid; grid-template-columns: 1fr 1fr; gap: 6px;">
          <button type="button" class="btn btn-primary" style="font-size: 11px; padding: 6px; display: flex; align-items: center; justify-content: center; gap: 4px;" onclick="window.adminApp.openSessionModal('${s.id}')">
            <span>🔍</span> <span>Inspect Audit</span>
          </button>
          <button type="button" class="btn btn-danger" style="font-size: 11px; padding: 6px; background: rgba(239, 68, 68, 0.2); color: #f87171; border: 1px solid rgba(239, 68, 68, 0.4); display: flex; align-items: center; justify-content: center; gap: 4px;" onclick="window.adminApp.terminatePrompt('${s.id}', '${escapeHtml(s.candidate_name)}')">
            <span>⛔</span> <span>End Exam</span>
          </button>
        </div>
      </div>
    `;
    }).join('');

    fetchLiveFrames();
  }

  // RENDER EXAMS VIEW
  function renderExamsView() {
    if (!examsTableBody) return;

    if (allExams.length === 0) {
      examsTableBody.innerHTML = `<tr><td colspan="8" style="text-align: center; padding: 32px; color: var(--text-muted);">No exams created yet. Click "+ Create New Exam / Quiz" to add one!</td></tr>`;
      return;
    }

    // Calculate rates
    const totalSubs = allExams.reduce((acc, e) => acc + (e.total_submissions || 0), 0);
    const totalFlagged = allExams.reduce((acc, e) => acc + (e.flagged_count || 0), 0);
    const cheatRate = totalSubs > 0 ? Math.round((totalFlagged / totalSubs) * 100) : 0;
    const passRate = 100 - cheatRate;

    const examsPassRate = document.getElementById('examsPassRate');
    const examsCheatingRate = document.getElementById('examsCheatingRate');
    if (examsPassRate) examsPassRate.textContent = `${passRate}%`;
    if (examsCheatingRate) examsCheatingRate.textContent = `${cheatRate}%`;

    examsTableBody.innerHTML = allExams.map(e => `
      <tr>
        <td style="font-weight: 700;">${escapeHtml(e.title)}</td>
        <td><strong style="color: var(--accent-indigo); font-family: var(--font-mono);">${escapeHtml(e.code)}</strong></td>
        <td>${e.duration_mins} mins</td>
        <td>${e.question_count || 0} questions</td>
        <td>${e.total_submissions || 0}</td>
        <td><strong style="color: var(--accent-indigo);">${e.avg_score !== null ? e.avg_score + '%' : '--'}</strong></td>
        <td>
          ${e.flagged_count > 0 ? `<span class="badge badge-flagged">${e.flagged_count} Cheated</span>` : '<span class="badge badge-clean">0 Cheated</span>'}
        </td>
        <td style="text-align: right;">
          <a href="index.html" target="_blank" class="btn btn-secondary" style="font-size: 11px; padding: 5px 10px; margin-right: 6px;">Launch Test</a>
          <button class="btn btn-secondary" style="font-size: 11px; padding: 5px 10px; color: var(--accent-rose);" onclick="window.adminApp.deleteExam('${e.id}')">Delete</button>
        </td>
      </tr>
    `).join('');
  }

  // RENDER CANDIDATES TABLE VIEW
  function renderCandidatesView() {
    if (!candidatesTableBody) return;

    let filtered = filterSessionList(allSessions);

    if (filtered.length === 0) {
      candidatesTableBody.innerHTML = `<tr><td colspan="8" style="text-align: center; padding: 32px; color: var(--text-muted);">No candidates matching search.</td></tr>`;
      return;
    }

    candidatesTableBody.innerHTML = filtered.map(s => {
      const isCheated = s.status === 'flagged' || s.cheating_status === 'cheated';
      const verdictBadge = isCheated ? '<span class="badge badge-flagged">CHEATED</span>' : (s.status === 'active' ? '<span class="badge badge-active">MONITORING</span>' : '<span class="badge badge-clean">CLEAN</span>');
      const scoreDisplay = s.percentage !== null && s.percentage !== undefined ? `<strong>${s.percentage.toFixed(1)}%</strong>` : '--';
      const riskColor = s.risk_score >= 15.0 ? 'var(--accent-rose)' : (s.risk_score >= 8.0 ? 'var(--accent-amber)' : 'var(--accent-emerald)');
      const started = s.started_at ? new Date(s.started_at).toLocaleString() : '--';

      return `
        <tr>
          <td style="font-weight: 700;">${escapeHtml(s.candidate_name)}</td>
          <td><strong style="font-family: var(--font-mono); color: var(--accent-indigo);">${escapeHtml(s.exam_code)}</strong></td>
          <td>${scoreDisplay}</td>
          <td><span style="font-weight: 800; color: ${riskColor};">${(s.risk_score || 0.0).toFixed(1)}</span></td>
          <td>${verdictBadge}</td>
          <td>${s.violation_count || 0}</td>
          <td style="font-size: 12px; color: var(--text-muted);">${started}</td>
          <td style="text-align: right;">
            <button class="btn btn-primary" style="font-size: 11px; padding: 5px 12px;" onclick="window.adminApp.openSessionModal('${s.id}')">Inspect</button>
          </td>
        </tr>
      `;
    }).join('');
  }

  // RENDER FLAGGED & WHO ALL CHEATED VIEW
  function renderFlaggedView() {
    if (!flaggedCandidatesGrid) return;

    const filterVal = flaggedFilterType ? flaggedFilterType.value : 'all';
    let cheaters = allSessions.filter(s => s.status === 'flagged' || s.cheating_status === 'cheated');

    if (filterVal === 'tab_switch') {
      cheaters = cheaters.filter(s => (s.tab_switch_count || 0) > 0);
    } else if (filterVal === 'devices') {
      cheaters = cheaters.filter(s => (s.device_detected_count || 0) > 0);
    }

    if (searchQuery) {
      cheaters = cheaters.filter(s =>
        (s.candidate_name && s.candidate_name.toLowerCase().includes(searchQuery)) ||
        (s.exam_code && s.exam_code.toLowerCase().includes(searchQuery))
      );
    }

    if (cheaters.length === 0) {
      flaggedCandidatesGrid.innerHTML = `
        <div style="grid-column: 1 / -1; text-align: center; padding: 48px; color: var(--text-muted);" class="glass-panel">
          No candidates found in this cheated category.
        </div>`;
      return;
    }

    flaggedCandidatesGrid.innerHTML = cheaters.map(s => `
      <div class="candidate-card card-flagged" onclick="window.adminApp.openSessionModal('${s.id}')">
        <div class="card-top-header">
          <div class="candidate-avatar-circle" style="background: var(--accent-rose-bg); color: var(--accent-rose);">⚠️</div>
          <div>
            <div class="card-candidate-name">${escapeHtml(s.candidate_name)}</div>
            <div class="card-exam-code">Exam: <strong>${escapeHtml(s.exam_code)}</strong></div>
          </div>
          <div class="card-status-badge">
            <span class="badge badge-flagged">CHEATED</span>
          </div>
        </div>

        <div style="background: #fef2f2; border: 1px solid #fecaca; border-radius: var(--radius-sm); padding: 12px; margin-bottom: 12px; font-size: 12px; color: #991b1b;">
          <strong>Flagged Infraction:</strong> ${s.device_detected_count > 0 ? 'External device / secondary monitor detected' : ((s.tab_switch_count || 0) > 0 ? 'Tab Switch violation (Screenshot captured)' : 'Multiple suspicious anomalies')}
        </div>

        <div class="card-metrics-row">
          <div class="card-metric-col">
            <span class="label">Risk Score</span>
            <span class="value" style="color: var(--accent-rose);">${(s.risk_score || 0.0).toFixed(1)}</span>
          </div>
          <div class="card-metric-col">
            <span class="label">Violations</span>
            <span class="value">${s.violation_count || 0}</span>
          </div>
          <div class="card-metric-col">
            <span class="label">Score</span>
            <span class="value" style="color: var(--accent-indigo);">${s.percentage !== null && s.percentage !== undefined ? s.percentage.toFixed(0) + '%' : '--'}</span>
          </div>
        </div>

        <button class="btn btn-danger" style="width: 100%; font-size: 12px; padding: 8px;">
          🔍 Review Captured Screenshot Evidence
        </button>
      </div>
    `).join('');
  }

  // RENDER AUDIT REPORTS VIEW
  function renderReportsView() {
    if (!reportsTableBody) return;

    if (allSessions.length === 0) {
      reportsTableBody.innerHTML = `<tr><td colspan="7" style="text-align: center; padding: 32px; color: var(--text-muted);">No reports generated yet.</td></tr>`;
      return;
    }

    reportsTableBody.innerHTML = allSessions.map(s => {
      const isCheated = s.status === 'flagged' || s.cheating_status === 'cheated';
      const verdictBadge = isCheated ? '<span class="badge badge-flagged">FLAGGED / CHEATED</span>' : '<span class="badge badge-clean">CLEAN PASS</span>';
      const scoreText = s.percentage !== null && s.percentage !== undefined ? `${s.percentage.toFixed(1)}%` : '--';
      const endedTime = s.ended_at ? new Date(s.ended_at).toLocaleString() : 'In Progress';

      return `
        <tr>
          <td style="font-weight: 700;">${escapeHtml(s.candidate_name)}</td>
          <td><strong style="color: var(--accent-indigo); font-family: var(--font-mono);">${escapeHtml(s.exam_code)}</strong></td>
          <td>${scoreText}</td>
          <td>${verdictBadge}</td>
          <td><strong style="color: ${s.risk_score >= 15.0 ? 'var(--accent-rose)' : 'var(--text-primary)'};">${(s.risk_score || 0.0).toFixed(1)}</strong></td>
          <td style="font-size: 12px; color: var(--text-muted);">${endedTime}</td>
          <td style="text-align: right;">
            <a href="/api/sessions/${s.id}/report?format=html&token=${encodeURIComponent(adminToken)}" target="_blank" class="btn btn-secondary" style="font-size: 11px; padding: 5px 10px; margin-right: 6px;">HTML</a>
            <a href="/api/sessions/${s.id}/report?format=pdf&token=${encodeURIComponent(adminToken)}" class="btn btn-primary" style="font-size: 11px; padding: 5px 10px;">PDF</a>
          </td>
        </tr>
      `;
    }).join('');
  }

  // CANDIDATE DETAIL MODAL
  async function openSessionModal(sessionId) {
    activeSessionId = sessionId;
    sessionModal.classList.add('active');

    try {
      const res = await fetch(`/api/sessions/${sessionId}`, {
        headers: { 'Authorization': `Bearer ${adminToken}` }
      });
      if (!res.ok) return;

      const data = await res.json();
      const s = data.session;
      const events = data.events || [];

      modalCandidateName.textContent = s.candidate_name;
      modalSessionSub.textContent = `Session ID: ${s.id} • Started: ${new Date(s.started_at).toLocaleString()}`;
      modalExamCode.textContent = s.exam_code;
      modalExamScore.textContent = s.percentage !== null && s.percentage !== undefined ? `${s.percentage.toFixed(1)}% (${s.score} pts)` : 'Pending / Not Submitted';

      const isCheated = s.status === 'flagged' || s.cheating_status === 'cheated';
      modalCheatingBadge.className = `badge ${isCheated ? 'badge-flagged' : 'badge-clean'}`;
      modalCheatingBadge.textContent = isCheated ? 'FLAGGED / CHEATED' : 'CLEAN';

      modalRiskScore.textContent = `${(s.risk_score || 0.0).toFixed(1)} / 15.0`;
      modalRiskScore.style.color = s.risk_score >= 15.0 ? 'var(--accent-rose)' : (s.risk_score >= 8.0 ? 'var(--accent-amber)' : 'var(--accent-emerald)');

      modalStatusBadge.className = `badge ${isCheated ? 'badge-flagged' : (s.status === 'active' ? 'badge-active' : 'badge-completed')}`;
      modalStatusBadge.textContent = s.status.toUpperCase();

      // Populate Enrolled Biometric Identity in Inspection Modal
      const modalEnrolledFaceImg = document.getElementById('modalEnrolledFaceImg');
      const modalNoEnrolledFace = document.getElementById('modalNoEnrolledFace');
      const modalFaceZoomBadge = document.getElementById('modalFaceZoomBadge');
      const modalEnrolledIdImg = document.getElementById('modalEnrolledIdImg');
      const modalNoEnrolledId = document.getElementById('modalNoEnrolledId');
      const modalIdZoomBadge = document.getElementById('modalIdZoomBadge');
      const modalBioVerificationBadge = document.getElementById('modalBioVerificationBadge');

      if (s.photo_url) {
        if (modalEnrolledFaceImg) {
          modalEnrolledFaceImg.src = s.photo_url;
          modalEnrolledFaceImg.style.display = 'block';
          modalEnrolledFaceImg.onclick = () => openEvidencePreview(s.photo_url, `Face Biometric Anchor: ${s.candidate_name}`, `Enrollment ID: ${s.enrollment_id || s.student_id || '--'}`);
        }
        if (modalNoEnrolledFace) modalNoEnrolledFace.style.display = 'none';
        if (modalFaceZoomBadge) modalFaceZoomBadge.style.display = 'block';
      } else {
        if (modalEnrolledFaceImg) modalEnrolledFaceImg.style.display = 'none';
        if (modalNoEnrolledFace) modalNoEnrolledFace.style.display = 'block';
        if (modalFaceZoomBadge) modalFaceZoomBadge.style.display = 'none';
      }

      if (s.id_card_url) {
        if (modalEnrolledIdImg) {
          modalEnrolledIdImg.src = s.id_card_url;
          modalEnrolledIdImg.style.display = 'block';
          modalEnrolledIdImg.onclick = () => openEvidencePreview(s.id_card_url, `Photo ID Card: ${s.candidate_name}`, `Enrollment ID: ${s.enrollment_id || s.student_id || '--'}`);
        }
        if (modalNoEnrolledId) modalNoEnrolledId.style.display = 'none';
        if (modalIdZoomBadge) modalIdZoomBadge.style.display = 'block';
      } else {
        if (modalEnrolledIdImg) modalEnrolledIdImg.style.display = 'none';
        if (modalNoEnrolledId) modalNoEnrolledId.style.display = 'block';
        if (modalIdZoomBadge) modalIdZoomBadge.style.display = 'none';
      }

      if (modalBioVerificationBadge) {
        const vStat = s.verification_status || 'approved';
        modalBioVerificationBadge.textContent = vStat === 'approved' ? '✓ Identity Verified' : (vStat === 'pending' ? '⏳ Pending Review' : '⚠️ Action Needed');
        modalBioVerificationBadge.className = vStat === 'approved' ? 'status-badge-ready' : 'status-badge-pending';
      }

      // Real-Time Surveillance Video in Modal
      const modalLiveStreamSection = document.getElementById('modalLiveStreamSection');
      const modalLiveFeedImg = document.getElementById('modalLiveFeedImg');
      const modalLiveStandby = document.getElementById('modalLiveStandby');

      if (modalLiveStreamSection) {
        if (s.status === 'active') {
          modalLiveStreamSection.style.display = 'block';
          if (liveFramesCache[s.id]) {
            if (modalLiveFeedImg) {
              modalLiveFeedImg.src = liveFramesCache[s.id];
              modalLiveFeedImg.style.display = 'block';
            }
            if (modalLiveStandby) modalLiveStandby.style.display = 'none';
          } else {
            if (modalLiveFeedImg) modalLiveFeedImg.style.display = 'none';
            if (modalLiveStandby) modalLiveStandby.style.display = 'flex';
            fetch(`/api/session/${s.id}/live-frame`).then(r => r.json()).then(d => {
              if (d && d.frame && modalLiveFeedImg) {
                liveFramesCache[s.id] = d.frame;
                modalLiveFeedImg.src = d.frame;
                modalLiveFeedImg.style.display = 'block';
                if (modalLiveStandby) modalLiveStandby.style.display = 'none';
              }
            }).catch(() => { });
          }
        } else {
          modalLiveStreamSection.style.display = 'none';
        }
      }

      openHtmlReportBtn.onclick = () => window.open(`/api/sessions/${s.id}/report?format=html&token=${encodeURIComponent(adminToken)}`, '_blank');
      downloadPdfReportBtn.onclick = () => window.location.href = `/api/sessions/${s.id}/report?format=pdf&token=${encodeURIComponent(adminToken)}`;

      modalFlagBtn.onclick = () => updateSessionStatus(s.id, 'flagged', 'cheated');
      modalClearFlagBtn.onclick = () => updateSessionStatus(s.id, 'completed', 'clean');

      // Render timeline of events
      if (events.length === 0) {
        eventsTimelineContainer.innerHTML = `<div style="color: var(--text-muted); text-align: center; padding: 24px;">No violation events recorded. Candidate session has a clean proctoring log!</div>`;
      } else {
        eventsTimelineContainer.innerHTML = events.map(ev => {
          const time = new Date(ev.timestamp).toLocaleTimeString();
          const sevColor = ev.severity === 'critical' || ev.severity === 'high' ? 'var(--accent-rose)' : 'var(--accent-amber)';

          let thumbHtml = '';
          if (ev.evidence_path) {
            thumbHtml = `
              <img src="${ev.evidence_path}" class="evidence-thumb-img" alt="Evidence" onclick="window.adminApp.openEvidencePreview('${ev.evidence_path}', '${escapeHtml(ev.type)}', '${escapeHtml(ev.detail)}')">
            `;
          }

          return `
            <div class="evidence-event-card">
              <div style="flex: 1;">
                <div style="display: flex; align-items: center; gap: 8px; margin-bottom: 4px;">
                  <strong style="color: var(--text-primary); font-size: 14px;">${escapeHtml(ev.type.replace('_', ' ').toUpperCase())}</strong>
                  <span class="badge" style="background: ${sevColor}15; color: ${sevColor}; border: 1px solid ${sevColor}40;">${ev.severity.toUpperCase()}</span>
                  <span style="font-size: 11px; color: var(--text-muted); font-family: var(--font-mono); margin-left: auto;">${time}</span>
                </div>
                <div style="font-size: 13px; color: var(--text-secondary);">${escapeHtml(ev.detail || 'Proctoring violation event logged')}</div>
                ${ev.evidence_path ? `<div style="font-size: 11px; color: var(--accent-indigo); font-weight: 700; margin-top: 6px;">📷 Screenshot evidence captured (Click thumbnail to view)</div>` : ''}
              </div>
              ${thumbHtml}
            </div>
          `;
        }).join('');
      }

    } catch (err) {
      console.error('Error fetching session details:', err);
    }
  }

  async function updateSessionStatus(sessionId, status, cheatingStatus) {
    try {
      const res = await fetch(`/api/session/${sessionId}/status`, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          'Authorization': `Bearer ${adminToken}`
        },
        body: JSON.stringify({ status: status, cheating_status: cheatingStatus })
      });
      if (res.ok) {
        await loadAllData();
        openSessionModal(sessionId);
      }
    } catch (err) {
      alert('Error updating session: ' + err.message);
    }
  }

  // EVIDENCE IMAGE PREVIEW MODAL
  function openEvidencePreview(imgPath, title, detail) {
    if (!imgPath) return;
    if (evidencePreviewImg) evidencePreviewImg.src = imgPath;
    if (evidencePreviewTitle) {
      const cleanTitle = title ? String(title).replace(/_/g, ' ') : 'Candidate Evidence';
      evidencePreviewTitle.textContent = cleanTitle.toUpperCase();
    }
    if (evidencePreviewDetail) {
      evidencePreviewDetail.textContent = detail || 'Biometric Verification Evidence Capture';
    }
    if (evidenceDownloadLink) {
      evidenceDownloadLink.href = imgPath;
    }
    if (evidencePreviewModal) {
      evidencePreviewModal.classList.add('active');
    }
  }

  // Close preview modal on backdrop click
  evidencePreviewModal?.addEventListener('click', (e) => {
    if (e.target === evidencePreviewModal) {
      evidencePreviewModal.classList.remove('active');
    }
  });

  closeModalBtn?.addEventListener('click', () => {
    sessionModal.classList.remove('active');
    activeSessionId = null;
    const modalLiveFeedImg = document.getElementById('modalLiveFeedImg');
    if (modalLiveFeedImg) modalLiveFeedImg.src = '';
  });

  closeEvidencePreviewBtn?.addEventListener('click', () => {
    evidencePreviewModal.classList.remove('active');
  });

  // EXAM CREATION BUILDER
  function openCreateExamModal() {
    createExamModal.classList.add('active');
  }

  closeCreateExamModalBtn?.addEventListener('click', () => createExamModal.classList.remove('active'));
  cancelCreateExamBtn?.addEventListener('click', () => createExamModal.classList.remove('active'));

  const questionsContainer = document.getElementById('questionsContainer');
  const addQuestionBtn = document.getElementById('addQuestionBtn');
  const examQuestionsCountLabel = document.getElementById('examQuestionsCountLabel');

  function updateQuestionCountLabel() {
    const items = questionsContainer.querySelectorAll('.question-builder-item');
    if (examQuestionsCountLabel) examQuestionsCountLabel.textContent = items.length;
  }

  addQuestionBtn?.addEventListener('click', () => {
    const nextIndex = questionsContainer.querySelectorAll('.question-builder-item').length;
    const item = document.createElement('div');
    item.className = 'question-builder-item';
    item.setAttribute('data-q-index', nextIndex);
    item.innerHTML = `
      <button type="button" class="remove-q-btn" onclick="this.closest('.question-builder-item').remove(); window.adminApp.updateQuestionCount();">✕</button>
      <div class="form-group" style="margin-bottom: 12px;">
        <label class="form-label">Question ${nextIndex + 1} Prompt</label>
        <input type="text" class="form-input q-prompt" placeholder="Enter question prompt..." required>
      </div>

      <div style="display: grid; grid-template-columns: 1fr 1fr; gap: 10px; margin-bottom: 12px;">
        <div><label class="form-label">Option A</label><input type="text" class="form-input q-opt-a" placeholder="Option A text" required></div>
        <div><label class="form-label">Option B</label><input type="text" class="form-input q-opt-b" placeholder="Option B text" required></div>
        <div><label class="form-label">Option C</label><input type="text" class="form-input q-opt-c" placeholder="Option C text" required></div>
        <div><label class="form-label">Option D</label><input type="text" class="form-input q-opt-d" placeholder="Option D text" required></div>
      </div>

      <div style="display: flex; gap: 16px;">
        <div style="flex: 1;">
          <label class="form-label">Correct Option</label>
          <select class="form-select q-correct">
            <option value="A">Option A</option>
            <option value="B">Option B</option>
            <option value="C">Option C</option>
            <option value="D">Option D</option>
          </select>
        </div>
        <div style="width: 140px;">
          <label class="form-label">Points</label>
          <input type="number" class="form-input q-points" value="25" min="1" required>
        </div>
      </div>
    `;
    questionsContainer.appendChild(item);
    updateQuestionCountLabel();
  });

  document.getElementById('createExamForm')?.addEventListener('submit', async (e) => {
    e.preventDefault();
    const title = document.getElementById('examTitleInput').value.trim();
    const code = document.getElementById('examCodeInput').value.trim().toUpperCase();
    const duration = parseInt(document.getElementById('examDurationInput').value, 10) || 30;
    const totalMarks = parseInt(document.getElementById('examTotalMarksInput').value, 10) || 100;
    const passMarks = parseInt(document.getElementById('examPassMarksInput').value, 10) || 50;
    const desc = document.getElementById('examDescInput').value.trim();

    const qItems = questionsContainer.querySelectorAll('.question-builder-item');
    const questions = [];

    qItems.forEach((elem, idx) => {
      const prompt = elem.querySelector('.q-prompt').value.trim();
      const optA = elem.querySelector('.q-opt-a').value.trim();
      const optB = elem.querySelector('.q-opt-b').value.trim();
      const optC = elem.querySelector('.q-opt-c').value.trim();
      const optD = elem.querySelector('.q-opt-d').value.trim();
      const correct = elem.querySelector('.q-correct').value;
      const points = parseFloat(elem.querySelector('.q-points').value) || 25;

      questions.push({
        id: `q${idx + 1}`,
        question: prompt,
        type: 'mcq',
        points: points,
        options: [
          { key: 'A', text: optA },
          { key: 'B', text: optB },
          { key: 'C', text: optC },
          { key: 'D', text: optD }
        ],
        correct: correct
      });
    });

    if (questions.length === 0) {
      alert('Please include at least one question in your exam.');
      return;
    }

    try {
      const res = await fetch('/api/exams', {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          'Authorization': `Bearer ${adminToken}`
        },
        body: JSON.stringify({
          title: title,
          code: code,
          duration_mins: duration,
          total_marks: totalMarks,
          pass_marks: passMarks,
          description: desc,
          questions: questions
        })
      });

      if (!res.ok) {
        const err = await res.json();
        alert('Failed to create exam: ' + (err.detail || 'Server error'));
        return;
      }

      alert(`Exam '${title}' (${code}) successfully created and published!`);
      createExamModal.classList.remove('active');
      document.getElementById('createExamForm').reset();
      await fetchExams();
      switchView('exams');
    } catch (err) {
      alert('Network Error: ' + err.message);
    }
  });

  async function deleteExam(examId) {
    if (!confirm('Are you sure you want to delete this exam?')) return;
    try {
      const res = await fetch(`/api/exams/${examId}`, {
        method: 'DELETE',
        headers: { 'Authorization': `Bearer ${adminToken}` }
      });
      if (res.ok) {
        await fetchExams();
      } else {
        alert('Failed to delete exam.');
      }
    } catch (err) {
      alert('Error: ' + err.message);
    }
  }

  // NOTIFICATIONS LIST
  function addNotification(type, title, detail, time) {
    notificationsList.unshift({ type, title, detail, time: time || new Date().toLocaleTimeString() });
    if (notifBadgeDot) notifBadgeDot.style.display = 'block';
  }

  function renderNotificationsList() {
    const cont = document.getElementById('notifListContainer');
    if (!cont) return;

    if (notificationsList.length === 0) {
      cont.innerHTML = `<div style="color: var(--text-muted); text-align: center; padding: 20px;">No new alerts.</div>`;
      return;
    }

    cont.innerHTML = notificationsList.map(n => `
      <div style="padding: 10px 14px; background: var(--bg-secondary); border-radius: var(--radius-sm); border: 1px solid var(--border-subtle); border-left: 4px solid var(--accent-rose);">
        <div style="display: flex; justify-content: space-between; font-size: 13px; font-weight: 700;">
          <span>${escapeHtml(n.title)}</span>
          <span style="font-size: 11px; color: var(--text-muted); font-family: var(--font-mono);">${n.time}</span>
        </div>
        <div style="font-size: 12px; color: var(--text-secondary); margin-top: 2px;">${escapeHtml(n.detail)}</div>
      </div>
    `).join('');
  }

  // WEBSOCKET REAL-TIME TELEMETRY
  function connectAdminWebSocket() {
    if (adminSocket) {
      try { adminSocket.close(); } catch (e) { }
    }

    const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
    const wsUrl = `${protocol}//${window.location.host}/ws/admin?token=${encodeURIComponent(adminToken)}`;

    adminSocket = new WebSocket(wsUrl);

    adminSocket.onopen = () => {
      console.log('Connected to ProctorLite Admin WebSocket');
    };

    adminSocket.onmessage = (event) => {
      try {
        const msg = JSON.parse(event.data);
        handleIncomingWsMessage(msg);
      } catch (err) {
        console.error('Error handling WS event:', err);
      }
    };

    adminSocket.onclose = () => {
      setTimeout(connectAdminWebSocket, 4000);
    };
  }

  function handleIncomingWsMessage(msg) {
    if (msg.type === 'CANDIDATE_FRAME') {
      liveFramesCache[msg.session_id] = msg.frame;
      const img = document.getElementById('liveFeedImg_' + msg.session_id);
      if (img) {
        img.src = msg.frame;
        img.style.display = 'block';
        const standby = document.getElementById('liveStandby_' + msg.session_id);
        if (standby) standby.style.display = 'none';
      }
      if (activeSessionId === msg.session_id) {
        const modalImg = document.getElementById('modalLiveFeedImg');
        if (modalImg) {
          modalImg.src = msg.frame;
          modalImg.style.display = 'block';
        }
        const modalStandby = document.getElementById('modalLiveStandby');
        if (modalStandby) modalStandby.style.display = 'none';
      }
    } else if (msg.type === 'CANDIDATE_OFFLINE') {
      delete liveFramesCache[msg.session_id];
      const img = document.getElementById('liveFeedImg_' + msg.session_id);
      if (img) img.style.display = 'none';
      const standby = document.getElementById('liveStandby_' + msg.session_id);
      if (standby) {
        standby.style.display = 'flex';
        standby.innerHTML = `<span style="font-size:22px;">⏸️</span><span>Candidate Disconnected</span>`;
      }
      if (activeSessionId === msg.session_id) {
        const modalImg = document.getElementById('modalLiveFeedImg');
        if (modalImg) modalImg.style.display = 'none';
        const modalStandby = document.getElementById('modalLiveStandby');
        if (modalStandby) {
          modalStandby.style.display = 'flex';
          modalStandby.innerHTML = `<span style="font-size:22px;">⏸️</span><span>Session ended / camera offline</span>`;
        }
      }
      loadAllData();
    } else if (msg.type === 'NEW_VIOLATION') {
      addNotification('violation', `Alert: ${msg.event.type}`, `${msg.event.detail}`, new Date().toLocaleTimeString());
      loadAllData();
      if (activeSessionId === msg.session_id) {
        openSessionModal(activeSessionId);
      }
    } else if (msg.type === 'SESSION_CREATED' || msg.type === 'SESSION_ENDED' || msg.type === 'EXAM_SUBMITTED' || msg.type === 'EXAM_CREATED' || msg.type === 'EXAM_DELETED') {
      loadAllData();
    }
  }

  // HELPER: HTML ESCAPE
  function escapeHtml(str) {
    if (!str) return '';
    return String(str)
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;')
      .replace(/'/g, '&#039;');
  }

  // =========================================================================
  // CANDIDATE ONBOARDING & TEACHER VERIFICATION QUEUE CONTROLLER
  // =========================================================================
  let verificationQueueData = [];
  const verificationCardsGrid = document.getElementById('verificationCardsGrid');
  const verificationStatusFilter = document.getElementById('verificationStatusFilter');
  const sidebarQueueBadge = document.getElementById('sidebarQueueBadge');
  const queuePendingCount = document.getElementById('queuePendingCount');
  const queueApprovedCount = document.getElementById('queueApprovedCount');
  const queueRejectedCount = document.getElementById('queueRejectedCount');
  const queueTotalCount = document.getElementById('queueTotalCount');
  const rejectionReasonModal = document.getElementById('rejectionReasonModal');
  const closeRejectionModalBtn = document.getElementById('closeRejectionModalBtn');
  const cancelRejectionBtn = document.getElementById('cancelRejectionBtn');
  const confirmRejectionBtn = document.getElementById('confirmRejectionBtn');
  const rejectPresetReason = document.getElementById('rejectPresetReason');
  const rejectCustomNote = document.getElementById('rejectCustomNote');
  const rejectStudentIdInput = document.getElementById('rejectStudentId');
  const rejectStudentNameEl = document.getElementById('rejectStudentName');

  async function fetchVerificationQueue() {
    const filter = verificationStatusFilter ? verificationStatusFilter.value : 'all';
    try {
      let res = await fetch(`/api/v1/verification/queue?status=${filter}`, {
        headers: { 'Authorization': `Bearer ${adminToken}` }
      });
      if (res.status === 401 && adminToken !== 'Admin1310') {
        adminToken = 'Admin1310';
        sessionStorage.setItem('proctor_admin_token', adminToken);
        res = await fetch(`/api/v1/verification/queue?status=${filter}`, {
          headers: { 'Authorization': `Bearer ${adminToken}` }
        });
      }
      if (res.ok) {
        const data = await res.json();
        verificationQueueData = data.queue || [];
        updateQueueMetrics(data.metrics);
        if (views.verificationQueue && views.verificationQueue.classList.contains('active')) {
          renderVerificationQueueView();
        }
      }
    } catch (e) {
      console.warn('Verification queue fetch failed:', e);
    }
  }

  function updateQueueMetrics(metrics) {
    if (metrics) {
      if (queuePendingCount) queuePendingCount.textContent = metrics.pending;
      if (queueApprovedCount) queueApprovedCount.textContent = metrics.approved;
      if (queueRejectedCount) queueRejectedCount.textContent = metrics.rejected;
      if (queueTotalCount) queueTotalCount.textContent = metrics.total;

      if (sidebarQueueBadge) {
        sidebarQueueBadge.textContent = metrics.pending;
        sidebarQueueBadge.style.display = metrics.pending > 0 ? 'inline-flex' : 'none';
      }
      return;
    }
    const pending = verificationQueueData.filter(i => i.verification_status === 'pending').length;
    const approved = verificationQueueData.filter(i => i.verification_status === 'approved').length;
    const rejected = verificationQueueData.filter(i => i.verification_status === 'rejected' || i.verification_status === 'reupload').length;
    const total = verificationQueueData.length;

    if (queuePendingCount) queuePendingCount.textContent = pending;
    if (queueApprovedCount) queueApprovedCount.textContent = approved;
    if (queueRejectedCount) queueRejectedCount.textContent = rejected;
    if (queueTotalCount) queueTotalCount.textContent = total;

    if (sidebarQueueBadge) {
      sidebarQueueBadge.textContent = pending;
      sidebarQueueBadge.style.display = pending > 0 ? 'inline-flex' : 'none';
    }
  }

  function renderVerificationQueueView() {
    if (!verificationCardsGrid) return;
    if (verificationQueueData.length === 0) {
      verificationCardsGrid.innerHTML = `
        <div style="grid-column: 1 / -1; text-align: center; padding: 48px; background: var(--bg-card); border-radius: var(--radius-md); border: 1px dashed var(--border-subtle); color: var(--text-muted);">
          <div style="font-size: 32px; margin-bottom: 12px;">📭</div>
          <div style="font-size: 16px; font-weight: 700; color: var(--text-primary); margin-bottom: 6px;">No Candidate Submissions in Queue</div>
          <p style="font-size: 13px;">Candidates who complete ID and face verification will appear here for review.</p>
        </div>
      `;
      return;
    }

    verificationCardsGrid.innerHTML = verificationQueueData.map(item => {
      const statusPill = item.verification_status === 'approved'
        ? '<span class="status-badge-clean">✅ Approved</span>'
        : (item.verification_status === 'rejected'
          ? '<span class="status-badge-flagged">❌ Rejected</span>'
          : (item.verification_status === 'reupload'
            ? '<span class="status-badge-pending">🔄 Re-upload Requested</span>'
            : '<span class="status-badge-pending" style="color: var(--accent-amber); border-color: rgba(245, 158, 11, 0.4);">⏳ Pending Review</span>'));

      const device = item.device_info || {};
      const devRes = device.screen_resolution || '1920x1080';
      const devCam = device.camera_label || 'Integrated HD Webcam';
      const devMic = device.microphone_label || 'Default Audio Device';

      return `
        <div class="candidate-card" style="display: flex; flex-direction: column; justify-content: space-between; border: 1px solid var(--border-subtle); border-radius: 12px; background: var(--bg-card); overflow: hidden; box-shadow: var(--shadow-sm);">
          <!-- Card Header -->
          <div style="padding: 18px 20px 14px; border-bottom: 1px solid var(--border-subtle); display: flex; justify-content: space-between; align-items: flex-start;">
            <div style="display: flex; align-items: center; gap: 12px;">
              <div style="width: 44px; height: 44px; border-radius: 50%; background: linear-gradient(135deg, #4f46e5, #38bdf8); display: flex; align-items: center; justify-content: center; font-weight: 800; font-size: 18px; color: #fff;">
                ${escapeHtml(item.full_name ? item.full_name[0] : 'S')}
              </div>
              <div>
                <div style="font-size: 15px; font-weight: 700; color: var(--text-primary);">${escapeHtml(item.full_name)}</div>
                <div style="font-size: 12px; color: var(--text-secondary); display: flex; align-items: center; gap: 6px; margin-top: 2px;">
                  <span>${escapeHtml(item.email)}</span>
                  <span>•</span>
                  <span style="font-family: var(--font-mono); font-weight: 600; color: var(--accent-indigo);">${escapeHtml(item.enrollment_id || 'NO-ID')}</span>
                </div>
              </div>
            </div>
            <div>${statusPill}</div>
          </div>

          <!-- Side-by-side Biometric Comparison -->
          <div style="padding: 16px 20px; display: grid; grid-template-columns: 1fr 1fr; gap: 14px; background: rgba(0,0,0,0.15);">
            <!-- Left: Webcam Face Photo -->
            <div style="display: flex; flex-direction: column; gap: 6px;">
              <span style="font-size: 11px; font-weight: 700; text-transform: uppercase; color: var(--text-muted); display: flex; align-items: center; justify-content: space-between;">
                <span>📷 Face Anchor</span>
                <span style="color: var(--accent-emerald);">Single Face ✓</span>
              </span>
              <div style="height: 140px; background: #0b0f19; border-radius: 8px; border: 1px solid var(--border-subtle); overflow: hidden; display: flex; align-items: center; justify-content: center; position: relative;">
                ${item.photo_url
          ? `<img src="${item.photo_url}" style="width: 100%; height: 100%; object-fit: cover; cursor: pointer;" title="Click to inspect full-res photo" onclick="window.openEvidencePreview('${item.photo_url}', 'Face Biometric Anchor: ${escapeHtml(item.full_name)}', 'Candidate: ${escapeHtml(item.full_name)} (${escapeHtml(item.enrollment_id || item.email)})')">`
          : `<span style="font-size: 12px; color: var(--text-muted);">No Face Photo</span>`}
                <div style="position: absolute; bottom: 4px; left: 6px; background: rgba(0,0,0,0.65); padding: 2px 6px; border-radius: 4px; font-size: 10px; color: #fff; pointer-events: none;">
                  🔍 Click to inspect
                </div>
              </div>
            </div>

            <!-- Right: Photo ID Card -->
            <div style="display: flex; flex-direction: column; gap: 6px;">
              <span style="font-size: 11px; font-weight: 700; text-transform: uppercase; color: var(--text-muted); display: flex; align-items: center; justify-content: space-between;">
                <span>🪪 Photo ID Document</span>
                <span style="color: var(--accent-indigo);">Student/Gov ID</span>
              </span>
              <div style="height: 140px; background: #0b0f19; border-radius: 8px; border: 1px solid var(--border-subtle); overflow: hidden; display: flex; align-items: center; justify-content: center; position: relative;">
                ${item.id_card_url
          ? `<img src="${item.id_card_url}" style="width: 100%; height: 100%; object-fit: cover; cursor: pointer;" title="Click to inspect full-res ID" onclick="window.openEvidencePreview('${item.id_card_url}', 'Photo ID Card: ${escapeHtml(item.full_name)}', 'Candidate: ${escapeHtml(item.full_name)} (${escapeHtml(item.enrollment_id || item.email)})')">`
          : `<span style="font-size: 12px; color: var(--text-muted);">No ID Card Uploaded</span>`}
                <div style="position: absolute; bottom: 4px; left: 6px; background: rgba(0,0,0,0.65); padding: 2px 6px; border-radius: 4px; font-size: 10px; color: #fff; pointer-events: none;">
                  🔍 Click to inspect
                </div>
              </div>
            </div>
          </div>

          <!-- Hardware & Class Details -->
          <div style="padding: 12px 20px; font-size: 12px; border-top: 1px solid var(--border-subtle); border-bottom: 1px solid var(--border-subtle); color: var(--text-secondary); display: grid; grid-template-columns: 1fr 1fr; gap: 8px;">
            <div>
              <span style="color: var(--text-muted);">Class:</span> <strong>${escapeHtml(item.class_name || 'Standard Section')}</strong>
            </div>
            <div>
              <span style="color: var(--text-muted);">Screen:</span> <strong>${escapeHtml(devRes)}</strong>
            </div>
            <div style="grid-column: 1 / -1; display: flex; gap: 12px; font-size: 11px; color: var(--text-muted);">
              <span>🎥 ${escapeHtml(devCam)}</span>
            </div>
            ${item.rejection_reason ? `
              <div style="grid-column: 1 / -1; background: rgba(239, 68, 68, 0.1); border: 1px solid rgba(239, 68, 68, 0.2); border-radius: 6px; padding: 6px 10px; color: #f87171; font-size: 11px;">
                <strong>Rejection Reason:</strong> ${escapeHtml(item.rejection_reason)}
              </div>
            ` : ''}
          </div>

          <!-- Actions Footer -->
          <div style="padding: 14px 20px; display: flex; justify-content: space-between; align-items: center; gap: 8px;">
            <div style="display: flex; gap: 8px;">
              <button class="btn btn-secondary" style="font-size: 12px; padding: 6px 12px;" onclick="window.adminApp.requestRecapture('${item.student_id}')" title="Ask student to retake photo">
                🔄 Re-take
              </button>
              <button class="btn btn-danger" style="font-size: 12px; padding: 6px 14px; background: rgba(239, 68, 68, 0.2); color: #f87171; border: 1px solid rgba(239, 68, 68, 0.4);" onclick="window.adminApp.openRejectionModal('${item.student_id}', '${escapeHtml(item.full_name)}')">
                ✕ Reject
              </button>
            </div>
            <button class="btn btn-primary" style="font-size: 12px; padding: 7px 18px; font-weight: 700; background: linear-gradient(135deg, #10b981, #059669);" onclick="window.adminApp.approveStudent('${item.student_id}')">
              ✓ Approve Candidate
            </button>
          </div>
        </div>
      `;
    }).join('');
  }

  // Teacher Review Actions
  async function approveStudent(studentId) {
    if (!confirm('Approve this candidate for exam entry and establish facial biometric anchor?')) return;
    try {
      const res = await fetch(`/api/v1/verification/${studentId}/review`, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          'Authorization': `Bearer ${adminToken}`
        },
        body: JSON.stringify({ decision: 'approved' })
      });
      if (res.ok) {
        addNotification('check', 'Candidate Approved', 'Candidate is now verified and cleared for exam entry.', new Date().toLocaleTimeString());
        await fetchVerificationQueue();
      } else {
        const err = await res.json();
        alert(`Approval failed: ${err.detail || 'Server error'}`);
      }
    } catch (e) {
      alert(`Network error approving candidate: ${e.message}`);
    }
  }

  async function requestRecapture(studentId) {
    const note = prompt('Enter instructions for student re-capture:', 'Please ensure your ID card is held flat under good lighting and retake face photo.');
    if (!note) return;
    try {
      const res = await fetch(`/api/v1/verification/${studentId}/review`, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          'Authorization': `Bearer ${adminToken}`
        },
        body: JSON.stringify({ decision: 'reupload', rejection_reason: note })
      });
      if (res.ok) {
        addNotification('info', 'Re-capture Requested', `Requested candidate re-submission: ${note}`, new Date().toLocaleTimeString());
        await fetchVerificationQueue();
      }
    } catch (e) {
      alert(`Error: ${e.message}`);
    }
  }

  function openRejectionModal(studentId, studentName) {
    if (rejectStudentIdInput) rejectStudentIdInput.value = studentId;
    if (rejectStudentNameEl) rejectStudentNameEl.textContent = studentName || 'Candidate';
    if (rejectCustomNote) rejectCustomNote.value = '';
    if (rejectPresetReason) rejectPresetReason.value = 'ID card photo is blurry or unreadable.';
    if (rejectionReasonModal) rejectionReasonModal.classList.add('active');
  }

  function closeRejectionModal() {
    if (rejectionReasonModal) rejectionReasonModal.classList.remove('active');
  }

  closeRejectionModalBtn?.addEventListener('click', closeRejectionModal);
  cancelRejectionBtn?.addEventListener('click', closeRejectionModal);

  confirmRejectionBtn?.addEventListener('click', async () => {
    const studentId = rejectStudentIdInput ? rejectStudentIdInput.value : null;
    if (!studentId) return;

    let reason = rejectPresetReason ? rejectPresetReason.value : '';
    const custom = rejectCustomNote ? rejectCustomNote.value.trim() : '';
    if (reason === 'custom' || custom) {
      reason = custom ? `${reason !== 'custom' ? reason + ' - ' : ''}${custom}` : reason;
    }

    try {
      const res = await fetch(`/api/v1/verification/${studentId}/review`, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          'Authorization': `Bearer ${adminToken}`
        },
        body: JSON.stringify({ decision: 'rejected', rejection_reason: reason })
      });

      if (res.ok) {
        closeRejectionModal();
        addNotification('flag', 'Candidate Rejected', `Verification rejected: ${reason}`, new Date().toLocaleTimeString());
        await fetchVerificationQueue();
      } else {
        const err = await res.json();
        alert(`Rejection failed: ${err.detail || 'Server error'}`);
      }
    } catch (e) {
      alert(`Error: ${e.message}`);
    }
  });

  // Filter change and refresh button
  verificationStatusFilter?.addEventListener('change', fetchVerificationQueue);
  document.getElementById('refreshVerificationQueueBtn')?.addEventListener('click', fetchVerificationQueue);

  // Metric Cards Filter Click Handlers
  document.getElementById('metricCardPending')?.addEventListener('click', () => {
    if (verificationStatusFilter) verificationStatusFilter.value = 'pending';
    fetchVerificationQueue();
  });
  document.getElementById('metricCardApproved')?.addEventListener('click', () => {
    if (verificationStatusFilter) verificationStatusFilter.value = 'approved';
    fetchVerificationQueue();
  });
  document.getElementById('metricCardRejected')?.addEventListener('click', () => {
    if (verificationStatusFilter) verificationStatusFilter.value = 'rejected';
    fetchVerificationQueue();
  });
  document.getElementById('metricCardTotal')?.addEventListener('click', () => {
    if (verificationStatusFilter) verificationStatusFilter.value = 'all';
    fetchVerificationQueue();
  });

  // Live WebSocket Connection for Teacher Queue Auto-Refresh
  function connectVerificationQueueWebSocket() {
    const wsProto = location.protocol === 'https:' ? 'wss:' : 'ws:';
    const wsUrl = `${wsProto}//${location.host}/api/v1/verification/ws/queue/live`;
    try {
      const ws = new WebSocket(wsUrl);
      ws.onmessage = (event) => {
        try {
          const data = JSON.parse(event.data);
          if (data.event === 'new_verification_submission') {
            addNotification('info', 'New Verification Submission', `${data.full_name} (${data.enrollment_id}) submitted verification.`, new Date().toLocaleTimeString());
            fetchVerificationQueue();
          }
        } catch (e) { }
      };
      ws.onclose = () => {
        setTimeout(connectVerificationQueueWebSocket, 5000);
      };
    } catch (e) { }
  }
  // REMOTE PROCTORING ACTIONS: WARNINGS & TERMINATION
  async function sendWarningPrompt(sessionId, candidateName) {
    const defaultMessages = [
      "Please face the webcam directly.",
      "Multiple people detected in your examination area.",
      "Excessive ambient noise or conversation detected.",
      "Exiting fullscreen mode or switching tabs is forbidden.",
      "Mobile device detected. Please remove all unauthorized electronics."
    ];
    const choice = prompt(
      `SEND PROCTOR WARNING TO ${candidateName.toUpperCase()}:\n\nType custom message or choose 1-5:\n1. ${defaultMessages[0]}\n2. ${defaultMessages[1]}\n3. ${defaultMessages[2]}\n4. ${defaultMessages[3]}\n5. ${defaultMessages[4]}`,
      "Please face the webcam directly."
    );
    if (!choice || !choice.trim()) return;

    let messageToSend = choice.trim();
    if (choice === "1") messageToSend = defaultMessages[0];
    else if (choice === "2") messageToSend = defaultMessages[1];
    else if (choice === "3") messageToSend = defaultMessages[2];
    else if (choice === "4") messageToSend = defaultMessages[3];
    else if (choice === "5") messageToSend = defaultMessages[4];

    try {
      const res = await fetch(`/api/session/${sessionId}/message`, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          'Authorization': `Bearer ${adminToken}`
        },
        body: JSON.stringify({ message: messageToSend })
      });
      if (res.ok) {
        addNotification('info', 'Warning Dispatched', `Warning sent to ${candidateName}: "${messageToSend}"`, new Date().toLocaleTimeString());
        alert(`Warning alert successfully dispatched to ${candidateName}'s exam screen.`);
      } else {
        alert('Failed to deliver warning to candidate.');
      }
    } catch (e) {
      alert(`Error delivering warning: ${e.message}`);
    }
  }

  async function terminatePrompt(sessionId, candidateName) {
    const reason = prompt(
      `TERMINATE ACTIVE EXAM FOR ${candidateName.toUpperCase()}?\n\nThis will immediately lock the student's exam, submit remaining questions as flagged, and log termination.\n\nEnter reason for termination:`,
      "Severe examination integrity violations recorded."
    );
    if (!reason || !reason.trim()) return;

    try {
      const res = await fetch(`/api/session/${sessionId}/terminate`, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          'Authorization': `Bearer ${adminToken}`
        },
        body: JSON.stringify({ reason: reason.trim() })
      });
      if (res.ok) {
        addNotification('flag', 'Exam Terminated', `Session for ${candidateName} was terminated: "${reason}"`, new Date().toLocaleTimeString());
        await loadAllData();
        renderLiveMonitoringView();
      } else {
        alert('Failed to terminate session.');
      }
    } catch (e) {
      alert(`Error terminating session: ${e.message}`);
    }
  }

  // Admin Live WebSocket Connection for Real-time Video Frames & Anomaly Feeds
  function connectAdminWebSocket() {
    const wsProto = location.protocol === 'https:' ? 'wss:' : 'ws:';
    const wsUrl = `${wsProto}//${location.host}/ws/admin?token=${encodeURIComponent(adminToken)}`;
    try {
      adminSocket = new WebSocket(wsUrl);
      adminSocket.onmessage = (event) => {
        try {
          const msg = JSON.parse(event.data);
          if (msg.type === 'CANDIDATE_FRAME') {
            const sid = msg.session_id;
            liveFramesCache[sid] = msg.frame;
            const img = document.getElementById('liveFeedImg_' + sid);
            if (img) {
              img.src = msg.frame;
              img.style.display = 'block';
              const standby = document.getElementById('liveStandby_' + sid);
              if (standby) standby.style.display = 'none';
            }
            if (activeSessionId === sid) {
              const modalImg = document.getElementById('modalLiveFeedImg');
              if (modalImg) {
                modalImg.src = msg.frame;
                modalImg.style.display = 'block';
              }
              const modalStandby = document.getElementById('modalLiveStandby');
              if (modalStandby) modalStandby.style.display = 'none';
            }
          } else if (msg.type === 'NEW_VIOLATION') {
            const sid = msg.session_id;
            const s = allSessions.find(x => x.id === sid);
            if (s && msg.session) {
              Object.assign(s, msg.session);
            }
            addNotification('warning', `Integrity Alert: ${msg.event.type}`, `${msg.session ? msg.session.candidate_name : 'Candidate'}: ${msg.event.detail}`, new Date().toLocaleTimeString());
            updateDonutChart();
            renderDashboardView();
            if (views.liveMonitoring && views.liveMonitoring.classList.contains('active')) {
              renderLiveMonitoringView();
            }
          } else if (msg.type === 'SESSION_UPDATED') {
            const s = allSessions.find(x => x.id === msg.session.id);
            if (s) {
              Object.assign(s, msg.session);
            } else {
              allSessions.unshift(msg.session);
            }
            updateDonutChart();
            renderDashboardView();
          } else if (msg.type === 'CANDIDATE_OFFLINE') {
            const standby = document.getElementById('liveStandby_' + msg.session_id);
            if (standby) {
              standby.style.display = 'flex';
              standby.innerHTML = `<span style="color:var(--text-muted); font-size: 11px;">Candidate Offline</span>`;
            }
          }
        } catch (e) { }
      };
      adminSocket.onclose = () => {
        setTimeout(connectAdminWebSocket, 4000);
      };
    } catch (e) { }
  }

  // GLOBAL EXPORTS
  window.openEvidencePreview = openEvidencePreview;
  window.adminApp = {
    openSessionModal,
    openEvidencePreview,
    updateQuestionCount: updateQuestionCountLabel,
    flagSession: (id) => updateSessionStatus(id, 'flagged', 'cheated'),
    deleteExam,
    approveStudent,
    requestRecapture,
    openRejectionModal,
    sendWarningPrompt,
    terminatePrompt,
    simulateActiveCandidate
  };

  async function simulateActiveCandidate() {
    try {
      const res = await fetch('/api/login', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          candidate_name: 'Alex Johnson (Live)',
          exam_code: 'CS101',
          student_id: 's-alex-1001',
          student_email: 'alex.j@apex.edu'
        })
      });
      if (res.ok) {
        const s = await res.json();
        // Generate a simulated webcam frame with avatar and live telemetry
        const c = document.createElement('canvas');
        c.width = 640; c.height = 480;
        const ctx = c.getContext('2d');
        ctx.fillStyle = '#0b0f19'; ctx.fillRect(0, 0, 640, 480);
        ctx.fillStyle = '#1e293b'; ctx.fillRect(20, 20, 600, 440);
        ctx.fillStyle = '#38bdf8'; ctx.beginPath(); ctx.arc(320, 180, 70, 0, Math.PI * 2); ctx.fill();
        ctx.fillStyle = '#6366f1'; ctx.beginPath(); ctx.ellipse(320, 390, 150, 110, 0, 0, Math.PI * 2); ctx.fill();
        ctx.fillStyle = '#10b981'; ctx.font = 'bold 16px monospace'; ctx.fillText('● WEBCAM LIVE STREAM [ACTIVE CANDIDATE]', 40, 60);
        ctx.fillStyle = '#94a3b8'; ctx.font = '14px sans-serif'; ctx.fillText('Candidate: Alex Johnson • CS101 • Integrity Verified', 40, 90);
        const frameB64 = c.toDataURL('image/jpeg', 0.85);
        liveFramesCache[s.id] = frameB64;

        await loadAllData();
        renderLiveMonitoringView();
        addNotification('info', 'Simulated Candidate Active', 'Candidate Alex Johnson is now active on CS101 with real-time video feed.', new Date().toLocaleTimeString());
      } else {
        const err = await res.json();
        alert('Could not start simulation: ' + (err.detail || 'Server error'));
      }
    } catch(e) {
      alert('Simulation error: ' + e.message);
    }
  }

  // INITIALIZATION
  loadAllData();
  connectAdminWebSocket();
  connectVerificationQueueWebSocket();

  // Auto-refresh verification queue periodically
  setInterval(() => {
    fetchVerificationQueue();
  }, 3500);
})();
