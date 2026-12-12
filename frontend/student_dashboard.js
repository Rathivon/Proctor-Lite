(function() {
  let dashboardData = null;

  // Retrieve student credentials
  let studentEmail = localStorage.getItem('proctor_student_email') || 'alex@example.com';
  let studentRoll = localStorage.getItem('proctor_student_roll') || 'STU-1001';
  let studentName = localStorage.getItem('proctor_candidate_name') || 'Alex Johnson';
  let studentToken = localStorage.getItem('proctor_student_token') || '';

  // Elements
  const heroGreeting = document.getElementById('heroGreeting');
  const heroStudentEmail = document.getElementById('heroStudentEmail');
  const headerStudentName = document.getElementById('headerStudentName');
  const headerStudentRoll = document.getElementById('headerStudentRoll');
  const userAvatar = document.getElementById('userAvatar');
  const logoutBtn = document.getElementById('logoutBtn');

  // KPI elements
  const statCompleted = document.getElementById('statCompleted');
  const statAvgScore = document.getElementById('statAvgScore');
  const statCleanCount = document.getElementById('statCleanCount');
  const statFlaggedSub = document.getElementById('statFlaggedSub');
  const statTotalViolations = document.getElementById('statTotalViolations');

  // Tabs & panels
  const tabHistoryBtn = document.getElementById('tabHistoryBtn');
  const tabAvailableBtn = document.getElementById('tabAvailableBtn');
  const tabHistoryPanel = document.getElementById('tabHistoryPanel');
  const tabAvailablePanel = document.getElementById('tabAvailablePanel');
  const historyTabCount = document.getElementById('historyTabCount');
  const availableTabCount = document.getElementById('availableTabCount');

  const historyLoading = document.getElementById('historyLoading');
  const historyEmpty = document.getElementById('historyEmpty');
  const historyTableContainer = document.getElementById('historyTableContainer');
  const historyTableBody = document.getElementById('historyTableBody');
  const examCardGrid = document.getElementById('examCardGrid');

  // Modal
  const flagsModal = document.getElementById('flagsModal');
  const flagsModalTitle = document.getElementById('flagsModalTitle');
  const flagsModalSub = document.getElementById('flagsModalSub');
  const flagsModalList = document.getElementById('flagsModalList');

  // Switch tabs
  window.switchDashboardTab = function(tabName) {
    if (tabName === 'history') {
      tabHistoryBtn.classList.add('active');
      tabAvailableBtn.classList.remove('active');
      tabHistoryPanel.style.display = 'block';
      tabAvailablePanel.style.display = 'none';
    } else {
      tabAvailableBtn.classList.add('active');
      tabHistoryBtn.classList.remove('active');
      tabAvailablePanel.style.display = 'block';
      tabHistoryPanel.style.display = 'none';
    }
  };

  // Close flags modal
  window.closeFlagsModal = function() {
    flagsModal.classList.remove('active');
  };

  // Fetch Dashboard Data
  async function loadDashboard() {
    try {
      historyLoading.style.display = 'block';
      historyEmpty.style.display = 'none';
      historyTableContainer.style.display = 'none';

      const headers = {};
      if (studentToken) {
        headers['Authorization'] = `Bearer ${studentToken}`;
      }

      const url = `/api/student/dashboard?email=${encodeURIComponent(studentEmail)}&roll_number=${encodeURIComponent(studentRoll)}`;
      const res = await fetch(url, { headers });

      if (!res.ok) {
        // If unauthorized, fallback to query or demo
        console.warn('Dashboard fetch response not OK:', res.status);
      }

      dashboardData = await res.json();
      renderDashboard(dashboardData);
    } catch (err) {
      console.error('Failed to load dashboard data:', err);
      historyLoading.innerHTML = `<div style="color: var(--accent-rose);">Error loading dashboard: ${err.message}. <button class="btn btn-secondary" onclick="location.reload()" style="margin-left: 10px;">Retry</button></div>`;
    }
  }

  function renderDashboard(data) {
    const student = data.student || { name: studentName, email: studentEmail, roll_number: studentRoll };
    const stats = data.stats || {};
    const history = data.history || [];
    const exams = data.exams || [];

    // Header & Hero
    headerStudentName.textContent = student.name || 'Candidate';
    headerStudentRoll.textContent = student.roll_number || 'STU';
    userAvatar.textContent = (student.name || 'S').charAt(0).toUpperCase();
    heroGreeting.textContent = `Welcome back, ${student.name || 'Candidate'} 👋`;
    heroStudentEmail.textContent = `${student.email || studentEmail} • ${student.roll_number || studentRoll}`;

    // KPIs
    statCompleted.textContent = stats.completed_count || 0;
    statAvgScore.textContent = `${(stats.avg_percentage || 0).toFixed(1)}%`;
    if ((stats.avg_percentage || 0) >= 60) {
      statAvgScore.style.color = 'var(--accent-emerald)';
    } else if ((stats.avg_percentage || 0) >= 40) {
      statAvgScore.style.color = 'var(--accent-amber)';
    } else {
      statAvgScore.style.color = 'var(--accent-rose)';
    }

    statCleanCount.textContent = `${stats.clean_count || 0} Clean`;
    statFlaggedSub.textContent = `${stats.flagged_count || 0} flagged assessment(s)`;
    statTotalViolations.textContent = stats.total_violations || 0;

    historyTabCount.textContent = history.length;
    availableTabCount.textContent = exams.length;

    // Render History Table
    historyLoading.style.display = 'none';
    if (history.length === 0) {
      historyEmpty.style.display = 'block';
      historyTableContainer.style.display = 'none';
    } else {
      historyEmpty.style.display = 'none';
      historyTableContainer.style.display = 'block';
      renderHistoryTable(history);
    }

    // Render Available & Scheduled Exams
    renderExamsGrid(exams);
  }

  function renderHistoryTable(history) {
    historyTableBody.innerHTML = '';

    history.forEach(session => {
      const tr = document.createElement('tr');
      tr.style.borderBottom = '1px solid var(--border-subtle)';
      tr.style.transition = 'var(--transition-fast)';

      const dateStr = session.started_at ? new Date(session.started_at).toLocaleString() : 'N/A';
      const scoreStr = session.score !== null ? `${session.score} / ${session.max_score || 100}` : 'In Progress';
      const pct = session.percentage !== null ? session.percentage : null;
      const passMarks = session.pass_marks || 50;
      const isPassed = pct !== null ? pct >= passMarks : false;

      // Result Badge
      let resultBadge = `<span class="badge" style="background: var(--bg-secondary); color: var(--text-muted);">In Progress</span>`;
      if (pct !== null) {
        resultBadge = isPassed
          ? `<span class="badge badge-clean" style="font-weight: 700;">PASSED</span>`
          : `<span class="badge badge-flagged" style="font-weight: 700;">FAILED</span>`;
      }

      // Cheating / Integrity Badge
      let cheatingBadge = '';
      const cStatus = session.cheating_status || 'clean';
      if (cStatus === 'cheated' || session.status === 'flagged') {
        cheatingBadge = `<span class="badge badge-flagged" style="font-weight: 700;">⚠️ CHEATING FLAGGED</span>`;
      } else if (cStatus === 'suspicious') {
        cheatingBadge = `<span class="badge" style="background: var(--accent-amber-bg); color: var(--accent-amber); border: 1px solid var(--accent-amber-border); font-weight: 700;">REVIEW REQUIRED</span>`;
      } else {
        cheatingBadge = `<span class="badge badge-clean" style="font-weight: 700;">✅ CLEAN VERDICT</span>`;
      }

      const vCount = session.violation_count || 0;
      const flagBtnHtml = vCount > 0
        ? `<button type="button" class="btn btn-secondary" style="font-size: 11px; padding: 4px 10px; color: var(--accent-rose); border-color: var(--accent-rose-border); background: var(--accent-rose-bg);" onclick="openFlagsForSession('${session.id}')">
             ⚠️ ${vCount} Infraction${vCount > 1 ? 's' : ''} Logged
           </button>`
        : `<span style="font-size: 12px; color: var(--accent-emerald); font-weight: 600;">✨ No Infractions</span>`;

      tr.innerHTML = `
        <td style="padding: 14px 18px;">
          <div style="font-weight: 700; color: var(--text-primary);">${escapeHtml(session.exam_code)}</div>
          <div style="font-size: 12px; color: var(--text-secondary);">${escapeHtml(session.exam_title || 'Online Assessment')}</div>
        </td>
        <td style="padding: 14px 18px; font-size: 13px; color: var(--text-secondary); font-family: var(--font-mono);">
          ${dateStr}
        </td>
        <td style="padding: 14px 18px;">
          <div style="font-weight: 700; font-size: 14px; color: var(--text-primary);">${scoreStr}</div>
          <div style="font-size: 12px; color: ${isPassed ? 'var(--accent-emerald)' : 'var(--accent-rose)'}; font-weight: 600;">
            ${pct !== null ? `${pct.toFixed(1)}%` : ''}
          </div>
        </td>
        <td style="padding: 14px 18px;">${resultBadge}</td>
        <td style="padding: 14px 18px;">${cheatingBadge}</td>
        <td style="padding: 14px 18px;">${flagBtnHtml}</td>
        <td style="padding: 14px 18px; text-align: right;">
          <a href="/api/sessions/${session.id}/report?format=html&token=bETU@1310" target="_blank" class="btn btn-secondary" style="font-size: 11px; padding: 5px 12px; display: inline-flex; align-items: center; gap: 4px;">
            <span>Report</span>
            <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
              <path d="M18 13v6a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h6"></path>
              <polyline points="15 3 21 3 21 9"></polyline>
              <line x1="10" y1="14" x2="21" y2="3"></line>
            </svg>
          </a>
        </td>
      `;
      historyTableBody.appendChild(tr);
    });
  }

  function renderExamsGrid(exams) {
    examCardGrid.innerHTML = '';

    if (exams.length === 0) {
      examCardGrid.innerHTML = `<div style="grid-column: 1/-1; text-align: center; padding: 40px; color: var(--text-muted);">No exams available at this time.</div>`;
      return;
    }

    exams.forEach(ex => {
      const card = document.createElement('div');
      card.className = 'exam-entry-card';

      const isScheduled = ex.status === 'scheduled' || !!ex.schedule_start;
      const statusBadge = isScheduled
        ? `<span class="badge" style="background: var(--accent-purple-bg); color: var(--accent-purple); border: 1px solid var(--accent-purple-border); font-weight: 700;">📅 SCHEDULED</span>`
        : `<span class="badge badge-active" style="font-weight: 700;">🟢 ACTIVE NOW</span>`;

      let scheduleInfo = '';
      if (isScheduled && ex.schedule_start) {
        const schedDate = new Date(ex.schedule_start).toLocaleString();
        scheduleInfo = `
          <div style="background: var(--bg-secondary); border-radius: 6px; padding: 8px 12px; font-size: 12px; color: var(--text-secondary); display: flex; align-items: center; gap: 6px;">
            <span>🕒</span> <strong>Scheduled Start:</strong> ${schedDate}
          </div>
        `;
      }

      card.innerHTML = `
        <div>
          <div style="display: flex; justify-content: space-between; align-items: flex-start; margin-bottom: 12px;">
            <div>
              <span style="font-family: var(--font-mono); font-size: 12px; font-weight: 700; color: var(--accent-indigo); text-transform: uppercase;">
                ${escapeHtml(ex.code)}
              </span>
              <h3 style="font-size: 17px; font-weight: 800; color: var(--text-primary); margin-top: 4px;">
                ${escapeHtml(ex.title)}
              </h3>
            </div>
            ${statusBadge}
          </div>

          <p style="font-size: 13px; color: var(--text-secondary); line-height: 1.5; margin-bottom: 16px;">
            ${escapeHtml(ex.description || 'Comprehensive proctored assessment.')}
          </p>

          <div style="display: flex; gap: 16px; font-size: 12px; color: var(--text-secondary); margin-bottom: 14px; flex-wrap: wrap;">
            <div>⏱️ <strong>Duration:</strong> ${ex.duration_mins || 30} mins</div>
            <div>🎯 <strong>Pass Score:</strong> ${ex.pass_marks || 50}%</div>
            <div>❓ <strong>Questions:</strong> ${ex.question_count || (ex.questions ? ex.questions.length : 0)}</div>
          </div>

          ${scheduleInfo}
        </div>

        <div style="margin-top: 14px; border-top: 1px solid var(--border-subtle); padding-top: 14px;">
          <a href="index.html?code=${encodeURIComponent(ex.code)}" class="btn btn-primary" style="width: 100%; display: flex; align-items: center; justify-content: center; gap: 8px; padding: 10px;">
            <span>🚀 Enter Assessment & Pre-Checks</span>
          </a>
        </div>
      `;
      examCardGrid.appendChild(card);
    });
  }

  // Open modal with telemetry and flags for selected session
  window.openFlagsForSession = function(sessionId) {
    if (!dashboardData || !dashboardData.history) return;
    const session = dashboardData.history.find(s => s.id === sessionId);
    if (!session) return;

    flagsModalTitle.textContent = `Proctoring Telemetry: ${session.exam_code}`;
    flagsModalSub.textContent = `Candidate: ${session.candidate_name} | Session ID: ${session.id.slice(0, 8)}... | Risk Score: ${session.risk_score} / 15.0`;

    const events = session.events || [];
    flagsModalList.innerHTML = '';

    if (events.length === 0) {
      flagsModalList.innerHTML = `<div style="text-align: center; padding: 24px; color: var(--text-muted);">No infractions were recorded for this session. Excellent integrity!</div>`;
    } else {
      events.forEach((ev, idx) => {
        const item = document.createElement('div');
        item.style.background = 'var(--bg-secondary)';
        item.style.border = '1px solid var(--border-subtle)';
        item.style.borderRadius = 'var(--radius-sm)';
        item.style.padding = '12px 16px';
        item.style.display = 'flex';
        item.style.justifyContent = 'space-between';
        item.style.alignItems = 'flex-start';
        item.style.gap = '12px';

        let sevBadge = `<span class="badge" style="background: var(--bg-card);">${ev.severity || 'info'}</span>`;
        if (ev.severity === 'critical') {
          sevBadge = `<span class="badge badge-flagged" style="font-weight: 800;">CRITICAL</span>`;
        } else if (ev.severity === 'high') {
          sevBadge = `<span class="badge badge-flagged">HIGH</span>`;
        } else if (ev.severity === 'medium') {
          sevBadge = `<span class="badge" style="background: var(--accent-amber-bg); color: var(--accent-amber); border: 1px solid var(--accent-amber-border);">MEDIUM</span>`;
        } else {
          sevBadge = `<span class="badge badge-clean">LOW</span>`;
        }

        const timeStr = ev.timestamp ? new Date(ev.timestamp).toLocaleTimeString() : 'N/A';

        item.innerHTML = `
          <div>
            <div style="display: flex; align-items: center; gap: 8px; margin-bottom: 4px;">
              <strong style="color: var(--text-primary); font-size: 13px; text-transform: uppercase;">
                ${escapeHtml((ev.type || 'flag').replace('_', ' '))}
              </strong>
              ${sevBadge}
            </div>
            <div style="font-size: 13px; color: var(--text-secondary); line-height: 1.4;">
              ${escapeHtml(ev.detail || 'Proctoring alert flagged by detector.')}
            </div>
          </div>
          <div style="font-size: 11px; color: var(--text-muted); font-family: var(--font-mono); white-space: nowrap;">
            ${timeStr}
          </div>
        `;
        flagsModalList.appendChild(item);
      });
    }

    flagsModal.classList.add('active');
  };

  // Logout handler
  logoutBtn.addEventListener('click', () => {
    if (confirm('Are you sure you want to log out of your student dashboard?')) {
      localStorage.removeItem('proctor_student_token');
      sessionStorage.clear();
      window.location.href = 'index.html';
    }
  });

  function escapeHtml(str) {
    if (!str) return '';
    return String(str)
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;')
      .replace(/'/g, '&#039;');
  }

  // Load on start
  loadDashboard();
})();
