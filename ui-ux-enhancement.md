# 🎨 ProctorLite UI/UX Enhancement Plan

**Aesthetic Target:** Sleek Dark SaaS & Glassmorphism (Deep slate `#0b0f19`, subtle borders, glowing accent status indicators, glass cards, smooth theme toggle).

---

## 🎯 Target Enhancements Breakdown

### 1. Unified Design System & Styling (`style.css` & `theme.js`)
- [ ] Set dark mode as default premium aesthetic while preserving pristine light mode via CSS variables (`[data-theme="dark"]` and `[data-theme="light"]`).
- [ ] Upgrade glassmorphism variables: subtle backdrop blur, refined borders (`rgba(255,255,255,0.08)` / `var(--border-subtle)`), glowing badges, and modern status indicators.
- [ ] Add classes for Question Navigation Palette, Question review status pills, and System Checklist badges.
- [ ] Eliminate hardcoded `#ffffff` and `#0f172a` inline styles across all pages so themes never clash.
- [ ] Enhance micro-animations: pulse dots, timer warning transitions (green -> amber -> pulse red under 5 mins), audio frequency visualization, and smooth hover lifts.

### 2. Candidate Onboarding & Verification Portal (`index.html`)
- [ ] Interactive System Readiness Checklist:
  - Step 1: Camera Preview & Face Alignment Guide (Green checkmark upon verification).
  - Step 2: Microphone & Live Audio Bar Visualizer (Green checkmark when mic detects signal).
  - Step 3: Screen Share Permission Authorization (Green checkmark when stream captured).
  - Step 4: Academic Integrity Acknowledgment.
- [ ] Polished student identification inputs with demo credentials auto-fill chips.
- [ ] Clear disabled/active button states with animated feedback.

### 3. Active Proctored Assessment Room (`exam.html` & `app.js`)
- [ ] **Interactive Question Navigator Palette**:
  - Grid showing Question numbers (1, 2, 3...).
  - State indicators: Answered (filled indigo/emerald), Unanswered (subtle border), Marked for Review (amber flag/star).
  - "Mark for Review" button on each question card.
  - Instant jump-to-question smooth scrolling.
  - Answered / Marked / Remaining counter pill.
- [ ] **Enhanced Proctor Telemetry Sidecar**:
  - Live webcam HUD with glowing face-tracking alignment reticle.
  - Active audio decibel equalizer bar.
  - Risk meter with smooth gradient transition.
  - Fullscreen enforcement modal and warning toast animations.
- [ ] **Assessment Submission Modal**:
  - Pre-submission summary dialog (shows answered count, flagged count, unanswered count) with confirmation before finalize.
  - Certified result card with score breakdown, pass/fail badge, and report download buttons.

### 4. Student Records & Integrity Dashboard (`student_dashboard.html` & `student_dashboard.js`)
- [ ] Modern stats grid (Average score, Clean sessions, Flagged attempts).
- [ ] Filterable Exam History & Scheduled Exams tabs with sleek badges.
- [ ] Interactive Violation Details Modal with timestamped telemetry audit trail.
- [ ] Report viewing (HTML/PDF) integration.

### 5. Admin Control Center (`admin.html` & `admin.js`)
- [ ] Dark slate sidebar with glowing active indicators.
- [ ] Real-time candidate cards with live telemetry indicators and quick proctor actions.
- [ ] Evidence screenshot inspector with zoom and full details.
- [ ] Exam & Quiz creator with instant question builder.
- [ ] Seamless theme synchronization and responsive layout.

---

## 🧪 Verification & Functionality Assurance
- [ ] Run full automated pytest test suite to ensure zero regression in backend APIs and models.
- [ ] Validate theme toggle across all pages (`index.html`, `exam.html`, `student_dashboard.html`, `admin.html`).
- [ ] Validate question navigator palette interactions, selection tracking, and final submission.
