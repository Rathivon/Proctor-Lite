(function () {
  const sessionId = sessionStorage.getItem('proctor_session_id');
  const candidateName = sessionStorage.getItem('proctor_candidate_name') || 'Candidate';
  const examCode = sessionStorage.getItem('proctor_exam_code') || 'CS101';

  if (!sessionId) {
    alert('No active proctoring session found. Redirecting to student verification portal.');
    window.location.href = 'index.html';
    return;
  }

  // Display credentials
  const candidateDisplay = document.getElementById('candidateDisplay');
  const examDisplay = document.getElementById('examDisplay');
  if (candidateDisplay) candidateDisplay.textContent = candidateName;
  if (examDisplay) examDisplay.textContent = examCode;

  const examSessionStartTime = Date.now();
  let isScreenSharingPromptActive = false;

  // DOM Elements
  const webcamVideo = document.getElementById('webcamVideo');
  const captureCanvas = document.getElementById('captureCanvas');
  const canvasCtx = captureCanvas.getContext('2d');
  const screenCanvas = document.getElementById('screenCanvas');
  const screenCtx = screenCanvas.getContext('2d');

  const warningBanner = document.getElementById('warningBanner');
  const warningTitle = document.getElementById('warningTitle');
  const warningMessage = document.getElementById('warningMessage');
  const violationCountElem = document.getElementById('violationCount');
  const wsStatusElem = document.getElementById('wsStatus');
  const fullscreenBtn = document.getElementById('fullscreenBtn');
  const submitExamBtn = document.getElementById('submitExamBtn');
  const timerDisplay = document.getElementById('timerDisplay');
  const riskScoreVal = document.getElementById('riskScoreVal');
  const riskMeterBar = document.getElementById('riskMeterBar');
  const progressLabel = document.getElementById('progressLabel');

  const dynamicQuestionsContainer = document.getElementById('dynamicQuestionsContainer');
  const examSectionTitle = document.getElementById('examSectionTitle');
  const examSectionDesc = document.getElementById('examSectionDesc');

  // Result Modal
  const examResultModal = document.getElementById('examResultModal');
  const resultStatusIcon = document.getElementById('resultStatusIcon');
  const resultTitle = document.getElementById('resultTitle');
  const resultSub = document.getElementById('resultSub');
  const resultScoreVal = document.getElementById('resultScoreVal');
  const resultPercentageVal = document.getElementById('resultPercentageVal');
  const resultCheatingBadge = document.getElementById('resultCheatingBadge');
  const resultViolationsSummary = document.getElementById('resultViolationsSummary');
  const resultViewReportBtn = document.getElementById('resultViewReportBtn');
  const proctorMessageModal = document.getElementById('proctorMessageModal');
  const proctorMessageText = document.getElementById('proctorMessageText');
  const ackProctorMessageBtn = document.getElementById('ackProctorMessageBtn');

  let socket = null;
  let frameInterval = null;
  let warningCount = 0;
  let currentRiskScore = 0.0;
  let timerSeconds = 30 * 60;
  let timerInterval = null;
  let screenStream = null;
  let screenVideoElem = null;

  // Strict Tab Switch Enforcer (7 strikes: warnings 1-6, 7th strike = exam termination)
  let tabSwitchViolations = 0;
  const MAX_TAB_SWITCHES = 7;
  let lastTabSwitchTime = 0;

  let loadedExam = null;
  let userAnswers = {};
  let markedQuestions = new Set();
  let questionIdsList = [];

  // Palette DOM Elements
  const questionPaletteGrid = document.getElementById('questionPaletteGrid');
  const paletteAnsweredCount = document.getElementById('paletteAnsweredCount');
  const paletteReviewCount = document.getElementById('paletteReviewCount');
  const paletteRemainingCount = document.getElementById('paletteRemainingCount');

  // Confirmation Modal Elements
  const submitConfirmModal = document.getElementById('submitConfirmModal');
  const confirmAnsweredCount = document.getElementById('confirmAnsweredCount');
  const confirmReviewCount = document.getElementById('confirmReviewCount');
  const confirmRemainingCount = document.getElementById('confirmRemainingCount');
  const confirmWarningAlert = document.getElementById('confirmWarningAlert');
  const confirmFinalSubmitBtn = document.getElementById('confirmFinalSubmitBtn');

  // FULLSCREEN MODE
  function requestFullscreen() {
    if (document.documentElement.requestFullscreen) {
      document.documentElement.requestFullscreen().catch(() => { });
    }
  }
  fullscreenBtn?.addEventListener('click', requestFullscreen);

  // FETCH EXAM & RENDER QUESTIONS
  async function loadExamData() {
    try {
      const res = await fetch(`/api/exams/${encodeURIComponent(examCode)}`);
      if (res.ok) {
        loadedExam = await res.json();
        renderExamInterface(loadedExam);
      } else {
        renderFallbackQuestions();
      }
    } catch (err) {
      renderFallbackQuestions();
    }
  }

  function renderExamInterface(exam) {
    if (exam.title) examSectionTitle.textContent = exam.title;
    if (exam.description) examSectionDesc.textContent = exam.description;

    const durationMins = exam.duration_mins || 30;
    startTimer(durationMins * 60);

    const questions = exam.questions || [];
    if (questions.length === 0) {
      dynamicQuestionsContainer.innerHTML = `<div style="text-align: center; padding: 32px; color: var(--text-muted);">No questions found for this exam.</div>`;
      return;
    }

    questionIdsList = questions.map(q => q.id);
    renderQuestionPalette(questionIdsList);
    updateProgressAndPalette();

    dynamicQuestionsContainer.innerHTML = questions.map((q, idx) => {
      const qType = q.type || 'mcq';

      if (qType === 'coding') {
        const starterCode = q.starter_code || '# Write your solution here\n';
        if (!userAnswers[q.id]) userAnswers[q.id] = starterCode;

        return `
        <div class="question-card" id="card_${q.id}">
          <div style="display: flex; justify-content: space-between; align-items: flex-start; margin-bottom: 14px; gap: 12px; flex-wrap: wrap;">
            <div style="font-weight: 800; font-size: 16px; color: var(--text-primary); line-height: 1.4; flex: 1;">
              Question ${idx + 1}. <span class="badge" style="background: rgba(99,102,241,0.15); color: var(--accent-indigo); margin-right: 6px;">CODING</span> ${escapeHtml(q.question)}
            </div>
            <div style="display: flex; align-items: center; gap: 8px;">
              <button type="button" class="mark-review-btn" id="review_btn_${q.id}" onclick="window.candidateApp.toggleReview('${q.id}', this)" title="Mark question to double check later">
                <span>⭐</span> <span>Mark for Review</span>
              </button>
              <span class="badge" style="background: var(--bg-secondary); color: var(--text-muted); border: 1px solid var(--border-subtle); font-size: 11px;">${q.points || 50} pts</span>
            </div>
          </div>
          
          <div class="code-editor-wrapper">
            <div class="code-editor-topbar">
              <span class="code-editor-lang-badge">🐍 Python 3 (Sandboxed)</span>
              <span style="font-size: 11px; color: var(--text-muted);">Proctored Code Environment</span>
            </div>
            <textarea class="code-textarea" id="code_${q.id}" spellcheck="false" oninput="window.candidateApp.handleCodeInput('${q.id}', this.value)" onkeydown="window.candidateApp.handleCodeKey(event, this)">${escapeHtml(userAnswers[q.id])}</textarea>
            <div class="code-editor-footer">
              <span style="font-size: 11px; color: var(--text-muted);">Tab key indented (4 spaces). Infinite loops killed after 3.0s.</span>
              <button type="button" class="code-run-btn" id="btn_run_${q.id}" onclick="window.candidateApp.runSampleCode('${q.id}')">
                <span>▶</span> <span>Run Sample Tests</span>
              </button>
            </div>
          </div>

          <div class="code-console-output" id="console_${q.id}">
            <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 8px;">
              <strong style="color: var(--text-primary);">Test Case Execution Results</strong>
              <span id="console_status_${q.id}"></span>
            </div>
            <div class="code-test-grid" id="test_grid_${q.id}"></div>
            <div id="console_error_${q.id}" style="color: var(--accent-rose); margin-top: 8px; white-space: pre-wrap; font-size: 11px;"></div>
          </div>
        </div>
        `;
      }

      const optionsHtml = (q.options || []).map(opt => `
        <label class="option-item" onclick="window.candidateApp.selectAnswer('${q.id}', '${opt.key}', this)">
          <input type="radio" name="q_${q.id}" value="${opt.key}">
          <span><strong>${opt.key})</strong> ${escapeHtml(opt.text)}</span>
        </label>
      `).join('');

      return `
        <div class="question-card" id="card_${q.id}">
          <div style="display: flex; justify-content: space-between; align-items: flex-start; margin-bottom: 14px; gap: 12px; flex-wrap: wrap;">
            <div style="font-weight: 800; font-size: 16px; color: var(--text-primary); line-height: 1.4; flex: 1;">
              Question ${idx + 1}. ${escapeHtml(q.question)}
            </div>
            <div style="display: flex; align-items: center; gap: 8px;">
              <button type="button" class="mark-review-btn" id="review_btn_${q.id}" onclick="window.candidateApp.toggleReview('${q.id}', this)" title="Mark question to double check later">
                <span>⭐</span> <span>Mark for Review</span>
              </button>
              <span class="badge" style="background: var(--bg-secondary); color: var(--text-muted); border: 1px solid var(--border-subtle); font-size: 11px;">${q.points || 25} pts</span>
            </div>
          </div>
          <div>
            ${optionsHtml}
          </div>
        </div>
      `;
    }).join('');
  }

  function renderFallbackQuestions() {
    startTimer(30 * 60);
    questionIdsList = ['q1', 'q2'];
    renderQuestionPalette(questionIdsList);

    dynamicQuestionsContainer.innerHTML = `
      <div class="question-card" id="card_q1">
        <div style="display: flex; justify-content: space-between; align-items: flex-start; margin-bottom: 14px; gap: 12px; flex-wrap: wrap;">
          <div style="font-weight: 800; font-size: 16px; color: var(--text-primary); line-height: 1.4; flex: 1;">
            Question 1. What is the worst-case time complexity of QuickSort when an unbalanced pivot selection is utilized?
          </div>
          <div style="display: flex; align-items: center; gap: 8px;">
            <button type="button" class="mark-review-btn" id="review_btn_q1" onclick="window.candidateApp.toggleReview('q1', this)">
              <span>⭐</span> <span>Mark for Review</span>
            </button>
            <span class="badge" style="background: var(--bg-secondary); color: var(--text-muted); border: 1px solid var(--border-subtle); font-size: 11px;">50 pts</span>
          </div>
        </div>
        <label class="option-item" onclick="window.candidateApp.selectAnswer('q1', 'A', this)"><input type="radio" name="q1" value="A"><span>A) O(1)</span></label>
        <label class="option-item" onclick="window.candidateApp.selectAnswer('q1', 'B', this)"><input type="radio" name="q1" value="B"><span>B) O(n log n)</span></label>
        <label class="option-item" onclick="window.candidateApp.selectAnswer('q1', 'C', this)"><input type="radio" name="q1" value="C"><span>C) O(n²)</span></label>
        <label class="option-item" onclick="window.candidateApp.selectAnswer('q1', 'D', this)"><input type="radio" name="q1" value="D"><span>D) O(2ⁿ)</span></label>
      </div>
      <div class="question-card" id="card_q2">
        <div style="display: flex; justify-content: space-between; align-items: flex-start; margin-bottom: 14px; gap: 12px; flex-wrap: wrap;">
          <div style="font-weight: 800; font-size: 16px; color: var(--text-primary); line-height: 1.4; flex: 1;">
            Question 2. Which HTTP request method is specified as idempotent in RFC 7231 REST protocols?
          </div>
          <div style="display: flex; align-items: center; gap: 8px;">
            <button type="button" class="mark-review-btn" id="review_btn_q2" onclick="window.candidateApp.toggleReview('q2', this)">
              <span>⭐</span> <span>Mark for Review</span>
            </button>
            <span class="badge" style="background: var(--bg-secondary); color: var(--text-muted); border: 1px solid var(--border-subtle); font-size: 11px;">50 pts</span>
          </div>
        </div>
        <label class="option-item" onclick="window.candidateApp.selectAnswer('q2', 'A', this)"><input type="radio" name="q2" value="A"><span>A) POST</span></label>
        <label class="option-item" onclick="window.candidateApp.selectAnswer('q2', 'B', this)"><input type="radio" name="q2" value="B"><span>B) PUT</span></label>
        <label class="option-item" onclick="window.candidateApp.selectAnswer('q2', 'C', this)"><input type="radio" name="q2" value="C"><span>C) PATCH</span></label>
      </div>
    `;
    updateProgressAndPalette();
  }

  // QUESTION NAVIGATOR PALETTE LOGIC
  function renderQuestionPalette(qIds) {
    if (!questionPaletteGrid) return;
    questionPaletteGrid.innerHTML = qIds.map((qId, idx) => `
      <button type="button" class="palette-btn" id="palette_btn_${qId}" onclick="window.candidateApp.jumpToQuestion('${qId}', ${idx + 1})" title="Jump to Question ${idx + 1}">
        <span>${idx + 1}</span>
      </button>
    `).join('');
  }

  function jumpToQuestion(qId, num) {
    const card = document.getElementById(`card_${qId}`);
    if (card) {
      card.scrollIntoView({ behavior: 'smooth', block: 'center' });
      card.classList.remove('highlight-pulse');
      void card.offsetWidth; // Trigger reflow for re-animation
      card.classList.add('highlight-pulse');
    }

    // Highlight current button
    document.querySelectorAll('.palette-btn').forEach(b => b.classList.remove('current'));
    const btn = document.getElementById(`palette_btn_${qId}`);
    if (btn) btn.classList.add('current');
  }

  function toggleReview(qId, btnElem) {
    if (markedQuestions.has(qId)) {
      markedQuestions.delete(qId);
      if (btnElem) {
        btnElem.classList.remove('active');
        btnElem.innerHTML = `<span>⭐</span> <span>Mark for Review</span>`;
      }
    } else {
      markedQuestions.add(qId);
      if (btnElem) {
        btnElem.classList.add('active');
        btnElem.innerHTML = `<span>★</span> <span>Marked for Review</span>`;
      }
    }
    updateProgressAndPalette();
  }

  function selectAnswer(qId, key, labelElem) {
    userAnswers[qId] = key;
    const parentCard = labelElem.closest('.question-card');
    if (parentCard) {
      parentCard.querySelectorAll('.option-item').forEach(l => l.classList.remove('selected'));
      labelElem.classList.add('selected');
      const radio = labelElem.querySelector('input[type="radio"]');
      if (radio) radio.checked = true;
    }
    updateProgressAndPalette();
  }

  function handleCodeInput(qId, val) {
    userAnswers[qId] = val;
    updateProgressAndPalette();
  }

  function handleCodeKey(e, textarea) {
    if (e.key === 'Tab') {
      e.preventDefault();
      const start = textarea.selectionStart;
      const end = textarea.selectionEnd;
      textarea.value = textarea.value.substring(0, start) + "    " + textarea.value.substring(end);
      textarea.selectionStart = textarea.selectionEnd = start + 4;
      const qId = textarea.id.replace('code_', '');
      handleCodeInput(qId, textarea.value);
    }
  }

  async function runSampleCode(qId) {
    const code = userAnswers[qId] || '';
    const qObj = loadedExam && loadedExam.questions ? loadedExam.questions.find(q => q.id === qId) : null;
    const testCases = qObj ? (qObj.test_cases || []) : [];

    const runBtn = document.getElementById(`btn_run_${qId}`);
    const consoleBox = document.getElementById(`console_${qId}`);
    const statusEl = document.getElementById(`console_status_${qId}`);
    const gridEl = document.getElementById(`test_grid_${qId}`);
    const errEl = document.getElementById(`console_error_${qId}`);

    if (consoleBox) consoleBox.classList.add('visible');
    if (runBtn) {
      runBtn.disabled = true;
      runBtn.innerHTML = `<span>⏳</span> <span>Executing Sandbox...</span>`;
    }
    if (statusEl) statusEl.innerHTML = `<span style="color: var(--accent-indigo);">Running...</span>`;
    if (errEl) errEl.textContent = '';
    if (gridEl) gridEl.innerHTML = '';

    try {
      const res = await fetch('/api/v1/coding/run', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          code: code,
          language: 'python',
          test_cases: testCases
        })
      });

      const data = await res.json();
      if (!res.ok) {
        throw new Error(data.detail || 'Execution failed');
      }

      if (data.status === 'security_violation') {
        if (statusEl) statusEl.innerHTML = `<span class="badge badge-flagged">SECURITY VIOLATION</span>`;
        if (errEl) errEl.textContent = `⚠️ ${data.error_message}`;
        reportClientEvent('shortcut_attempt', `Sandbox Security Violation: ${data.error_message}`);
      } else if (data.status === 'timeout') {
        if (statusEl) statusEl.innerHTML = `<span class="badge badge-flagged">TIME LIMIT EXCEEDED</span>`;
        if (errEl) errEl.textContent = `⏱️ ${data.error_message}`;
      } else if (data.status === 'error') {
        if (statusEl) statusEl.innerHTML = `<span class="badge badge-flagged">RUNTIME ERROR</span>`;
        if (errEl) errEl.textContent = data.error_message;
      } else {
        const passPercent = data.percentage || 0;
        const badgeClass = passPercent === 100 ? 'badge-clean' : 'badge-flagged';
        if (statusEl) {
          statusEl.innerHTML = `<span class="badge ${badgeClass}">${data.passed_tests} / ${data.total_tests} Passed (${data.total_runtime_ms} ms)</span>`;
        }

        if (gridEl && data.results) {
          gridEl.innerHTML = data.results.map(r => `
            <div class="code-test-card ${r.passed ? 'passed' : 'failed'}">
              <div style="display: flex; justify-content: space-between; margin-bottom: 4px;">
                <strong>Test #${r.test_number}</strong>
                <span style="font-weight: 700; color: ${r.passed ? 'var(--accent-emerald)' : 'var(--accent-rose)'};">
                  ${r.passed ? '✔ PASSED' : '✖ FAILED'}
                </span>
              </div>
              <div style="color: var(--text-muted); margin-bottom: 2px;">Input: <code style="color: #cbd5e1;">${escapeHtml(r.input)}</code></div>
              <div style="color: var(--text-muted); margin-bottom: 2px;">Expected: <code style="color: #10b981;">${escapeHtml(r.expected)}</code></div>
              <div style="color: var(--text-muted);">Actual: <code style="color: ${r.passed ? '#10b981' : '#f43f5e'};">${escapeHtml(r.actual || r.error || '--')}</code></div>
            </div>
          `).join('');
        }
      }
    } catch (err) {
      if (errEl) errEl.textContent = `Error: ${err.message}`;
    } finally {
      if (runBtn) {
        runBtn.disabled = false;
        runBtn.innerHTML = `<span>▶</span> <span>Run Sample Tests</span>`;
      }
    }
  }

  function updateProgressAndPalette() {
    const totalQ = questionIdsList.length || (loadedExam ? (loadedExam.questions || []).length : 2);
    const answeredCount = Object.keys(userAnswers).length;
    const reviewCount = markedQuestions.size;
    const remainingCount = Math.max(0, totalQ - answeredCount);

    if (progressLabel) {
      progressLabel.textContent = `${answeredCount} / ${totalQ} Answered`;
    }
    if (paletteAnsweredCount) paletteAnsweredCount.textContent = `${answeredCount} Answered`;
    if (paletteReviewCount) paletteReviewCount.textContent = `${reviewCount} For Review`;
    if (paletteRemainingCount) paletteRemainingCount.textContent = `${remainingCount} Remaining`;

    // Update palette button classes
    questionIdsList.forEach(qId => {
      const btn = document.getElementById(`palette_btn_${qId}`);
      if (btn) {
        btn.classList.toggle('answered', Boolean(userAnswers[qId]));
        btn.classList.toggle('review', markedQuestions.has(qId));
      }
    });
  }

  // TIMER COUNTDOWN WITH DYNAMIC URGENCY AESTHETICS
  function startTimer(seconds) {
    if (timerInterval) clearInterval(timerInterval);
    timerSeconds = seconds;
    updateTimerText();

    timerInterval = setInterval(() => {
      timerSeconds--;
      updateTimerText();
      if (timerSeconds <= 0) {
        clearInterval(timerInterval);
        alert('Assessment time has expired! Automatically submitting answers.');
        submitExam();
      }
    }, 1000);
  }

  function updateTimerText() {
    const mins = Math.floor(timerSeconds / 60);
    const secs = timerSeconds % 60;
    if (timerDisplay) {
      timerDisplay.textContent = `${mins.toString().padStart(2, '0')}:${secs.toString().padStart(2, '0')}`;
      if (timerSeconds <= 120) {
        timerDisplay.className = 'timer-pill urgent-danger';
      } else if (timerSeconds <= 300) {
        timerDisplay.className = 'timer-pill urgent-warning';
      } else {
        timerDisplay.className = 'timer-pill';
      }
    }
  }

  // SUBMIT EXAM WITH CONFIRMATION MODAL
  submitExamBtn?.addEventListener('click', () => {
    const totalQ = questionIdsList.length || 2;
    const answeredCount = Object.keys(userAnswers).length;
    const reviewCount = markedQuestions.size;
    const remainingCount = Math.max(0, totalQ - answeredCount);

    if (confirmAnsweredCount) confirmAnsweredCount.textContent = answeredCount;
    if (confirmReviewCount) confirmReviewCount.textContent = reviewCount;
    if (confirmRemainingCount) confirmRemainingCount.textContent = remainingCount;

    if (confirmWarningAlert) {
      confirmWarningAlert.style.display = remainingCount > 0 ? 'block' : 'none';
    }

    if (submitConfirmModal) {
      submitConfirmModal.classList.add('active');
    } else {
      submitExam();
    }
  });

  confirmFinalSubmitBtn?.addEventListener('click', () => {
    if (submitConfirmModal) submitConfirmModal.classList.remove('active');
    submitExam();
  });

  async function submitExam() {
    if (timerInterval) clearInterval(timerInterval);
    submitExamBtn.disabled = true;
    submitExamBtn.textContent = 'Submitting Assessment...';

    try {
      const res = await fetch(`/api/session/${sessionId}/submit`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ answers: userAnswers, exam_code: examCode })
      });

      if (!res.ok) {
        alert('Failed to submit exam. Please try again.');
        submitExamBtn.disabled = false;
        return;
      }

      const result = await res.json();
      showResultModal(result);

      // Stop media tracks
      if (webcamVideo && webcamVideo.srcObject) {
        webcamVideo.srcObject.getTracks().forEach(t => t.stop());
      }
      if (screenStream) {
        screenStream.getTracks().forEach(t => t.stop());
      }
      if (socket) socket.close();

    } catch (err) {
      alert('Network Error during submission: ' + err.message);
      submitExamBtn.disabled = false;
    }
  }

  function showResultModal(result) {
    const pct = result.percentage || 0;
    const passed = result.passed;
    const isCheated = result.cheating_status === 'cheated';

    resultScoreVal.textContent = `${result.score} / ${result.max_score}`;
    resultPercentageVal.textContent = `(${pct.toFixed(1)}% - ${passed ? 'PASSED' : 'NOT PASSED'})`;

    if (isCheated) {
      resultStatusIcon.textContent = '⚠️';
      resultStatusIcon.style.background = '#fef2f2';
      resultTitle.textContent = 'Exam Submitted - Integrity Alert Flagged';
      resultSub.textContent = 'Your exam was completed, but proctoring violations were flagged during the session.';
      resultCheatingBadge.className = 'badge badge-flagged';
      resultCheatingBadge.textContent = 'FLAGGED FOR CHEATING';
    } else {
      resultStatusIcon.textContent = '🎉';
      resultStatusIcon.style.background = '#ecfdf5';
      resultTitle.textContent = 'Assessment Completed Successfully!';
      resultSub.textContent = 'Congratulations! Your exam answers and proctoring telemetry have been certified.';
      resultCheatingBadge.className = 'badge badge-clean';
      resultCheatingBadge.textContent = 'CLEAN INTEGRITY VERDICT';
    }

    resultViolationsSummary.textContent = `${result.violation_count || 0} Infractions Logged`;
    resultViewReportBtn.href = `/api/sessions/${sessionId}/report?format=html&token=bETU@1310`;

    examResultModal.classList.add('active');
  }

  // RISK METER VISUALIZER
  function updateRiskMeter(score) {
    currentRiskScore = score;
    riskScoreVal.textContent = `${score.toFixed(1)} / 15.0`;
    const percentage = Math.min(100, (score / 15.0) * 100);
    riskMeterBar.style.width = `${percentage}%`;

    if (score >= 15.0) {
      riskMeterBar.style.background = 'var(--accent-rose)';
      riskScoreVal.style.color = 'var(--accent-rose)';
    } else if (score >= 8.0) {
      riskMeterBar.style.background = 'var(--accent-amber)';
      riskScoreVal.style.color = 'var(--accent-amber)';
    } else {
      riskMeterBar.style.background = 'var(--accent-emerald)';
      riskScoreVal.style.color = 'var(--accent-emerald)';
    }
  }

  // WEBCAM SETUP (PURE VIDEO ONLY - AUDIO DISABLED)
  async function initWebcam() {
    try {
      const preferredCam = localStorage.getItem('proctorlite_camera_id');

      let devices = [];
      try {
        devices = await navigator.mediaDevices.enumerateDevices();
      } catch (e) { }

      let videoInputs = devices.filter(d => d.kind === 'videoinput');
      const prioritized = [...videoInputs].sort((a, b) => {
        const aIsIR = (a.label || '').toLowerCase().includes('ir');
        const bIsIR = (b.label || '').toLowerCase().includes('ir');
        if (aIsIR && !bIsIR) return 1;
        if (!aIsIR && bIsIR) return -1;
        return 0;
      });

      const targets = [];
      if (preferredCam) targets.push(preferredCam);
      for (const d of prioritized) {
        if (d.deviceId && !targets.includes(d.deviceId)) targets.push(d.deviceId);
      }
      if (targets.length === 0) targets.push(null);

      let stream = null;
      let lastErr = null;

      for (const targetId of targets) {
        const videoConstraints = targetId
          ? { deviceId: { exact: targetId }, width: { ideal: 640 }, height: { ideal: 480 }, frameRate: { max: 15 } }
          : { width: { ideal: 640 }, height: { ideal: 480 }, frameRate: { max: 15 } };

        try {
          stream = await navigator.mediaDevices.getUserMedia({
            video: videoConstraints,
            audio: false
          });
          if (targetId) localStorage.setItem('proctorlite_camera_id', targetId);
          break;
        } catch (e) {
          lastErr = e;
        }
      }

      if (!stream) {
        stream = await navigator.mediaDevices.getUserMedia({ video: true, audio: false });
      }

      webcamVideo.srcObject = stream;

    } catch (err) {
      let msg = 'Camera error: ' + err.message;
      if (err.message.includes('Could not start video source') || err.name === 'NotReadableError') {
        msg += '\n\n💡 Please switch your camera from "ACER IR" to "ACER FHD User Facing" in browser settings or ensure your physical camera shutter is open.';
      }
      alert(msg);
    }
  }

  // SCREEN CAPTURE INITIALIZATION (FOR TAB SWITCH PROCTORING)
  async function initScreenCapture() {
    isScreenSharingPromptActive = true;
    try {
      screenStream = await navigator.mediaDevices.getDisplayMedia({
        video: { cursor: 'always' },
        audio: false
      });
      screenVideoElem = document.createElement('video');
      screenVideoElem.srcObject = screenStream;
      screenVideoElem.autoplay = true;
      screenVideoElem.playsInline = true;
      screenVideoElem.muted = true;
      await screenVideoElem.play();
    } catch (e) {
      console.warn('Screen share cancelled or not granted:', e);
      // Screen share dismissed - will fallback to viewport snapshot
    } finally {
      // 4-second grace period after closing the screen picker before tab enforcement begins
      setTimeout(() => {
        isScreenSharingPromptActive = false;
      }, 4000);
    }
  }

  // SCREENSHOT CAPTURE ENGINE
  function captureActiveScreenshot() {
    try {
      // 1. If screen stream is active, capture from candidate's shared display/tab
      if (screenVideoElem && screenVideoElem.videoWidth) {
        screenCanvas.width = screenVideoElem.videoWidth;
        screenCanvas.height = screenVideoElem.videoHeight;
        screenCtx.drawImage(screenVideoElem, 0, 0, screenCanvas.width, screenCanvas.height);
        return screenCanvas.toDataURL('image/jpeg', 0.80);
      }

      // 2. Fallback: Composite snapshot of webcam + exam canvas
      screenCanvas.width = 800;
      screenCanvas.height = 600;
      screenCtx.fillStyle = '#f8fafc';
      screenCtx.fillRect(0, 0, 800, 600);

      screenCtx.fillStyle = '#0f172a';
      screenCtx.font = 'bold 20px sans-serif';
      screenCtx.fillText('ProctorLite Tab-Switch Capture', 30, 40);

      screenCtx.font = '14px sans-serif';
      screenCtx.fillText(`Candidate: ${candidateName} | Exam: ${examCode}`, 30, 70);
      screenCtx.fillText(`Timestamp: ${new Date().toISOString()}`, 30, 95);
      screenCtx.fillText('Status: Candidate switched browser tabs / blurred window.', 30, 120);

      if (webcamVideo && webcamVideo.videoWidth) {
        screenCtx.drawImage(webcamVideo, 30, 150, 400, 300);
      }

      return screenCanvas.toDataURL('image/jpeg', 0.80);
    } catch (e) {
      return null;
    }
  }

  // REPORT CLIENT EVENT WITH SCREENSHOT
  async function reportClientEvent(eventType, detail, screenshotB64 = null) {
    try {
      const payload = {
        event_type: eventType,
        detail: detail,
        frame_b64: screenshotB64
      };

      const res = await fetch(`/api/session/${sessionId}/event`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload)
      });

      if (res.ok) {
        const data = await res.json();
        showWarning(`Security Alert: ${eventType.replace('_', ' ').toUpperCase()}`, detail);
        if (data.risk_score !== undefined) {
          updateRiskMeter(data.risk_score);
        }
      }
    } catch (err) {
      console.error('Failed to report event:', err);
    }
  }

  function showWarning(title, msg) {
    warningCount++;
    if (violationCountElem) violationCountElem.textContent = warningCount;
    if (warningTitle) warningTitle.textContent = title;
    if (warningMessage) warningMessage.textContent = msg;
    if (warningBanner) warningBanner.style.display = 'flex';
  }

  function showProctorMessageModal(message) {
    if (proctorMessageText) {
      proctorMessageText.textContent = message;
    }
    if (proctorMessageModal) {
      proctorMessageModal.classList.add('active');
    }
  }

  ackProctorMessageBtn?.addEventListener('click', () => {
    if (proctorMessageModal) {
      proctorMessageModal.classList.remove('active');
    }
  });

  function handleExamTerminated(reason) {
    if (timerInterval) clearInterval(timerInterval);
    if (frameInterval) clearInterval(frameInterval);
    if (submitExamBtn) {
      submitExamBtn.disabled = true;
      submitExamBtn.textContent = 'Exam Terminated by Proctor';
    }
    if (webcamVideo && webcamVideo.srcObject) {
      webcamVideo.srcObject.getTracks().forEach(t => t.stop());
    }

    if (resultStatusIcon) {
      resultStatusIcon.textContent = '🚫';
      resultStatusIcon.style.background = '#fef2f2';
    }
    if (resultTitle) resultTitle.textContent = 'Exam Session Terminated';
    if (resultSub) resultSub.textContent = `Your examination was terminated by the proctor: ${reason || 'Integrity violations'}`;
    if (resultCheatingBadge) {
      resultCheatingBadge.className = 'badge badge-flagged';
      resultCheatingBadge.textContent = 'TERMINATED - CHEATING FLAGGED';
    }
    if (examResultModal) examResultModal.classList.add('active');
  }

  // WEBSOCKET FOR WEBCAM FRAMES & LIVE PROCTORING
  function connectWebSocket() {
    const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
    const wsUrl = `${protocol}//${window.location.host}/ws/exam/${sessionId}`;

    socket = new WebSocket(wsUrl);

    socket.onopen = () => {
      if (wsStatusElem) {
        wsStatusElem.textContent = 'Connected';
        wsStatusElem.style.color = 'var(--accent-emerald)';
      }
      if (frameInterval) clearInterval(frameInterval);
      sendWebcamFrame();
      frameInterval = setInterval(sendWebcamFrame, 1000);
    };

    socket.onmessage = (event) => {
      try {
        const msg = JSON.parse(event.data);
        if (msg.type === 'WARNING') {
          showWarning(`Proctor Warning: ${msg.event_type.toUpperCase()}`, msg.detail);
          if (msg.risk_score !== undefined) {
            updateRiskMeter(msg.risk_score);
          }
        } else if (msg.type === 'PROCTOR_MESSAGE') {
          showProctorMessageModal(msg.message || 'Please maintain integrity during your exam.');
        } else if (msg.type === 'EXAM_TERMINATED') {
          handleExamTerminated(msg.reason);
        }
      } catch (e) { }
    };

    socket.onclose = () => {
      if (wsStatusElem) {
        wsStatusElem.textContent = 'Reconnecting...';
        wsStatusElem.style.color = 'var(--accent-amber)';
      }
      if (frameInterval) clearInterval(frameInterval);
      setTimeout(connectWebSocket, 4000);
    };
  }

  function sendWebcamFrame() {
    if (!socket || socket.readyState !== WebSocket.OPEN) return;
    if (!webcamVideo.videoWidth) return;

    canvasCtx.drawImage(webcamVideo, 0, 0, 640, 480);
    const base64Jpeg = captureCanvas.toDataURL('image/jpeg', 0.70);
    socket.send(JSON.stringify({
      frame: base64Jpeg
    }));
  }

  // SECURITY TRAPS

  // 1. Strict Tab Switch Enforcer (Warnings 1-9, 10th = End Exam)
  function handleTabSwitchViolation(source = 'tab_switch') {
    // 1. Do not count strikes while screen-share permission dialog is active or in grace period
    if (isScreenSharingPromptActive) return;

    // 2. Exam startup grace period (first 8 seconds to allow entering fullscreen and loading)
    if (Date.now() - examSessionStartTime < 8000) return;

    // 3. Only count actual tab switch / window minimization (document must be hidden)
    if (!document.hidden && source !== 'fullscreen_exit') return;

    const now = Date.now();
    if (now - lastTabSwitchTime < 2000) return; // Debounce duplicate triggers
    lastTabSwitchTime = now;

    tabSwitchViolations++;
    const screenshot = captureActiveScreenshot();
    reportClientEvent('tab_switch', `Tab Switch #${tabSwitchViolations} of ${MAX_TAB_SWITCHES} (${source}): Candidate navigated away from active assessment.`, screenshot);

    if (tabSwitchViolations < MAX_TAB_SWITCHES) {
      // Update dynamic counter in warning modal (strikes 1-6)
      const countEl = document.getElementById('tabSwitchCountDisplay');
      const remEl = document.getElementById('tabRemainingDisplay');
      if (countEl) countEl.textContent = tabSwitchViolations;
      if (remEl) remEl.textContent = MAX_TAB_SWITCHES - tabSwitchViolations;

      const modal = document.getElementById('tabSwitchWarningModal');
      if (modal) modal.classList.add('active');
    } else {
      // 7th strike: Terminate exam immediately!
      terminateExamDueToTabSwitch();
    }
  }

  function terminateExamDueToTabSwitch() {
    const warnModal = document.getElementById('tabSwitchWarningModal');
    if (warnModal) warnModal.classList.remove('active');

    if (timerInterval) clearInterval(timerInterval);
    if (frameInterval) clearInterval(frameInterval);
    if (webcamVideo && webcamVideo.srcObject) {
      webcamVideo.srcObject.getTracks().forEach(t => t.stop());
    }

    try {
      if (socket && socket.readyState === WebSocket.OPEN) {
        socket.send(JSON.stringify({
          type: 'CLIENT_EVENT',
          event_type: 'tab_switch_terminated',
          detail: `Exam automatically terminated: Exceeded tab switch limit (${MAX_TAB_SWITCHES} violations).`,
          screenshot: captureActiveScreenshot()
        }));
      }
      fetch(`/api/session/${sessionId}/end`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' }
      });
    } catch (e) { }

    handleExamTerminated(`Repeated tab switching detected (Exceeded limit of ${MAX_TAB_SWITCHES} tab switches). Your exam has been automatically terminated.`);
  }

  document.getElementById('ackTabWarningBtn')?.addEventListener('click', () => {
    document.getElementById('tabSwitchWarningModal')?.classList.remove('active');
    requestFullscreen();
  });

  document.addEventListener('visibilitychange', () => {
    if (document.hidden) {
      handleTabSwitchViolation('visibilitychange');
    }
  });

  // Passive window blur monitor: only flags if document was also hidden, never during permission dialogs
  window.addEventListener('blur', () => {
    if (document.hidden) {
      handleTabSwitchViolation('tab_switch');
    }
  });

  // 2. Multi-Display / Secondary Device Detection
  function checkMultiDisplaySetup() {
    if (window.screen && window.screen.isExtended) {
      reportClientEvent('secondary_device_detected', 'Multiple monitors / extended dual display detected.', captureActiveScreenshot());
    }
  }
  checkMultiDisplaySetup();

  // 3. Peripheral / Device Change Detection
  if (navigator.mediaDevices && navigator.mediaDevices.ondevicechange !== undefined) {
    navigator.mediaDevices.ondevicechange = () => {
      reportClientEvent('secondary_device_detected', 'External hardware device or secondary capture peripheral plugged in.');
    };
  }

  // 4. Hotkeys & Copy/Paste Traps
  document.addEventListener('copy', (e) => {
    e.preventDefault();
    reportClientEvent('copy_paste', 'Clipboard copy operation blocked.');
  });
  document.addEventListener('paste', (e) => {
    e.preventDefault();
    reportClientEvent('copy_paste', 'Clipboard paste operation blocked.');
  });
  document.addEventListener('contextmenu', (e) => {
    e.preventDefault();
    reportClientEvent('right_click', 'Context menu / right-click blocked.');
  });

  document.addEventListener('keydown', (e) => {
    if ((e.altKey && e.key === 'Tab') || (e.ctrlKey && e.shiftKey) || e.key === 'F12') {
      e.preventDefault();
      reportClientEvent('shortcut_attempt', `Restricted hotkey blocked: ${e.key}`);
    }
  });

  // FULLSCREEN CHANGE SUSPENSION ENFORCEMENT
  document.addEventListener('fullscreenchange', () => {
    const enforceModal = document.getElementById('fullscreenEnforceModal');
    if (!document.fullscreenElement) {
      if (enforceModal) enforceModal.classList.add('active');
      reportClientEvent('fullscreen_exit', 'Candidate exited full-screen proctoring mode.');
    } else {
      if (enforceModal) enforceModal.classList.remove('active');
    }
  });

  document.getElementById('resumeFullscreenBtn')?.addEventListener('click', () => {
    requestFullscreen();
    document.getElementById('fullscreenEnforceModal')?.classList.remove('active');
  });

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

  // EXPORT TO WINDOW FOR ONCLICK HANDLERS
  window.candidateApp = {
    selectAnswer,
    toggleReview,
    jumpToQuestion,
    handleCodeInput,
    handleCodeKey,
    runSampleCode
  };

  // INITIALIZATION: Automatic Fullscreen & Camera Setup
  function startCandidateSession() {
    requestFullscreen();
    // Re-request fullscreen on first user click if browser policy required user gesture
    document.addEventListener('click', () => {
      if (!document.fullscreenElement) requestFullscreen();
    }, { once: true });

    setTimeout(() => {
      if (!document.fullscreenElement) {
        const enforceModal = document.getElementById('fullscreenEnforceModal');
        if (enforceModal) enforceModal.classList.add('active');
      }
    }, 500);

    loadExamData();
    initWebcam();
    initScreenCapture();
    connectWebSocket();
  }

  startCandidateSession();
})();
