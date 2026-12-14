let _isSchoolSwitchBusy = false;
import { apiRequest, generatePins, togglePins, fetchPinSlips } from "./api.js";
import {
  clearSession,
  loadSession,
  loginStaff,
  loginStudentParent,
  updateSessionSchool,
} from "./auth.js";

const DEFAULT_SCHOOL_NAME = "Katheer School Portal";

const state = {
  session: null,
  activeTab: "overview",
  school: null,
  ownerSchools: [],
  classes: [],
  subjects: [],
  students: [],
  staff: [],
  gateLogs: [],
  classroomLogs: [],
  timetable: [],
  scheme: [],
  lessonNotes: [],
  cbtTests: [],
  cbtResults: [],
  reportCardLocks: [],
  bursar: null,
  discipline: [],
  notices: [],
  auditLogs: [],
  latestCsvRows: null,
  latestCsvFilename: "report-card.csv",
  cbtTimerInterval: null,
};

function isSuperAdminSession() {
  const role = (state.session?.user?.role || "").toLowerCase();
  return Boolean(state.session?.user?.is_super_admin || role === "super_admin");
}

function isSchoolAdminSession() {
  return state.session?.mode === "staff" && state.session?.user?.role === "admin" && !isSuperAdminSession();
}

function getActiveSchoolId() {
  return (
    state.school?.id ||
    state.session?.school?.id ||
    state.session?.school_id ||
    state.session?.user?.school_id ||
    null
  );
}

// --- Toast & Modal Helpers ---
function showToast(message, type = "success") {
  const stack = document.getElementById("toast-stack");
  if (!stack) return;
  const el = document.createElement("div");
  el.className = `toast ${type}`;
  el.textContent = message;
  stack.appendChild(el);
  setTimeout(() => {
    el.remove();
  }, 3400);
}

function openModal({ title, html, csvRows = null, csvFilename = "export.csv" }) {
  document.getElementById("modal-title").textContent = title;
  document.getElementById("modal-body").innerHTML = html;
  state.latestCsvRows = csvRows;
  state.latestCsvFilename = csvFilename;

  const csvBtn = document.getElementById("modal-csv-btn");
  if (csvRows && csvRows.length > 0) {
    csvBtn.classList.remove("hidden");
  } else {
    csvBtn.classList.add("hidden");
  }
  document.getElementById("modal-backdrop").classList.remove("hidden");
}

function closeModal() {
  document.getElementById("modal-backdrop").classList.add("hidden");
  document.getElementById("modal-body").innerHTML = "";
  state.latestCsvRows = null;
}

function exportCsv(rows, filename) {
  if (!rows || !rows.length) return;
  const escapeCell = (v) => `"${String(v ?? "").replace(/"/g, '""')}"`;
  const csvContent = rows.map((r) => r.map(escapeCell).join(",")).join("\n");
  const blob = new Blob([csvContent], { type: "text/csv;charset=utf-8;" });
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  link.click();
  URL.revokeObjectURL(url);
}

function readImageAsDataUrl(fileInput) {
  return new Promise((resolve, reject) => {
    const file = fileInput?.files?.[0];
    if (!file) return resolve(null);
    const reader = new FileReader();
    reader.onload = () => resolve(reader.result);
    reader.onerror = () => reject(new Error("Could not read selected image."));
    reader.readAsDataURL(file);
  });
}

function animateCounters() {
  document.querySelectorAll("[data-counter]").forEach((el) => {
    const target = Number(el.getAttribute("data-counter") || 0);
    const prefix = el.getAttribute("data-prefix") || "";
    const suffix = el.getAttribute("data-suffix") || "";
    if (!Number.isFinite(target)) return;

    const duration = 550;
    const start = performance.now();
    const step = (now) => {
      const progress = Math.min(1, (now - start) / duration);
      const eased = 1 - Math.pow(1 - progress, 3);
      const current = Math.round(target * eased);
      el.textContent = `${prefix}${current.toLocaleString()}${suffix}`;
      if (progress < 1) requestAnimationFrame(step);
    };
    requestAnimationFrame(step);
  });
}

function formatSchoolPrice(school = {}) {
  return school.billing_currency === "NGN"
    ? `₦${Number(school.annual_price_ngn || 300000).toLocaleString()}/yr`
    : `$${Number(school.annual_price_usd || 300).toLocaleString()}/yr`;
}

function formatSubscriptionDate(school = {}) {
  if (!school.license_expires_at) return "Not set";
  const dt = new Date(school.license_expires_at);
  if (Number.isNaN(dt.getTime())) return String(school.license_expires_at);
  return dt.toLocaleDateString();
}

function getDaysRemaining(school = {}) {
  if (typeof school.days_remaining === "number") return school.days_remaining;
  if (!school.license_expires_at) return null;
  const exp = new Date(school.license_expires_at);
  if (Number.isNaN(exp.getTime())) return null;
  return Math.ceil((exp.getTime() - Date.now()) / (1000 * 60 * 60 * 24));
}

// --- Auth & Chrome ---
async function hydratePublicSchool(code = "AMANAH") {
  if (_isSchoolSwitchBusy) return;
  _isSchoolSwitchBusy = true;
  setTimeout(() => { _isSchoolSwitchBusy = false; }, 250);
  const cleanCode = (code || "").trim();
  if (!cleanCode) return;
  try {
    const info = await apiRequest(`/schools/public/${encodeURIComponent(cleanCode)}`, { auth: false });
    const nameEl = document.getElementById("auth-school-name");
    const mottoEl = document.getElementById("auth-school-motto");
    if (nameEl) nameEl.textContent = info.name || DEFAULT_SCHOOL_NAME;
    if (mottoEl) {
      mottoEl.textContent = info.motto || "Multi-School Academic, CBT, Bursar, VP & Operations Platform";
    }
    const logoImg = document.getElementById("auth-school-logo");
    const badge = document.getElementById("auth-logo-fallback");
    if (logoImg && badge) {
      if (info.logo_data) {
        logoImg.src = info.logo_data;
        logoImg.classList.remove("hidden");
        badge.classList.add("hidden");
      } else {
        logoImg.classList.add("hidden");
        badge.classList.remove("hidden");
      }
    }
  } catch {
    // Keep defaults if offline or school code not found yet
  }
}

function renderSubscriptionAlertBanner() {
  const banner = document.getElementById("subscription-alert-banner");
  if (!banner) return;

  const school = state.school || state.session?.school || {};
  const isOwner = isSuperAdminSession();

  if (!isSchoolAdminSession() || isOwner) {
    banner.classList.add("hidden");
    banner.innerHTML = "";
    return;
  }

  const status = (school.license_status || "ACTIVE").toUpperCase();
  const daysLeft = getDaysRemaining(school);
  const isExpired = status === "EXPIRED" || (daysLeft !== null && daysLeft <= 0);
  const isExpiringSoon =
    Boolean(school.show_expiry_warning) ||
    status === "EXPIRING_SOON" ||
    (daysLeft !== null && daysLeft > 0 && daysLeft <= 30);

  if (!isExpired && !isExpiringSoon) {
    banner.classList.add("hidden");
    banner.innerHTML = "";
    return;
  }

  const priceLabel = formatSchoolPrice(school);
  const expiryLabel = formatSubscriptionDate(school);
  const heading = isExpired
    ? `Subscription Notice: License Expired (${expiryLabel})`
    : `Subscription Notice: Expiring Soon (${daysLeft} day${daysLeft === 1 ? "" : "s"} left — ${expiryLabel})`;
  const detail = `Status: ${status} · Subscription Date: ${expiryLabel} · Amount: ${priceLabel}. Subscription edits and renewals are managed by Super Admin.`;

  banner.className = `subscription-banner ${isExpired ? "expired" : ""}`;
  banner.innerHTML = `
    <div class="subscription-banner-copy">
      <strong>${heading}</strong>
      <p>${detail}</p>
    </div>
    <div class="subscription-banner-actions">
      <button type="button" id="banner-view-notice-btn" class="btn btn-sm btn-secondary">View Subscription Notice</button>
    </div>
  `;

  document.getElementById("banner-view-notice-btn")?.addEventListener("click", async () => {
    state.activeTab = "school_sub";
    renderNav();
    await renderActiveSection();
  });
}

function updateTopbarAndSubscription() {
  const school = state.school || state.session?.school || {};
  const topName = document.getElementById("top-school-name");
  const topTerm = document.getElementById("top-term-badge");
  if (topName) topName.textContent = school.name || DEFAULT_SCHOOL_NAME;
  if (topTerm) {
    topTerm.textContent = `${school.current_session || "2026/2027"} • ${school.current_term || "First Term"}`;
  }

  const topLogo = document.getElementById("top-school-logo");
  if (typeof syncSuperSchoolSwitcher === "function") {
    syncSuperSchoolSwitcher();
  }
  if (topLogo) {
    if (school.logo_data) {
      topLogo.src = school.logo_data;
      topLogo.classList.remove("hidden");
    } else {
      topLogo.classList.add("hidden");
    }
  }

  const subPill = document.getElementById("subscription-pill");
  if (subPill) {
    const status = (school.license_status || "ACTIVE").toUpperCase();
    const daysLeft = getDaysRemaining(school);
    const priceLabel = formatSchoolPrice(school);
    const daysTag = daysLeft !== null ? ` (${Math.max(daysLeft, 0)}d)` : "";

    subPill.textContent = `${priceLabel} • ${status}${daysTag}`;
    subPill.classList.remove("warn", "expired");
    if (status === "EXPIRED" || (daysLeft !== null && daysLeft <= 0)) {
      subPill.classList.add("expired");
    } else if (school.show_expiry_warning || status === "EXPIRING_SOON" || (daysLeft !== null && daysLeft <= 30)) {
      subPill.classList.add("warn");
    }
  }

  const userNameEl = document.getElementById("current-user-name");
  const userRoleEl = document.getElementById("current-user-role");
  if (state.session?.mode === "staff") {
    if (userNameEl) userNameEl.textContent = state.session.user.full_name;
    if (userRoleEl) {
      userRoleEl.textContent = isSuperAdminSession()
        ? "SUPER ADMIN"
        : state.session.user.role;
    }
  } else if (state.session?.mode === "student_parent") {
    if (userNameEl) userNameEl.textContent = state.session.student.full_name;
    if (userRoleEl) userRoleEl.textContent = "Parent / Student";
  }

  renderSubscriptionAlertBanner();
}

function navItemsForSession() {
  if (state.session?.mode === "student_parent") {
    return [
      { id: "student_portal", label: "Report Card & CBT Exam" },
      { id: "notices", label: "School Notices" },
    ];
  }

  const role = state.session?.user?.role;
  const isOwner = isSuperAdminSession();

  const all = [
    ...(isOwner
      ? [{ id: "owner_console", label: "Super Admin Console (Schools & Subs)", roles: ["super_admin", "admin"] }]
      : []),
    { id: "overview", label: "Dashboard Overview", roles: ["super_admin", "admin", "vp", "teacher", "bursar", "parent"] },
    { id: "admin_control", label: "Admin Command & Staff/PINs", roles: ["super_admin", "admin"] },
    { id: "students", label: "Students & Lifecycle", roles: ["super_admin", "admin", "vp", "bursar", "teacher"] },
    { id: "gate_classroom", label: "Gate & Classroom Tracking", roles: ["super_admin", "admin", "vp", "teacher"] },
    { id: "timetable_notes", label: "Timetable & Lesson Notes", roles: ["super_admin", "admin", "vp", "teacher"] },
    { id: "cbt", label: "CBT Exams & Lock Control", roles: ["super_admin", "admin", "vp", "teacher"] },
    { id: "academics", label: "Scores, Domains & Report Card", roles: ["super_admin", "admin", "vp", "teacher", "parent"] },
    { id: "bursar", label: "Bursar & Fee Reminders", roles: ["super_admin", "bursar", "admin", "vp"] },
    { id: "vp_conduct", label: "VP Discipline & Audit", roles: ["super_admin", "vp", "admin"] },
    {
      id: "school_sub",
      label: isOwner ? "Schools & Subscriptions" : "Subscription Notice",
      roles: ["super_admin", "admin"],
    },
  ];
  return all.filter((item) => item.roles.includes(role));
}

function renderNav() {
  const nav = document.getElementById("nav-menu");
  if (!nav) return;
  const items = navItemsForSession();
  if (!items.some((i) => i.id === state.activeTab)) {
    state.activeTab = items[0]?.id || "overview";
  }
  nav.innerHTML = items
    .map(
      (item) =>
        `<button type="button" class="nav-item ${state.activeTab === item.id ? "active" : ""}" data-tab="${item.id}">${item.label}</button>`
    )
    .join("");

  nav.querySelectorAll(".nav-item").forEach((btn) => {
    btn.addEventListener("click", async () => {
      state.activeTab = btn.getAttribute("data-tab");
      document.getElementById("sidebar")?.classList.remove("open");
      renderNav();
      await renderActiveSection();
    });
  });
}

// --- Data Loading ---
async function loadPortalData() {
  if (state.session?.mode === "student_parent") {
    state.school = state.session.school;
    state.cbtTests = await apiRequest(
      `/cbt/tests?class_id=${state.session.student.class_id || ""}&student_view=true`
    );
    state.notices = await apiRequest("/notices");
    return;
  }

  const schools = await apiRequest("/schools");
  if (isSuperAdminSession()) {
    state.ownerSchools = schools;
    state.school =
      schools.find((item) => item.id === state.session.school?.id) ||
      schools[0] ||
      state.session.school;
  } else {
    state.school = schools[0] || state.session.school;
  }
  updateSessionSchool(state.school);

  state.classes = await apiRequest("/classes");
  state.subjects = await apiRequest("/subjects");
  state.students = await apiRequest("/students");

  const role = state.session.user.role;
  if (["admin", "vp", "bursar"].includes(role)) {
    state.staff = await apiRequest("/staff");
  }
  if (["admin", "vp", "teacher"].includes(role)) {
    try {
      const lockResp = await apiRequest("/report-cards/locks");
      state.reportCardLocks = lockResp?.locks || [];
    } catch {
      state.reportCardLocks = [];
    }
  }
  if (["admin", "vp", "teacher", "bursar"].includes(role)) {
    state.gateLogs = await apiRequest("/gate-logs");
    state.classroomLogs = await apiRequest("/classroom-logs");
  }
  if (["admin", "vp", "teacher"].includes(role)) {
    state.timetable = await apiRequest("/timetable");
    state.scheme = await apiRequest("/scheme-of-work");
    state.lessonNotes = await apiRequest("/lesson-notes");
    state.cbtTests = await apiRequest("/cbt/tests");
    try {
      const cbtResResp = await apiRequest("/cbt/results");
      state.cbtResults = cbtResResp?.results || [];
    } catch {
      state.cbtResults = [];
    }
  }
  if (["bursar", "admin", "vp"].includes(role)) {
    state.bursar = await apiRequest("/bursar/overview");
  }
  if (["vp", "admin", "teacher"].includes(role)) {
    state.discipline = await apiRequest("/discipline");
  }
  if (["admin", "vp"].includes(role)) {
    state.auditLogs = await apiRequest("/audit-logs?limit=60");
  }
  state.notices = await apiRequest("/notices");
  if (role === "super_admin" || isSuperAdminSession()) {
    state.ownerSchools = await apiRequest("/schools");
  }
}

function renderKpis() {
  const strip = document.getElementById("kpi-strip");
  if (!strip) return;
  if (state.session?.mode === "student_parent") {
    strip.innerHTML = `
      <div class="kpi-card"><small>Admission No.</small><strong>${state.session.student.admission_number}</strong></div>
      <div class="kpi-card"><small>Class</small><strong>${state.session.student.class_name || "N/A"}</strong></div>
      <div class="kpi-card"><small>Open CBT Exams</small><strong data-counter="${state.cbtTests.length}">0</strong></div>
    `;
    animateCounters();
    return;
  }

  if (isSuperAdminSession() && state.activeTab === "owner_console") {
    const totalSchools = state.ownerSchools.length;
    const activeLicenses = state.ownerSchools.filter((s) => s.license_status === "ACTIVE").length;
    const expiringSoon = state.ownerSchools.filter(
      (s) => s.show_expiry_warning || s.license_status === "EXPIRING_SOON"
    ).length;
    const totalNgnArr = state.ownerSchools.reduce(
      (sum, s) => sum + Number(s.annual_price_ngn || 0),
      0
    );

    strip.innerHTML = `
      <div class="kpi-card"><small>Provisioned Schools</small><strong data-counter="${totalSchools}">0</strong></div>
      <div class="kpi-card"><small>Active Licenses</small><strong data-counter="${activeLicenses}">0</strong></div>
      <div class="kpi-card"><small>Expiring Soon</small><strong data-counter="${expiringSoon}">0</strong></div>
      <div class="kpi-card"><small>Annual License Book (₦)</small><strong data-counter="${Math.round(totalNgnArr)}" data-prefix="₦">₦0</strong></div>
    `;
    animateCounters();
    return;
  }

  const activeStudents = state.students.filter((s) => s.lifecycle_status === "ACTIVE").length;
  const collected = state.bursar?.summary?.total_collected ?? 0;
  const cbtCount = state.cbtTests.length;
  const gateSignedIn = state.gateLogs.filter((g) => !g.sign_out_time).length;

  strip.innerHTML = `
    <div class="kpi-card"><small>Active Students</small><strong data-counter="${activeStudents}">0</strong></div>
    <div class="kpi-card"><small>Staff at Gate Today</small><strong data-counter="${gateSignedIn}">0</strong></div>
    <div class="kpi-card"><small>CBT Tests</small><strong data-counter="${cbtCount}">0</strong></div>
    <div class="kpi-card"><small>Fees Collected (₦)</small><strong data-counter="${Math.round(collected)}" data-prefix="₦">₦0</strong></div>
  `;
  animateCounters();
}

// --- Report Card Renderer (PDF/Print + CSV) ---
async function openReportCardModal(studentId) {
  const data = await apiRequest(`/report-card/${studentId}`);
  const d = data.domains || {};
  const b = data.bill || {};
  const t = data.term_summary || {};
  const st = data.student || {};
  const sc = data.school || {};

  const scoreRowsHtml = (data.scores || [])
    .map(
      (r) => `
      <tr>
        <td>${r.subject_name}</td>
        <td>${r.ca1}</td>
        <td>${r.ca2}</td>
        <td>${r.exam}</td>
        <td><strong>${r.total}</strong></td>
        <td><strong>${r.grade}</strong></td>
        <td>${r.remark}</td>
      </tr>`
    )
    .join("");

  const html = `
    <div class="report-card-sheet" id="printable-report-card">
      <div class="rc-header">
        <div class="rc-media-box">
          ${sc.logo_data ? `<img src="${sc.logo_data}" alt="School Logo" />` : "<span>SCHOOL LOGO</span>"}
        </div>
        <div class="rc-header-center">
          <h2>${sc.name || DEFAULT_SCHOOL_NAME.toUpperCase()}</h2>
          <p>${sc.motto || ""}</p>
          <p>${sc.address || ""} • ${sc.phone || ""}</p>
          <p><strong>TERMINAL STUDENT REPORT CARD</strong></p>
        </div>
        <div class="rc-media-box">
          ${st.passport_data ? `<img src="${st.passport_data}" alt="Passport" />` : "<span>PASSPORT</span>"}
        </div>
      </div>

      <div class="rc-info-strip">
        <div><strong>Student:</strong> ${st.full_name || ""}</div>
        <div><strong>Adm No:</strong> ${st.admission_number || ""}</div>
        <div><strong>Class:</strong> ${st.class_name || ""} (No. in Class: ${st.number_in_class || 0})</div>
        <div><strong>Session / Term:</strong> ${t.session || ""} / ${t.term || ""}</div>
        <div><strong>Attendance:</strong> ${t.times_present || 0} / ${t.times_opened || 0} days</div>
        <div><strong>Total / Avg:</strong> ${t.overall_total || 0} / ${t.average || 0} (${t.percentage || "0%"})</div>
      </div>

      <table class="rc-scores-table">
        <thead>
          <tr>
            <th>Subject</th>
            <th>1st CA</th>
            <th>2nd CA</th>
            <th>Exam</th>
            <th>Total</th>
            <th>Grade</th>
            <th>Remarks</th>
          </tr>
        </thead>
        <tbody>
          ${scoreRowsHtml || `<tr><td colspan="7">No scores recorded yet for this term.</td></tr>`}
        </tbody>
      </table>

      <div class="rc-bottom-grid">
        <div class="rc-box">
          <h4>Affective &amp; Psychomotor Domains (1–5)</h4>
          <div class="rc-kv-row"><span>Punctuality</span><strong>${d.punctuality ?? 4}</strong></div>
          <div class="rc-kv-row"><span>Attendance</span><strong>${d.attendance ?? 4}</strong></div>
          <div class="rc-kv-row"><span>Self Control</span><strong>${d.self_control ?? 4}</strong></div>
          <div class="rc-kv-row"><span>Neatness</span><strong>${d.neatness ?? 4}</strong></div>
          <div class="rc-kv-row"><span>Responsibility</span><strong>${d.responsibility ?? 4}</strong></div>
          <div class="rc-kv-row"><span>Diligence</span><strong>${d.diligence ?? 4}</strong></div>
          <div class="rc-kv-row"><span>Attentiveness</span><strong>${d.attentiveness ?? 4}</strong></div>
          <div class="rc-kv-row"><span>Sports &amp; Games</span><strong>${d.sports_and_games ?? 4}</strong></div>
        </div>

        <div class="rc-box">
          <h4>Keys to Grading &amp; Rating</h4>
          <div class="rc-kv-row"><span>70–100</span><strong>A (Excellent)</strong></div>
          <div class="rc-kv-row"><span>60–69</span><strong>B (Very Good)</strong></div>
          <div class="rc-kv-row"><span>50–59</span><strong>C (Good)</strong></div>
          <div class="rc-kv-row"><span>45–49</span><strong>D (Fair)</strong></div>
          <div class="rc-kv-row"><span>40–44</span><strong>E (Pass)</strong></div>
          <div class="rc-kv-row"><span>0–39</span><strong>F (Needs Work)</strong></div>
          <div class="rc-kv-row"><span>Rating Scale</span><strong>5=High, 1=Low</strong></div>
        </div>

        <div class="rc-box">
          <h4>School Bill Summary</h4>
          <div class="rc-kv-row"><span>Tuition</span><strong>₦${Number(b.tuition_fee || 0).toLocaleString()}</strong></div>
          <div class="rc-kv-row"><span>Exam</span><strong>₦${Number(b.exam_fee || 0).toLocaleString()}</strong></div>
          <div class="rc-kv-row"><span>Sport Wear</span><strong>₦${Number(b.sport_wear_fee || 0).toLocaleString()}</strong></div>
          <div class="rc-kv-row"><span>Lesson</span><strong>₦${Number(b.lesson_fee || 0).toLocaleString()}</strong></div>
          <div class="rc-kv-row"><span>PTA &amp; Others</span><strong>₦${Number(b.pta_and_other_fee || 0).toLocaleString()}</strong></div>
          <div class="rc-kv-row"><span>Balance B/F</span><strong>₦${Number(b.balance_brought_forward || 0).toLocaleString()}</strong></div>
          <div class="rc-kv-row"><span>Amount Paid</span><strong>₦${Number(b.amount_paid || 0).toLocaleString()}</strong></div>
          <div class="rc-kv-row"><span>Balance Due</span><strong>₦${Number(b.balance_due || 0).toLocaleString()}</strong></div>
        </div>
      </div>

      <div class="rc-remarks-grid">
        <div>
          <strong>Class Teacher's Remark:</strong> ${d.teacher_remark || "_______________________"}
          <div class="rc-sig-line">Class Teacher Signature</div>
        </div>
        <div>
          <strong>VP / Principal's Remark:</strong> ${d.principal_remark || d.vp_remark || "_______________________"}
          <div class="rc-sig-line">Principal / Head Signature • Resumption: ${sc.resumption_date || "TBA"}</div>
        </div>
      </div>
    </div>
  `;

  const csvRows = [
    ["Student", "Admission No", "Class", "Session", "Term", "Subject", "1st CA", "2nd CA", "Exam", "Total", "Grade", "Remark"],
    ...(data.scores || []).map((r) => [
      st.full_name,
      st.admission_number,
      st.class_name,
      t.session,
      t.term,
      r.subject_name,
      r.ca1,
      r.ca2,
      r.exam,
      r.total,
      r.grade,
      r.remark,
    ]),
  ];

  openModal({
    title: `Report Card — ${st.full_name}`,
    html,
    csvRows,
    csvFilename: `${st.admission_number || "report-card"}.csv`,
  });
}

// --- Super Admin / Owner Console ---
function renderOwnerConsoleSection(outlet) {
  if (!isSuperAdminSession()) {
    renderSchoolSubSection(outlet);
    return;
  }

  const ownerPanel = document.getElementById("owner-console-panel");
  if (ownerPanel) {
    ownerPanel.classList.add("hidden");
    ownerPanel.innerHTML = "";
  }

  const rows = state.ownerSchools
    .map((sc) => {
      const daysLeft = getDaysRemaining(sc);
      const status = (sc.license_status || "ACTIVE").toUpperCase();
      const pillClass =
        status === "EXPIRED" || (daysLeft !== null && daysLeft <= 0)
          ? "status-inactive"
          : sc.show_expiry_warning || status === "EXPIRING_SOON"
          ? "status-expiring"
          : "status-active";

      return `
        <tr>
          <td>
            <div style="display:flex;align-items:center;gap:0.55rem;">
              ${sc.logo_data ? `<img src="${sc.logo_data}" alt="logo" class="owner-mini-logo" />` : ""}
              <div>
                <strong>${sc.name}</strong><br />
                <small class="muted">${sc.school_code || sc.code || ""} • ${sc.current_session} (${sc.current_term})</small>
              </div>
            </div>
          </td>
          <td>${formatSchoolPrice(sc)} · <span>${formatSubscriptionDate(sc)}</span></td>
          <td>
            <span class="status-pill ${pillClass}">${status}</span>
            ${daysLeft !== null ? `<div class="muted">${Math.max(daysLeft, 0)} days left</div>` : ""}
          </td>
          <td>
            <button type="button" class="btn btn-sm btn-secondary" data-owner-renew="${sc.id}" data-days="365">+365d Renew</button>
            <button type="button" class="btn btn-sm btn-ghost" data-owner-brand="${sc.id}">Edit School</button>
          </td>
        </tr>
      `;
    })
    .join("");

  outlet.innerHTML = `
    <div class="owner-panel rise-in">
      <div class="owner-toolbar">
        <div>
          <h2 style="margin:0;">Super Admin Console — Schools &amp; Subscription Control</h2>
          <p class="muted" style="margin:0.2rem 0 0;">Only Super Admin can create, edit schools, and manage or renew subscriptions.</p>
        </div>
        <span class="status-pill status-active">SUPER ADMIN</span>
      </div>

      <form id="owner-create-school-form" class="form-grid-3">
        <div class="field"><label>School Code</label><input type="text" id="ow-code" placeholder="AMANAH" required /></div>
        <div class="field"><label>School Name</label><input type="text" id="ow-name" placeholder="Al-Amanah Foundation School" required /></div>
        <div class="field"><label>Motto</label><input type="text" id="ow-motto" placeholder="Knowledge & Character" /></div>
        <div class="field"><label>Address</label><input type="text" id="ow-addr" placeholder="Zaria, Kaduna State" /></div>
        <div class="field"><label>Phone</label><input type="text" id="ow-phone" placeholder="080..." /></div>
        <div class="field"><label>Email</label><input type="email" id="ow-email" placeholder="info@school.edu.ng" /></div>
        <div class="field">
          <label>Billing Currency</label>
          <select id="ow-curr">
            <option value="NGN">NGN (₦)</option>
            <option value="USD">USD ($)</option>
          </select>
        </div>
        <div class="field"><label>Annual Price (NGN ₦)</label><input type="number" id="ow-ngn" value="300000" min="0" /></div>
        <div class="field"><label>Annual Price (USD $)</label><input type="number" id="ow-usd" value="300" min="0" /></div>
        <div class="field"><label>Initial License Days</label><input type="number" id="ow-days" value="365" min="1" /></div>
        <div class="field"><label>School Admin Full Name</label><input type="text" id="ow-admin-name" value="School Principal / Admin" required /></div>
        <div class="field"><label>School Admin Login PIN</label><input type="text" id="ow-admin-pin" value="1234" required /></div>
        <div class="field"><label>School Logo (Optional)</label><input type="file" id="ow-logo" accept="image/*" /></div>
        <div class="field"><label>&nbsp;</label><button type="submit" class="btn btn-primary">Provision School</button></div>
      </form>
    </div>

    <div class="panel-card rise-in">
      <div class="panel-header"><h3>All Provisioned Schools (${state.ownerSchools.length})</h3></div>
      <div class="table-wrap">
        <table>
          <thead><tr><th>School</th><th>Subscription Amount &amp; Date</th><th>License Status</th><th>Super Admin Controls</th></tr></thead>
          <tbody>${rows || `<tr><td colspan="4">No schools provisioned yet.</td></tr>`}</tbody>
        </table>
      </div>
    </div>
  `;

  document.getElementById("owner-create-school-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      const logoData = await readImageAsDataUrl(document.getElementById("ow-logo"));
      const code = document.getElementById("ow-code").value.trim().toUpperCase();
      await apiRequest("/schools", {
        method: "POST",
        body: {
          school_code: code,
          code,
          name: document.getElementById("ow-name").value.trim(),
          motto: document.getElementById("ow-motto").value.trim() || null,
          address: document.getElementById("ow-addr").value.trim() || null,
          phone: document.getElementById("ow-phone").value.trim() || null,
          email: document.getElementById("ow-email").value.trim() || null,
          billing_currency: document.getElementById("ow-curr").value,
          annual_price_ngn: Number(document.getElementById("ow-ngn").value || 300000),
          annual_price_usd: Number(document.getElementById("ow-usd").value || 300),
          license_days: Number(document.getElementById("ow-days").value || 365),
          admin_name: document.getElementById("ow-admin-name").value.trim(),
          admin_full_name: document.getElementById("ow-admin-name").value.trim(),
          admin_pin: document.getElementById("ow-admin-pin").value.trim(),
          logo_data: logoData,
        },
      });
      showToast("New school provisioned and ready for login.");
      await loadPortalData();
      renderOwnerConsoleSection(outlet);
    } catch (err) {
      showToast(err.message, "error");
    }
  });

  outlet.querySelectorAll("[data-owner-renew]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const schoolId = Number(btn.getAttribute("data-owner-renew"));
      const targetSchool = state.ownerSchools.find((item) => item.id === schoolId);
      try {
        await apiRequest(`/schools/${schoolId}/subscription`, {
          method: "POST",
          body: {
            add_days: 365,
            payment_amount:
              targetSchool?.billing_currency === "NGN"
                ? Number(targetSchool.annual_price_ngn || 300000)
                : Number(targetSchool?.annual_price_usd || 300),
          },
        });
        showToast("School license extended by 365 days.");
        await refreshSchoolsForSwitcher();
        await loadPortalData();
        updateTopbarAndSubscription();
        renderOwnerConsoleSection(outlet);
      } catch (err) {
        showToast(err.message, "error");
      }
    });
  });

  outlet.querySelectorAll("[data-owner-brand]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const schoolId = Number(btn.getAttribute("data-owner-brand"));
      const sc = state.ownerSchools.find((item) => item.id === schoolId);
      if (!sc) return;

      openModal({
        title: `Edit School & Subscription — ${sc.name}`,
        html: `
          <form id="owner-edit-brand-form" class="form-grid-2">
            <div class="field"><label>School Name</label><input type="text" id="ob-name" value="${sc.name || ""}" required /></div>
            <div class="field"><label>Motto</label><input type="text" id="ob-motto" value="${sc.motto || ""}" /></div>
            <div class="field"><label>Address</label><input type="text" id="ob-addr" value="${sc.address || ""}" /></div>
            <div class="field"><label>Phone</label><input type="text" id="ob-phone" value="${sc.phone || ""}" /></div>
            <div class="field"><label>Session</label><input type="text" id="ob-sess" value="${sc.current_session || "2026/2027"}" /></div>
            <div class="field"><label>Term</label><input type="text" id="ob-term" value="${sc.current_term || "First Term"}" /></div>
            <div class="field"><label>Annual Price (NGN ₦)</label><input type="number" id="ob-ngn" value="${Number(sc.annual_price_ngn || 300000)}" /></div>
            <div class="field"><label>Add Subscription Days</label><input type="number" id="ob-days" value="0" min="0" /></div>
            <div class="field" style="grid-column:1 / -1;"><label>Replace School Logo</label><input type="file" id="ob-logo" accept="image/*" /></div>
            <div class="field" style="grid-column:1 / -1;"><button type="submit" class="btn btn-primary btn-block">Save School &amp; Subscription</button></div>
          </form>
        `,
      });

      document.getElementById("owner-edit-brand-form").addEventListener("submit", async (ev) => {
        ev.preventDefault();
        try {
          const logoData = await readImageAsDataUrl(document.getElementById("ob-logo"));
          const body = {
            name: document.getElementById("ob-name").value.trim(),
            motto: document.getElementById("ob-motto").value.trim(),
            address: document.getElementById("ob-addr").value.trim(),
            phone: document.getElementById("ob-phone").value.trim(),
            current_session: document.getElementById("ob-sess").value.trim(),
            current_term: document.getElementById("ob-term").value.trim(),
          };
          if (logoData) body.logo_data = logoData;
          await apiRequest(`/schools/${schoolId}/branding`, { method: "PUT", body });

          const addDays = Number(document.getElementById("ob-days").value || 0);
          const nextNgn = Number(document.getElementById("ob-ngn").value);
          if (addDays > 0 || nextNgn !== Number(sc.annual_price_ngn || 300000)) {
            await apiRequest(`/schools/${schoolId}/subscription`, {
              method: "POST",
              body: {
                annual_price_ngn: Number.isFinite(nextNgn) ? nextNgn : undefined,
                add_days: addDays,
              },
            });
          }

          closeModal();
          showToast("School and subscription updated.");
          await loadPortalData();
          updateTopbarAndSubscription();
          renderOwnerConsoleSection(outlet);
        } catch (err) {
          showToast(err.message, "error");
        }
      });
    });
  });
}

// --- Section Renderers ---
async function renderActiveSection() {
  renderKpis();
  const outlet = document.getElementById("section-outlet");
  if (!outlet) return;

  if (state.session?.mode === "student_parent") {
    await renderStudentParentSection(outlet);
    return;
  }

  switch (state.activeTab) {
    case "owner_console":
      renderOwnerConsoleSection(outlet);
      break;
    case "admin_control":
      renderAdminControlSection(outlet);
      break;
    case "students":
      renderStudentsSection(outlet);
      break;
    case "gate_classroom":
      renderGateAndClassroomSection(outlet);
      break;
    case "timetable_notes":
      renderTimetableAndNotesSection(outlet);
      break;
    case "cbt":
      renderCbtSection(outlet);
      break;
    case "academics":
      renderAcademicsSection(outlet);
      break;
    case "bursar":
      renderBursarSection(outlet);
      break;
    case "vp_conduct":
      renderVpConductSection(outlet);
      break;
    case "school_sub":
      renderSchoolSubSection(outlet);
      break;
    default:
      renderOverviewSection(outlet);
  }
}


async function handleCreateNoticeSubmit(event) {
  event.preventDefault();
  const titleEl = document.getElementById("notice-title-input");
  const dateEl = document.getElementById("notice-date-input");
  const audEl = document.getElementById("notice-audience-input");
  const bodyEl = document.getElementById("notice-body-input");

  const payload = {
    title: (titleEl?.value || "").trim(),
    event_date: (dateEl?.value || "").trim() || null,
    audience: (audEl?.value || "ALL").trim().toUpperCase(),
    body: (bodyEl?.value || "").trim(),
  };

  if (!payload.title || !payload.body) {
    if (typeof showToast === "function") showToast("Please enter both a notice title and message.", "error");
    return;
  }

  try {
    const created = await apiRequest("/notices", {
      method: "POST",
      body: JSON.stringify(payload),
    });
    if (!Array.isArray(state.notices)) state.notices = [];
    if (created && created.id) {
      state.notices = [created, ...state.notices.filter((item) => item.id !== created.id)];
    } else {
      state.notices = await apiRequest("/notices");
    }
    if (titleEl) titleEl.value = "";
    if (dateEl) dateEl.value = "";
    if (bodyEl) bodyEl.value = "";
    if (typeof showToast === "function") showToast("Notice published to calendar & board.");
    if (typeof renderActiveSection === "function") await renderActiveSection();
  } catch (err) {
    console.error("Create notice error:", err);
    if (typeof showToast === "function") showToast(err?.message || "Failed to publish notice", "error");
  }
}

async function deleteSchoolNotice(noticeId) {
  if (!noticeId) return;
  try {
    await apiRequest(`/notices/${noticeId}`, { method: "DELETE" });
    state.notices = (state.notices || []).filter((item) => String(item.id) !== String(noticeId));
    if (typeof showToast === "function") showToast("Notice removed.");
    if (typeof renderActiveSection === "function") await renderActiveSection();
  } catch (err) {
    console.error("Delete notice error:", err);
    if (typeof showToast === "function") showToast(err?.message || "Failed to delete notice", "error");
  }
}

function renderOverviewSection(outlet) {
  const role = String(state.session?.user?.role || state.session?.role || "").toLowerCase();
  const canManageNotices =
    ["admin", "vp", "super_admin"].includes(role) ||
    (typeof isSuperAdminSession === "function" && isSuperAdminSession());

  const sortedNotices = [...(state.notices || [])].sort((a, b) => {
    const da = a?.event_date || "9999-12-31";
    const db = b?.event_date || "9999-12-31";
    if (da !== db) return da.localeCompare(db);
    return (b?.id || 0) - (a?.id || 0);
  });

  const noticesHtml = sortedNotices
    .map((n) => {
      const dateBadge = n.event_date ? ` <span class="badge">Date: ${n.event_date}</span>` : "";
      const audBadge = ` <span class="badge">${n.audience || "ALL"}</span>`;
      const delBtn = canManageNotices
        ? ` <button type="button" class="btn btn-sm btn-secondary" onclick="deleteSchoolNotice(${n.id})">Delete</button>`
        : "";
      return `<li><strong>${n.title}</strong>${audBadge}${dateBadge}${delBtn}<div>${n.body}</div></li>`;
    })
    .join("");

  const noticeFormHtml = canManageNotices
    ? `
      <form id="admin-notice-form" onsubmit="handleCreateNoticeSubmit(event)" class="form-grid" style="margin-bottom:16px;">
        <div class="field">
          <label for="notice-title-input">Notice / Event Title</label>
          <input id="notice-title-input" type="text" placeholder="e.g., Second Term Resumption / Staff Briefing" required />
        </div>
        <div class="field">
          <label for="notice-date-input">Event / Calendar Date</label>
          <input id="notice-date-input" type="date" />
        </div>
        <div class="field">
          <label for="notice-audience-input">Audience</label>
          <select id="notice-audience-input">
            <option value="ALL">ALL</option>
            <option value="TEACHERS">TEACHERS</option>
            <option value="STUDENTS">STUDENTS</option>
            <option value="PARENTS">PARENTS</option>
          </select>
        </div>
        <div class="field" style="grid-column: 1 / -1;">
          <label for="notice-body-input">Details / Announcement</label>
          <textarea id="notice-body-input" rows="2" placeholder="Write notice details for teachers, students, or parents..." required></textarea>
        </div>
        <div style="grid-column: 1 / -1;">
          <button type="submit" class="btn btn-primary">Publish Notice</button>
        </div>
      </form>
    `
    : "";

  outlet.innerHTML = `
    <div class="panel-card rise-in">
      <div class="panel-header">
        <h2>${state.school?.name || DEFAULT_SCHOOL_NAME}</h2>
        <span class="status-pill status-active">${(state.session?.user?.role || role || "").toUpperCase()}</span>
      </div>
      <p class="muted">Use the navigation menu on the left to switch across dedicated sections for Admin, VP, Teacher, Bursar, and Student/Parent workflows.</p>
    </div>
    <div class="panel-card rise-in">
      <h3>School Notices &amp; Calendar</h3>
      ${noticeFormHtml}
      <ul class="notice-list">${noticesHtml || '<li class="muted">No active notices posted yet.</li>'}</ul>
    </div>
  `;
}

function renderAdminControlSection(outlet) {
  const staffRows = state.staff
    .map(
      (u) => `
      <tr>
        <td>${u.full_name}</td>
        <td><strong>${u.role}</strong></td>
        <td>${u.staff_or_admission_code || "-"}</td>
        <td><code>${u.custom_pin_code || "-"}</code></td>
        <td><span class="status-pill ${u.is_active ? "status-active" : "status-inactive"}">${u.is_active ? "ACTIVE" : "INACTIVE"}</span></td>
        <td>
          <button type="button" class="btn btn-sm btn-ghost" data-toggle-staff="${u.id}" data-active="${!u.is_active}">${u.is_active ? "Deactivate" : "Activate"}</button>
          <button type="button" class="btn btn-sm btn-danger" data-delete-staff="${u.id}">Delete</button>
        </td>
      </tr>`
    )
    .join("");

  const classOptionsWithAll = [
    `<option value="">All Classes (Whole School)</option>`,
    ...state.classes.map((c) => `<option value="${c.id}">${c.name}</option>`),
  ].join("");

  const subjectClassOptions = [
    `<option value="">School-Wide / Default Class</option>`,
    ...state.classes.map((c) => `<option value="${c.id}">${c.name}</option>`),
  ].join("");

  const lockMap = new Map((state.reportCardLocks || []).map((lk) => [Number(lk.student_id), lk]));
  const lockRowsHtml = (state.students || [])
    .map((st) => {
      const lk = lockMap.get(Number(st.id));
      const locked = lk ? Boolean(lk.is_locked) : Boolean(st.report_card_locked);
      return `
        <tr>
          <td><strong>${st.full_name}</strong></td>
          <td>${st.admission_number}</td>
          <td>${st.class_name || "-"}</td>
          <td><span class="status-pill ${locked ? "status-inactive" : "status-active"}">${locked ? "LOCKED" : "UNLOCKED"}</span></td>
          <td>
            <button type="button" class="btn btn-sm ${locked ? "btn-primary" : "btn-ghost"}" data-rc-lock-student="${st.id}" data-locked="${!locked}">
              ${locked ? "Unlock Report Card" : "Lock Report Card"}
            </button>
          </td>
        </tr>`;
    })
    .join("");

  outlet.innerHTML = `
    <div class="panel-card rise-in">
      <div class="panel-header"><h3>Add Staff &amp; Set Custom PIN (Admin)</h3></div>
      <form id="add-staff-form" class="form-grid-3">
        <div class="field"><label>Full Name</label><input type="text" id="stf-name" required /></div>
        <div class="field">
          <label>Role</label>
          <select id="stf-role">
            <option value="teacher">Teacher</option>
            <option value="vp">Vice Principal (VP)</option>
            <option value="bursar">Bursar</option>
            <option value="admin">Admin</option>
            <option value="parent">Parent</option>
          </select>
        </div>
        <div class="field"><label>Custom PIN (Admin-Entered)</label><input type="text" id="stf-pin" placeholder="e.g. 5678" required /></div>
        <div class="field"><label>Staff Code</label><input type="text" id="stf-code" placeholder="TCH-002" /></div>
        <div class="field"><label>Phone</label><input type="text" id="stf-phone" placeholder="080..." /></div>
        <div class="field"><label>&nbsp;</label><button type="submit" class="btn btn-primary">Save Staff &amp; PIN</button></div>
      </form>
    </div>

    <div class="panel-card rise-in">
      <div class="panel-header"><h3>Staff Accounts &amp; Custom PINs</h3></div>
      <div class="table-wrap">
        <table>
          <thead><tr><th>Name</th><th>Role</th><th>Code</th><th>Custom PIN</th><th>Status</th><th>Actions</th></tr></thead>
          <tbody>${staffRows}</tbody>
        </table>
      </div>
    </div>

    <div class="panel-card rise-in">
      <div class="panel-header"><h3>Create Classes &amp; Subjects (Single or Batch)</h3></div>
      <div class="form-grid-2">
        <form id="create-class-form" class="form-grid-2">
          <div class="field"><label>Class Name</label><input type="text" id="new-cls-name" placeholder="e.g. JSS 1B" required /></div>
          <div class="field"><label>Section</label><input type="text" id="new-cls-sec" value="JSS" /></div>
          <div class="field"><label>Capacity</label><input type="number" id="new-cls-cap" value="40" min="1" /></div>
          <div class="field"><label>&nbsp;</label><button type="submit" class="btn btn-secondary">Create Class</button></div>
        </form>

        <form id="create-single-subject-form" class="form-grid-2">
          <div class="field"><label>Single Subject Name</label><input type="text" id="single-subj-name" placeholder="e.g. Basic Science" required /></div>
          <div class="field"><label>Subject Code</label><input type="text" id="single-subj-code" placeholder="BSC101" /></div>
          <div class="field"><label>Class</label><select id="single-subj-class">${subjectClassOptions}</select></div>
          <div class="field"><label>&nbsp;</label><button type="submit" class="btn btn-secondary">Add Subject</button></div>
        </form>
      </div>

      <form id="batch-subjects-form" style="margin-top:1rem;">
        <div class="form-grid-3">
          <div class="field"><label>Default Class for Batch</label><select id="batch-subj-class">${subjectClassOptions}</select></div>
          <div class="field" style="grid-column: span 2;">
            <label>Batch Subjects (One per line: Name, Code, Max Score)</label>
            <textarea id="batch-subj-list" rows="3" placeholder="Civic Education, CIV101, 100&#10;ICT, ICT101, 100&#10;Islamic Studies, IRS101, 100" required></textarea>
          </div>
        </div>
        <div style="margin-top:0.6rem;">
          <button type="submit" class="btn btn-primary">Create Batch Subjects</button>
        </div>
      </form>
    </div>

    <div class="panel-card rise-in">
      <div class="panel-header">
        <h3>Report Card Lock / Unlock Controls</h3>
        <span class="status-pill status-active">ADMIN / OWNER</span>
      </div>
      <div class="form-grid-3">
        <div class="field">
          <label for="rc-lock-scope-class">Scope (Whole School or Class)</label>
          <select id="rc-lock-scope-class">${classOptionsWithAll}</select>
        </div>
        <div class="field">
          <label for="rc-lock-reason">Lock / Unlock Reason (Optional)</label>
          <input type="text" id="rc-lock-reason" placeholder="e.g. Pending school fee clearance" />
        </div>
        <div class="field">
          <label>&nbsp;</label>
          <div style="display:flex; gap:0.5rem; flex-wrap:wrap;">
            <button type="button" id="btn-rc-lock-scope" class="btn btn-sm btn-danger">Lock Scope</button>
            <button type="button" id="btn-rc-unlock-scope" class="btn btn-sm btn-primary">Unlock Scope</button>
          </div>
        </div>
      </div>
      <div class="table-wrap" style="margin-top:1rem;">
        <table>
          <thead><tr><th>Student</th><th>Adm No</th><th>Class</th><th>Report Card Status</th><th>Action</th></tr></thead>
          <tbody>${lockRowsHtml || `<tr><td colspan="5">No students found.</td></tr>`}</tbody>
        </table>
      </div>
    </div>
  `;

  document.getElementById("add-staff-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      await apiRequest("/staff", {
        method: "POST",
        body: {
          full_name: document.getElementById("stf-name").value,
          role: document.getElementById("stf-role").value,
          custom_pin_code: document.getElementById("stf-pin").value,
          staff_or_admission_code: document.getElementById("stf-code").value || null,
          phone: document.getElementById("stf-phone").value || null,
        },
      });
      showToast("Staff account created with custom PIN.");
      await loadPortalData();
      renderAdminControlSection(outlet);
    } catch (err) {
      showToast(err.message, "error");
    }
  });

  outlet.querySelectorAll("[data-toggle-staff]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      try {
        await apiRequest(`/staff/${btn.getAttribute("data-toggle-staff")}`, {
          method: "PUT",
          body: { is_active: btn.getAttribute("data-active") === "true" },
        });
        showToast("Staff status updated.");
        await loadPortalData();
        renderAdminControlSection(outlet);
      } catch (err) {
        showToast(err.message, "error");
      }
    });
  });

  outlet.querySelectorAll("[data-delete-staff]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      try {
        await apiRequest(`/staff/${btn.getAttribute("data-delete-staff")}`, { method: "DELETE" });
        showToast("Staff member deleted.");
        await loadPortalData();
        renderAdminControlSection(outlet);
      } catch (err) {
        showToast(err.message, "error");
      }
    });
  });

  document.getElementById("create-class-form")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      await apiRequest("/classes", {
        method: "POST",
        body: {
          name: document.getElementById("new-cls-name").value.trim(),
          section: document.getElementById("new-cls-sec").value.trim() || "JSS",
          capacity: Number(document.getElementById("new-cls-cap").value || 40),
        },
      });
      showToast("Class created.");
      await loadPortalData();
      renderAdminControlSection(outlet);
    } catch (err) {
      showToast(err.message, "error");
    }
  });

  document.getElementById("create-single-subject-form")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      const clsVal = document.getElementById("single-subj-class").value;
      await apiRequest("/subjects", {
        method: "POST",
        body: {
          name: document.getElementById("single-subj-name").value.trim(),
          code: document.getElementById("single-subj-code").value.trim() || null,
          class_id: clsVal ? Number(clsVal) : null,
          max_score: 100,
        },
      });
      showToast("Subject added.");
      await loadPortalData();
      renderAdminControlSection(outlet);
    } catch (err) {
      showToast(err.message, "error");
    }
  });

  document.getElementById("batch-subjects-form")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      const defaultClassId = document.getElementById("batch-subj-class").value
        ? Number(document.getElementById("batch-subj-class").value)
        : null;
      const lines = document
        .getElementById("batch-subj-list")
        .value.split("\n")
        .map((line) => line.trim())
        .filter(Boolean);

      const items = lines.map((line) => {
        const parts = line.split(",").map((p) => p.trim());
        return {
          name: parts[0],
          code: parts[1] || null,
          max_score: parts[2] ? Number(parts[2]) : 100,
          class_id: defaultClassId,
        };
      });

      const res = await apiRequest("/subjects/batch", {
        method: "POST",
        body: {
          school_id: getActiveSchoolId(),
          class_id: defaultClassId,
          subjects: items,
        },
      });
      showToast(`Created ${res.created_count ?? items.length} subject(s).`);
      await loadPortalData();
      renderAdminControlSection(outlet);
    } catch (err) {
      showToast(err.message, "error");
    }
  });

  const applyScopeLock = async (isLocked) => {
    const rawClass = document.getElementById("rc-lock-scope-class")?.value || "";
    const reason = document.getElementById("rc-lock-reason")?.value.trim() || null;
    try {
      await apiRequest("/report-cards/lock", {
        method: "POST",
        body: {
          school_id: getActiveSchoolId(),
          class_id: rawClass ? Number(rawClass) : null,
          is_locked: isLocked,
          reason,
        },
      });
      showToast(isLocked ? "Report cards locked for selected scope." : "Report cards unlocked for selected scope.");
      await loadPortalData();
      renderAdminControlSection(outlet);
    } catch (err) {
      showToast(err.message, "error");
    }
  };

  document.getElementById("btn-rc-lock-scope")?.addEventListener("click", () => applyScopeLock(true));
  document.getElementById("btn-rc-unlock-scope")?.addEventListener("click", () => applyScopeLock(false));

  outlet.querySelectorAll("[data-rc-lock-student]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const studentId = Number(btn.getAttribute("data-rc-lock-student"));
      const nextLocked = btn.getAttribute("data-locked") === "true";
      const reason = document.getElementById("rc-lock-reason")?.value.trim() || null;
      try {
        await apiRequest("/report-cards/lock", {
          method: "POST",
          body: {
            school_id: getActiveSchoolId(),
            student_id: studentId,
            is_locked: nextLocked,
            reason,
          },
        });
        showToast(nextLocked ? "Student report card locked." : "Student report card unlocked.");
        await loadPortalData();
        renderAdminControlSection(outlet);
      } catch (err) {
        showToast(err.message, "error");
      }
    });
  });

  const pinClassOptions = [
    `<option value="">All Classes (Whole School)</option>`,
    ...(state.classes || []).map(
      (c) => `<option value="${c.id}">${c.name || c.class_name || `Class #${c.id}`}</option>`
    ),
  ].join("");

  const pinCard = document.createElement("div");
  pinCard.className = "panel-card rise-in";
  pinCard.style.marginTop = "1.25rem";
  pinCard.innerHTML = `
    <div class="panel-header">
      <h3>Result &amp; CBT PIN Management</h3>
      <span class="status-pill status-active">ADMIN / OWNER</span>
    </div>
    <p class="muted">Generate Result and CBT PINs, activate or deactivate access by class or whole school, and print student PIN slips.</p>
    <div class="form-grid-3">
      <div class="field">
        <label for="pin-class-select">Target Scope</label>
        <select id="pin-class-select">${pinClassOptions}</select>
      </div>
      <div class="field">
        <label for="pin-type-select">PIN Type</label>
        <select id="pin-type-select">
          <option value="both">Result &amp; CBT PINs</option>
          <option value="result">Result PIN Only</option>
          <option value="cbt">CBT PIN Only</option>
        </select>
      </div>
      <div class="field">
        <label>&nbsp;</label>
        <button type="button" id="btn-generate-pins" class="btn btn-primary">Generate PINs</button>
      </div>
    </div>
    <div style="display:flex; flex-wrap:wrap; gap:0.6rem; margin-top:1rem;">
      <button type="button" id="btn-result-on" class="btn btn-sm btn-ghost">Activate Result PINs</button>
      <button type="button" id="btn-result-off" class="btn btn-sm btn-ghost">Deactivate Result PINs</button>
      <button type="button" id="btn-cbt-on" class="btn btn-sm btn-ghost">Activate CBT PINs</button>
      <button type="button" id="btn-cbt-off" class="btn btn-sm btn-ghost">Deactivate CBT PINs</button>
      <button type="button" id="btn-print-slips" class="btn btn-sm btn-primary">Print PIN Slips</button>
    </div>
    <div id="pin-students-table-wrap"></div>
    <div id="pin-slips-preview" style="margin-top:1rem;"></div>
  `;

  if (outlet) {
    outlet.appendChild(pinCard);
  }

  const renderPinsTable = () => {
    const rawClass = document.getElementById("pin-class-select")?.value || "";
    const filteredStudents = (state.students || []).filter((s) =>
      rawClass ? String(s.class_id) === String(rawClass) : true
    );

    const tableContainer = document.getElementById("pin-students-table-wrap");
    if (!tableContainer) return;

    const rowsHtml = filteredStudents
      .map(
        (s) => `
        <tr>
          <td><strong>${s.full_name || "-"}</strong></td>
          <td>${s.admission_number || "-"}</td>
          <td>${s.class_name || s.class_id || "-"}</td>
          <td><code>${s.result_pin || "Not generated"}</code></td>
          <td><span class="status-pill ${s.result_pin_active ? "status-active" : "status-inactive"}">${s.result_pin_active ? "ACTIVE" : "INACTIVE"}</span></td>
          <td><code>${s.cbt_pin || "Not generated"}</code></td>
          <td><span class="status-pill ${s.cbt_pin_active ? "status-active" : "status-inactive"}">${s.cbt_pin_active ? "ACTIVE" : "INACTIVE"}</span></td>
        </tr>`
      )
      .join("");

    tableContainer.innerHTML = `
      <div class="table-wrap" style="margin-top:1rem;">
        <table>
          <thead>
            <tr>
              <th>Student</th>
              <th>Adm No</th>
              <th>Class</th>
              <th>Result PIN (Parent)</th>
              <th>Result Status</th>
              <th>CBT PIN (Exam)</th>
              <th>CBT Status</th>
            </tr>
          </thead>
          <tbody>
            ${rowsHtml || `<tr><td colspan="7">No students found for this filter.</td></tr>`}
          </tbody>
        </table>
      </div>
    `;
  };

  renderPinsTable();
  document.getElementById("pin-class-select")?.addEventListener("change", renderPinsTable);

  const getPinScope = () => {
    const schoolId =
      getActiveSchoolId() ||
      window.currentSchoolId ||
      document.getElementById("pin-school-select")?.value ||
      document.querySelector("[data-school-id]")?.dataset.schoolId ||
      "";
    const rawClass = document.getElementById("pin-class-select")?.value || "";
    const classId = rawClass && rawClass !== "all" ? rawClass : null;
    const pinType = document.getElementById("pin-type-select")?.value || "both";
    return { school_id: schoolId, class_id: classId, pin_type: pinType };
  };

  document.getElementById("btn-generate-pins")?.addEventListener("click", async () => {
    const scope = getPinScope();
    if (!scope.school_id) {
      showToast("School ID not found in current session.", "error");
      return;
    }
    try {
      const res = await generatePins(scope);
      showToast(res.message || `Generated PINs (${res.updated ?? "done"}).`);
      await loadPortalData();
      renderPinsTable();
    } catch (err) {
      showToast(err.message, "error");
    }
  });

  const runPinToggle = async (payload, label) => {
    if (!payload.school_id) {
      showToast("School ID not found in current session.", "error");
      return;
    }
    try {
      await togglePins(payload);
      showToast(label);
      await loadPortalData();
      renderPinsTable();
    } catch (err) {
      showToast(err.message, "error");
    }
  };

  document.getElementById("btn-result-on")?.addEventListener("click", () => {
    const { school_id, class_id } = getPinScope();
    runPinToggle({ school_id, class_id, result_pin_active: true }, "Result PINs activated.");
  });

  document.getElementById("btn-result-off")?.addEventListener("click", () => {
    const { school_id, class_id } = getPinScope();
    runPinToggle({ school_id, class_id, result_pin_active: false }, "Result PINs deactivated.");
  });

  document.getElementById("btn-cbt-on")?.addEventListener("click", () => {
    const { school_id, class_id } = getPinScope();
    runPinToggle({ school_id, class_id, cbt_pin_active: true }, "CBT PINs activated.");
  });

  document.getElementById("btn-cbt-off")?.addEventListener("click", () => {
    const { school_id, class_id } = getPinScope();
    runPinToggle({ school_id, class_id, cbt_pin_active: false }, "CBT PINs deactivated.");
  });

  document.getElementById("btn-print-slips")?.addEventListener("click", async () => {
    const { school_id, class_id } = getPinScope();
    if (!school_id) {
      showToast("School ID not found in current session.", "error");
      return;
    }
    try {
      const data = await fetchPinSlips(school_id, class_id);
      const slips = Array.isArray(data) ? data : (data.slips || data.students || []);
      const slipHtml = `
        <div id="printable-pin-slips" style="display:grid; grid-template-columns:repeat(auto-fill, minmax(260px, 1fr)); gap:0.75rem;">
          ${slips.map((s) => `
            <div class="panel-card" style="padding:0.85rem; border:1px dashed var(--border, #cbd5e1);">
              <div><strong>${s.full_name || s.student_name || "Student"}</strong></div>
              <div class="muted" style="font-size:0.85rem;">Adm No: ${s.admission_number || "-"} | Class: ${s.class_name || s.class_id || "-"}</div>
              <div style="margin-top:0.5rem; font-size:0.9rem;">
                <div>Result PIN: <code>${s.result_pin || "-"}</code> (${s.result_pin_active ? "Active" : "Inactive"})</div>
                <div>CBT PIN: <code>${s.cbt_pin || "-"}</code> (${s.cbt_pin_active ? "Active" : "Inactive"})</div>
              </div>
            </div>
          `).join("") || `<p class="muted">No PIN slips returned for this selection.</p>`}
        </div>
        <div style="margin-top:0.75rem;">
          <button type="button" id="btn-trigger-window-print" class="btn btn-sm btn-primary">Print Slips Now</button>
        </div>
      `;
      if (typeof openModal === "function") {
        openModal({
          title: "Printable Student PIN Slips",
          html: slipHtml,
        });
      } else {
        const preview = document.getElementById("pin-slips-preview");
        if (preview) preview.innerHTML = slipHtml;
      }
      document.getElementById("btn-trigger-window-print")?.addEventListener("click", () => {
        window.print();
      });
    } catch (err) {
      showToast(err.message, "error");
    }
  });
}

function renderStudentsSection(outlet) {
  const classOptions = state.classes.map((c) => `<option value="${c.id}">${c.name}</option>`).join("");
  const rows = state.students
    .map(
      (s) => `
      <tr>
        <td>${s.passport_data ? `<img src="${s.passport_data}" alt="p" style="width:32px;height:32px;object-fit:cover;border-radius:6px;" />` : "-"}</td>
        <td>${s.admission_number}</td>
        <td><strong>${s.full_name}</strong></td>
        <td>${s.class_name}</td>
        <td><span class="status-pill ${s.lifecycle_status === "ACTIVE" ? "status-active" : "status-inactive"}">${s.lifecycle_status}</span></td>
        <td>
          <button type="button" class="btn btn-sm btn-secondary" data-rc="${s.id}">Report Card</button>
          <button type="button" class="btn btn-sm btn-ghost" data-lc="${s.id}" data-next="${s.lifecycle_status === "ACTIVE" ? "INACTIVE" : "ACTIVE"}">${s.lifecycle_status === "ACTIVE" ? "Deactivate" : "Activate"}</button>
          <button type="button" class="btn btn-sm btn-ghost" data-lc="${s.id}" data-next="GRADUATED">Graduate</button>
          <button type="button" class="btn btn-sm btn-ghost" data-lc="${s.id}" data-next="TRANSFERRED">Transfer</button>
        </td>
      </tr>`
    )
    .join("");

  outlet.innerHTML = `
    <div class="panel-card rise-in">
      <div class="panel-header"><h3>Enroll Student &amp; Upload Passport</h3></div>
      <form id="enroll-student-form" class="form-grid-3">
        <div class="field"><label>Admission Number</label><input type="text" id="stu-adm" placeholder="STD/2026/002" required /></div>
        <div class="field"><label>Full Name</label><input type="text" id="stu-name" required /></div>
        <div class="field"><label>Class</label><select id="stu-class">${classOptions}</select></div>
        <div class="field"><label>Parent Name</label><input type="text" id="stu-parent" /></div>
        <div class="field"><label>Parent WhatsApp / Phone</label><input type="text" id="stu-phone" placeholder="080..." /></div>
        <div class="field"><label>Passport Photo (Self-Service)</label><input type="file" id="stu-passport" accept="image/*" /></div>
        <div class="field"><label>&nbsp;</label><button type="submit" class="btn btn-primary">Save Student</button></div>
      </form>
    </div>

    <div class="panel-card rise-in">
      <div class="panel-header"><h3>Students &amp; Lifecycle (Active / Inactive / Graduated / Transferred)</h3></div>
      <div class="table-wrap">
        <table>
          <thead><tr><th>Photo</th><th>Adm No</th><th>Name</th><th>Class</th><th>Status</th><th>Actions</th></tr></thead>
          <tbody>${rows}</tbody>
        </table>
      </div>
    </div>
  `;

  document.getElementById("enroll-student-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      const passportData = await readImageAsDataUrl(document.getElementById("stu-passport"));
      await apiRequest("/students", {
        method: "POST",
        body: {
          admission_number: document.getElementById("stu-adm").value,
          full_name: document.getElementById("stu-name").value,
          class_id: Number(document.getElementById("stu-class").value) || null,
          parent_name: document.getElementById("stu-parent").value || null,
          parent_phone: document.getElementById("stu-phone").value || null,
          parent_whatsapp: document.getElementById("stu-phone").value || null,
          passport_data: passportData,
        },
      });
      showToast("Student enrolled.");
      await loadPortalData();
      renderStudentsSection(outlet);
    } catch (err) {
      showToast(err.message, "error");
    }
  });

  outlet.querySelectorAll("[data-rc]").forEach((btn) => {
    btn.addEventListener("click", () => openReportCardModal(Number(btn.getAttribute("data-rc"))));
  });

  outlet.querySelectorAll("[data-lc]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      try {
        await apiRequest(`/students/${btn.getAttribute("data-lc")}/lifecycle`, {
          method: "POST",
          body: { lifecycle_status: btn.getAttribute("data-next") },
        });
        showToast("Student lifecycle updated.");
        await loadPortalData();
        renderStudentsSection(outlet);
      } catch (err) {
        showToast(err.message, "error");
      }
    });
  });
}

function renderGateAndClassroomSection(outlet) {
  const isAdmin = state.session.user.role === "admin" || isSuperAdminSession();
  const staffOptions = state.staff.map((u) => `<option value="${u.id}">${u.full_name} (${u.role})</option>`).join("");
  const classOptions = state.classes.map((c) => `<option value="${c.id}">${c.name}</option>`).join("");
  const subjectOptions = state.subjects.map((s) => `<option value="${s.id}">${s.name}</option>`).join("");

  const gateRows = state.gateLogs
    .map(
      (g) => `
      <tr>
        <td>${g.staff_name}</td>
        <td>${g.log_date}</td>
        <td>${g.sign_in_time || "-"}</td>
        <td>${g.sign_out_time || "-"}</td>
        <td>${g.session_label} / ${g.term_label}</td>
        <td><span class="status-pill ${g.sign_out_time ? "status-inactive" : "status-active"}">${g.status}</span></td>
      </tr>`
    )
    .join("");

  const clsRows = state.classroomLogs
    .map(
      (r) => `
      <tr>
        <td>${r.teacher_name}</td>
        <td>${r.class_name} (${r.subject_name})</td>
        <td>${r.log_date}</td>
        <td>${r.entered_at_time}</td>
        <td>${r.exited_at_time || "-"}</td>
        <td>${r.session_label} / ${r.term_label}</td>
        <td>
          ${
            r.is_open
              ? `<button type="button" class="btn btn-sm btn-secondary" data-exit-class="${r.id}">Sign Out Class</button>`
              : `<span class="muted">Completed</span>`
          }
        </td>
      </tr>`
    )
    .join("");

  outlet.innerHTML = `
    ${
      isAdmin
        ? `
      <div class="panel-card rise-in">
        <div class="panel-header"><h3>Admin Gate Sign-In / Sign-Out (Stamps Date, Time, Session, Term)</h3></div>
        <form id="gate-action-form" class="form-grid-3">
          <div class="field"><label>Staff Member</label><select id="gate-staff">${staffOptions}</select></div>
          <div class="field">
            <label>Action</label>
            <select id="gate-action">
              <option value="SIGN_IN">Gate Sign-In</option>
              <option value="SIGN_OUT">Gate Sign-Out</option>
            </select>
          </div>
          <div class="field"><label>&nbsp;</label><button type="submit" class="btn btn-primary">Record Gate Action</button></div>
        </form>
      </div>`
        : ""
    }

    <div class="panel-card rise-in">
      <div class="panel-header"><h3>Classroom Entry / Exit Tracking</h3></div>
      <form id="class-enter-form" class="form-grid-3">
        <div class="field"><label>Class</label><select id="cls-enter-class">${classOptions}</select></div>
        <div class="field"><label>Subject</label><select id="cls-enter-subj">${subjectOptions}</select></div>
        <div class="field"><label>Topic</label><input type="text" id="cls-enter-topic" placeholder="Lesson topic" /></div>
        <div class="field"><label>&nbsp;</label><button type="submit" class="btn btn-primary">Enter Classroom</button></div>
      </form>
    </div>

    <div class="panel-card rise-in">
      <div class="panel-header">
        <h3>Classroom Tracking Report (Filter by Teacher, Time, Date)</h3>
        <button type="button" id="export-cls-csv" class="btn btn-sm btn-secondary">Export CSV</button>
      </div>
      <div class="form-grid-3">
        <div class="field"><label>Filter Date</label><input type="date" id="flt-date" /></div>
        <div class="field"><label>Time From</label><input type="time" id="flt-tfrom" /></div>
        <div class="field"><label>Time To</label><input type="time" id="flt-tto" /></div>
      </div>
      <div class="table-wrap">
        <table>
          <thead><tr><th>Teacher</th><th>Class &amp; Subject</th><th>Date</th><th>Time In</th><th>Time Out</th><th>Session / Term</th><th>Action</th></tr></thead>
          <tbody>${clsRows}</tbody>
        </table>
      </div>
    </div>

    <div class="panel-card rise-in">
      <div class="panel-header"><h3>Staff Gate Log (Today)</h3></div>
      <div class="table-wrap">
        <table>
          <thead><tr><th>Staff</th><th>Date</th><th>Sign-In</th><th>Sign-Out</th><th>Session / Term</th><th>Status</th></tr></thead>
          <tbody>${gateRows}</tbody>
        </table>
      </div>
    </div>
  `;

  if (isAdmin) {
    document.getElementById("gate-action-form").addEventListener("submit", async (e) => {
      e.preventDefault();
      try {
        await apiRequest("/gate-logs/action", {
          method: "POST",
          body: {
            staff_user_id: Number(document.getElementById("gate-staff").value),
            action: document.getElementById("gate-action").value,
          },
        });
        showToast("Gate attendance recorded.");
        await loadPortalData();
        renderGateAndClassroomSection(outlet);
      } catch (err) {
        showToast(err.message, "error");
      }
    });
  }

  document.getElementById("class-enter-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      await apiRequest("/classroom-logs/enter", {
        method: "POST",
        body: {
          class_id: Number(document.getElementById("cls-enter-class").value),
          subject_id: Number(document.getElementById("cls-enter-subj").value) || null,
          topic_taught: document.getElementById("cls-enter-topic").value || null,
        },
      });
      showToast("Classroom entry stamped.");
      await loadPortalData();
      renderGateAndClassroomSection(outlet);
    } catch (err) {
      showToast(err.message, "error");
    }
  });

  outlet.querySelectorAll("[data-exit-class]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      try {
        await apiRequest("/classroom-logs/exit", {
          method: "POST",
          body: { session_log_id: Number(btn.getAttribute("data-exit-class")) },
        });
        showToast("Classroom exit stamped.");
        await loadPortalData();
        renderGateAndClassroomSection(outlet);
      } catch (err) {
        showToast(err.message, "error");
      }
    });
  });

  document.getElementById("export-cls-csv").addEventListener("click", () => {
    exportCsv(
      [
        ["Teacher", "Class", "Subject", "Date", "Time In", "Time Out", "Session", "Term"],
        ...state.classroomLogs.map((r) => [
          r.teacher_name,
          r.class_name,
          r.subject_name,
          r.log_date,
          r.entered_at_time,
          r.exited_at_time || "",
          r.session_label,
          r.term_label,
        ]),
      ],
      "classroom-tracking-report.csv"
    );
  });
}

function renderTimetableAndNotesSection(outlet) {
  const classOptions = state.classes.map((c) => `<option value="${c.id}">${c.name}</option>`).join("");
  const subjectOptions = state.subjects.map((s) => `<option value="${s.id}">${s.name}</option>`).join("");
  const isVpOrAdmin = ["vp", "admin"].includes(state.session.user.role) || isSuperAdminSession();

  const ttRows = state.timetable
    .map(
      (t) => `<tr><td>${t.day_of_week}</td><td>P${t.period_number}</td><td>${t.start_time} - ${t.end_time}</td><td>Class #${t.class_id}</td></tr>`
    )
    .join("");

  const noteRows = state.lessonNotes
    .map(
      (n) => `
      <tr>
        <td>Wk ${n.week_number}: <strong>${n.title}</strong></td>
        <td><span class="status-pill status-active">${n.vp_status}</span></td>
        <td>${n.vp_remark || "-"}</td>
        <td>
          ${
            isVpOrAdmin
              ? `<button type="button" class="btn btn-sm btn-secondary" data-note-rev="${n.id}" data-st="APPROVED">Approve</button>`
              : ""
          }
        </td>
      </tr>`
    )
    .join("");

  outlet.innerHTML = `
    <div class="panel-card rise-in">
      <div class="panel-header"><h3>Timetable &amp; Period Allocation</h3></div>
      <form id="tt-form" class="form-grid-3">
        <div class="field"><label>Day</label><select id="tt-day"><option>Monday</option><option>Tuesday</option><option>Wednesday</option><option>Thursday</option><option>Friday</option></select></div>
        <div class="field"><label>Period #</label><input type="number" id="tt-period" value="1" min="1" /></div>
        <div class="field"><label>Class</label><select id="tt-class">${classOptions}</select></div>
        <div class="field"><label>Subject</label><select id="tt-subj">${subjectOptions}</select></div>
        <div class="field"><label>Start Time</label><input type="time" id="tt-start" value="08:00" /></div>
        <div class="field"><label>End Time</label><input type="time" id="tt-end" value="08:40" /></div>
        <div class="field"><label>&nbsp;</label><button type="submit" class="btn btn-primary">Add Period Slot</button></div>
      </form>
      <div class="table-wrap">
        <table><thead><tr><th>Day</th><th>Period</th><th>Time</th><th>Class</th></tr></thead><tbody>${ttRows}</tbody></table>
      </div>
    </div>

    <div class="panel-card rise-in">
      <div class="panel-header"><h3>Lesson Notes &amp; Scheme Status (VP Review)</h3></div>
      <form id="note-form" class="form-grid-2">
        <div class="field"><label>Class</label><select id="nt-class">${classOptions}</select></div>
        <div class="field"><label>Subject</label><select id="nt-subj">${subjectOptions}</select></div>
        <div class="field"><label>Week</label><input type="number" id="nt-week" value="1" min="1" /></div>
        <div class="field"><label>Title</label><input type="text" id="nt-title" required /></div>
        <div class="field" style="grid-column: 1 / -1;"><label>Lesson Note Summary</label><textarea id="nt-body" rows="2" required></textarea></div>
        <div class="field"><button type="submit" class="btn btn-primary">Submit Lesson Note</button></div>
      </form>
      <div class="table-wrap">
        <table><thead><tr><th>Lesson</th><th>VP Status</th><th>VP Remark</th><th>Action</th></tr></thead><tbody>${noteRows}</tbody></table>
      </div>
    </div>
  `;

  document.getElementById("tt-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      await apiRequest("/timetable", {
        method: "POST",
        body: {
          day_of_week: document.getElementById("tt-day").value,
          period_number: Number(document.getElementById("tt-period").value),
          class_id: Number(document.getElementById("tt-class").value),
          subject_id: Number(document.getElementById("tt-subj").value),
          start_time: document.getElementById("tt-start").value,
          end_time: document.getElementById("tt-end").value,
        },
      });
      showToast("Timetable slot saved.");
      await loadPortalData();
      renderTimetableAndNotesSection(outlet);
    } catch (err) {
      showToast(err.message, "error");
    }
  });

  document.getElementById("note-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      await apiRequest("/lesson-notes", {
        method: "POST",
        body: {
          class_id: Number(document.getElementById("nt-class").value),
          subject_id: Number(document.getElementById("nt-subj").value),
          week_number: Number(document.getElementById("nt-week").value),
          title: document.getElementById("nt-title").value,
          content: document.getElementById("nt-body").value,
        },
      });
      showToast("Lesson note submitted for VP review.");
      await loadPortalData();
      renderTimetableAndNotesSection(outlet);
    } catch (err) {
      showToast(err.message, "error");
    }
  });

  outlet.querySelectorAll("[data-note-rev]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      try {
        await apiRequest(`/lesson-notes/${btn.getAttribute("data-note-rev")}/review`, {
          method: "POST",
          body: { vp_status: "APPROVED", vp_remark: "Approved by VP" },
        });
        showToast("Lesson note approved.");
        await loadPortalData();
        renderTimetableAndNotesSection(outlet);
      } catch (err) {
        showToast(err.message, "error");
      }
    });
  });
}

function renderCbtSection(outlet) {
  const isAdmin = state.session.user.role === "admin" || isSuperAdminSession();
  const classOptions = state.classes.map((c) => `<option value="${c.id}">${c.name}</option>`).join("");
  const subjectOptions = state.subjects.map((s) => `<option value="${s.id}">${s.name}</option>`).join("");
  const testOptions = state.cbtTests.map((t) => `<option value="${t.id}">${t.title} (${t.question_count} Qs)</option>`).join("");
  const filterTestOptions = [`<option value="">All CBT Tests</option>`, ...state.cbtTests.map((t) => `<option value="${t.id}">${t.title}</option>`)].join("");
  const filterClassOptions = [`<option value="">All Classes</option>`, ...state.classes.map((c) => `<option value="${c.id}">${c.name}</option>`)].join("");

  const testRows = state.cbtTests
    .map(
      (t) => `
      <tr>
        <td><strong>${t.title}</strong></td>
        <td>Class #${t.class_id}</td>
        <td>${t.question_count} Qs • ${t.duration_minutes}m</td>
        <td><span class="status-pill ${t.is_active ? "status-active" : "status-inactive"}">${t.is_active ? "ACTIVE" : "INACTIVE"}</span></td>
        <td><span class="status-pill ${!t.is_locked ? "status-active" : "status-inactive"}">${t.is_locked ? "LOCKED" : "UNLOCKED"}</span></td>
        <td>
          ${
            isAdmin
              ? `
            <button type="button" class="btn btn-sm btn-ghost" data-cbt-act="${t.id}" data-val="${!t.is_active}">${t.is_active ? "Deactivate" : "Activate"}</button>
            <button type="button" class="btn btn-sm btn-primary" data-cbt-lock="${t.id}" data-val="${!t.is_locked}">${t.is_locked ? "Unlock Exam" : "Lock Exam"}</button>
          `
              : `<span class="muted">Admin controls Lock/Active</span>`
          }
        </td>
      </tr>`
    )
    .join("");

  outlet.innerHTML = `
    <div class="panel-card rise-in">
      <div class="panel-header"><h3>Teacher: Create CBT Test</h3></div>
      <form id="cbt-create-form" class="form-grid-3">
        <div class="field"><label>Test Title</label><input type="text" id="cbt-title" placeholder="First CA Objective" required /></div>
        <div class="field"><label>Class (All active students in class access)</label><select id="cbt-class">${classOptions}</select></div>
        <div class="field"><label>Subject</label><select id="cbt-subj">${subjectOptions}</select></div>
        <div class="field"><label>Duration (Minutes)</label><input type="number" id="cbt-dur" value="30" min="5" /></div>
        <div class="field">
          <label>Auto-Sync Score To</label>
          <select id="cbt-sync"><option value="CA1">1st CA</option><option value="CA2">2nd CA</option><option value="EXAM">Exam</option><option value="NONE">None</option></select>
        </div>
        <div class="field"><label>&nbsp;</label><button type="submit" class="btn btn-primary">Create CBT Test</button></div>
      </form>
    </div>

    <div class="panel-card rise-in">
      <div class="panel-header"><h3>Teacher: Add Question to CBT Test</h3></div>
      <form id="cbt-q-form" class="form-grid-2">
        <div class="field"><label>CBT Test</label><select id="cbt-q-test">${testOptions}</select></div>
        <div class="field"><label>Correct Option</label><select id="cbt-q-ans"><option value="A">A</option><option value="B">B</option><option value="C">C</option><option value="D">D</option></select></div>
        <div class="field" style="grid-column: 1 / -1;"><label>Question Text</label><input type="text" id="cbt-q-text" required /></div>
        <div class="field"><label>Option A</label><input type="text" id="cbt-opt-a" required /></div>
        <div class="field"><label>Option B</label><input type="text" id="cbt-opt-b" required /></div>
        <div class="field"><label>Option C</label><input type="text" id="cbt-opt-c" required /></div>
        <div class="field"><label>Option D</label><input type="text" id="cbt-opt-d" required /></div>
        <div class="field"><label>Marks</label><input type="number" id="cbt-q-marks" value="1" min="0.5" step="0.5" /></div>
        <div class="field"><label>&nbsp;</label><button type="submit" class="btn btn-secondary">Add Question</button></div>
      </form>
    </div>

    <div class="panel-card rise-in">
      <div class="panel-header"><h3>CBT Tests &amp; Admin Lock / Activation Controls</h3></div>
      <div class="table-wrap">
        <table>
          <thead><tr><th>Title</th><th>Class</th><th>Questions</th><th>Active</th><th>Lock State</th><th>Admin Controls</th></tr></thead>
          <tbody>${testRows}</tbody>
        </table>
      </div>
    </div>

    <div class="panel-card rise-in">
      <div class="panel-header">
        <h3>CBT Submitted Results</h3>
        <button type="button" id="btn-refresh-cbt-results" class="btn btn-sm btn-secondary">Refresh Results</button>
      </div>
      <div class="form-grid-3">
        <div class="field"><label>Filter by Test</label><select id="cbt-res-test">${filterTestOptions}</select></div>
        <div class="field"><label>Filter by Class</label><select id="cbt-res-class">${filterClassOptions}</select></div>
        <div class="field"><label>&nbsp;</label><button type="button" id="btn-export-cbt-csv" class="btn btn-sm btn-ghost">Export Results CSV</button></div>
      </div>
      <div id="cbt-results-table-wrap"></div>
    </div>
  `;

  const renderCbtResultsTable = () => {
    const selectedTest = document.getElementById("cbt-res-test")?.value || "";
    const selectedClass = document.getElementById("cbt-res-class")?.value || "";
    const filtered = (state.cbtResults || []).filter((r) => {
      if (selectedTest && String(r.test_id) !== String(selectedTest)) return false;
      if (selectedClass && String(r.class_id) !== String(selectedClass)) return false;
      return true;
    });

    const rowsHtml = filtered
      .map(
        (r) => `
        <tr>
          <td><strong>${r.student_name}</strong> <small class="muted">(${r.admission_number})</small></td>
          <td>${r.class_name || "-"}</td>
          <td>${r.test_title} (${r.subject_name || ""})</td>
          <td><strong>${r.score_obtained} / ${r.total_marks}</strong></td>
          <td><strong>${r.percentage}%</strong></td>
          <td><span class="status-pill status-active">${r.status || "SUBMITTED"}</span></td>
        </tr>`
      )
      .join("");

    const wrap = document.getElementById("cbt-results-table-wrap");
    if (wrap) {
      wrap.innerHTML = `
        <div class="table-wrap" style="margin-top:1rem;">
          <table>
            <thead><tr><th>Student</th><th>Class</th><th>CBT Test</th><th>Score</th><th>Percentage</th><th>Status</th></tr></thead>
            <tbody>${rowsHtml || `<tr><td colspan="6">No CBT attempts recorded yet.</td></tr>`}</tbody>
          </table>
        </div>
      `;
    }
  };

  renderCbtResultsTable();
  document.getElementById("cbt-res-test")?.addEventListener("change", renderCbtResultsTable);
  document.getElementById("cbt-res-class")?.addEventListener("change", renderCbtResultsTable);
  document.getElementById("btn-refresh-cbt-results")?.addEventListener("click", async () => {
    try {
      const resp = await apiRequest("/cbt/results");
      state.cbtResults = resp?.results || [];
      renderCbtResultsTable();
      showToast("CBT results refreshed.");
    } catch (err) {
      showToast(err.message, "error");
    }
  });
  document.getElementById("btn-export-cbt-csv")?.addEventListener("click", () => {
    exportCsv(
      [
        ["Student", "Admission No", "Class", "Test", "Score", "Total Marks", "Percentage", "Status"],
        ...(state.cbtResults || []).map((r) => [
          r.student_name,
          r.admission_number,
          r.class_name,
          r.test_title,
          r.score_obtained,
          r.total_marks,
          `${r.percentage}%`,
          r.status,
        ]),
      ],
      "cbt-results.csv"
    );
  });

  document.getElementById("cbt-create-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      await apiRequest("/cbt/tests", {
        method: "POST",
        body: {
          title: document.getElementById("cbt-title").value,
          class_id: Number(document.getElementById("cbt-class").value),
          subject_id: Number(document.getElementById("cbt-subj").value),
          duration_minutes: Number(document.getElementById("cbt-dur").value),
          sync_target: document.getElementById("cbt-sync").value,
        },
      });
      showToast("CBT test created (Admin can now activate & unlock when exam starts).");
      await loadPortalData();
      renderCbtSection(outlet);
    } catch (err) {
      showToast(err.message, "error");
    }
  });

  document.getElementById("cbt-q-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      const testId = Number(document.getElementById("cbt-q-test").value);
      await apiRequest(`/cbt/tests/${testId}/questions`, {
        method: "POST",
        body: {
          question_order: 1,
          question_text: document.getElementById("cbt-q-text").value,
          option_a: document.getElementById("cbt-opt-a").value,
          option_b: document.getElementById("cbt-opt-b").value,
          option_c: document.getElementById("cbt-opt-c").value,
          option_d: document.getElementById("cbt-opt-d").value,
          correct_option: document.getElementById("cbt-q-ans").value,
          marks: Number(document.getElementById("cbt-q-marks").value),
        },
      });
      showToast("Question added to CBT test.");
      await loadPortalData();
      renderCbtSection(outlet);
    } catch (err) {
      showToast(err.message, "error");
    }
  });

  outlet.querySelectorAll("[data-cbt-act]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      try {
        await apiRequest(`/cbt/tests/${btn.getAttribute("data-cbt-act")}/admin-control`, {
          method: "POST",
          body: { is_active: btn.getAttribute("data-val") === "true" },
        });
        showToast("CBT activation updated.");
        await loadPortalData();
        renderCbtSection(outlet);
      } catch (err) {
        showToast(err.message, "error");
      }
    });
  });

  outlet.querySelectorAll("[data-cbt-lock]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      try {
        await apiRequest(`/cbt/tests/${btn.getAttribute("data-cbt-lock")}/admin-control`, {
          method: "POST",
          body: { is_locked: btn.getAttribute("data-val") === "true" },
        });
        showToast("CBT lock state updated.");
        await loadPortalData();
        renderCbtSection(outlet);
      } catch (err) {
        showToast(err.message, "error");
      }
    });
  });
}

function renderAcademicsSection(outlet) {
  const studentOptions = state.students.map((s) => `<option value="${s.id}">${s.full_name} (${s.admission_number})</option>`).join("");
  const classOptions = state.classes.map((c) => `<option value="${c.id}">${c.name}</option>`).join("");
  const subjectOptions = state.subjects.map((s) => `<option value="${s.id}">${s.name}</option>`).join("");

  outlet.innerHTML = `
    <div class="panel-card rise-in">
      <div class="panel-header"><h3>Enter Student Scores (1st CA / 2nd CA / Exam)</h3></div>
      <form id="score-form" class="form-grid-3">
        <div class="field"><label>Student</label><select id="sc-student">${studentOptions}</select></div>
        <div class="field"><label>Class</label><select id="sc-class">${classOptions}</select></div>
        <div class="field"><label>Subject</label><select id="sc-subj">${subjectOptions}</select></div>
        <div class="field"><label>1st CA</label><input type="number" id="sc-ca1" value="0" step="0.5" /></div>
        <div class="field"><label>2nd CA</label><input type="number" id="sc-ca2" value="0" step="0.5" /></div>
        <div class="field"><label>Exam</label><input type="number" id="sc-exam" value="0" step="0.5" /></div>
        <div class="field"><label>&nbsp;</label><button type="submit" class="btn btn-primary">Save Score</button></div>
      </form>
    </div>

    <div class="panel-card rise-in">
      <div class="panel-header"><h3>View &amp; Print Official Report Card (PDF / Print + CSV)</h3></div>
      <div class="form-grid-2">
        <div class="field"><label>Select Student</label><select id="rc-student-pick">${studentOptions}</select></div>
        <div class="field"><label>&nbsp;</label><button type="button" id="open-rc-btn" class="btn btn-secondary">Open Report Card</button></div>
      </div>
    </div>
  `;

  document.getElementById("score-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      await apiRequest("/scores", {
        method: "POST",
        body: {
          student_id: Number(document.getElementById("sc-student").value),
          class_id: Number(document.getElementById("sc-class").value),
          subject_id: Number(document.getElementById("sc-subj").value),
          ca1_score: Number(document.getElementById("sc-ca1").value),
          ca2_score: Number(document.getElementById("sc-ca2").value),
          exam_score: Number(document.getElementById("sc-exam").value),
        },
      });
      showToast("Score saved & graded.");
    } catch (err) {
      showToast(err.message, "error");
    }
  });

  document.getElementById("open-rc-btn").addEventListener("click", async () => {
    try {
      await openReportCardModal(Number(document.getElementById("rc-student-pick").value));
    } catch (err) {
      showToast(err.message, "error");
    }
  });
}

function renderBursarSection(outlet) {
  const studentOptions = state.students.map((s) => `<option value="${s.id}">${s.full_name} (${s.admission_number})</option>`).join("");
  const accounts = state.bursar?.accounts || [];
  const acctRows = accounts
    .map(
      (a) => `
      <tr>
        <td>${a.student_name} (${a.admission_number})</td>
        <td>₦${Number(a.total_payable || 0).toLocaleString()}</td>
        <td>₦${Number(a.amount_paid || 0).toLocaleString()}</td>
        <td><strong>₦${Number(a.balance_due || 0).toLocaleString()}</strong></td>
        <td>
          <button type="button" class="btn btn-sm btn-secondary" data-rem="${a.student_id}" data-ch="WHATSAPP">WhatsApp</button>
          <button type="button" class="btn btn-sm btn-ghost" data-rem="${a.student_id}" data-ch="SMS">SMS</button>
        </td>
      </tr>`
    )
    .join("");

  outlet.innerHTML = `
    <div class="panel-card rise-in">
      <div class="panel-header"><h3>Bursar: Set Student Bill &amp; Carry-Over / Discount</h3></div>
      <form id="fee-acct-form" class="form-grid-3">
        <div class="field"><label>Student</label><select id="fa-student">${studentOptions}</select></div>
        <div class="field"><label>Current Term Bill (₦)</label><input type="number" id="fa-bill" value="50000" /></div>
        <div class="field"><label>Balance Brought Forward (₦)</label><input type="number" id="fa-bf" value="0" /></div>
        <div class="field"><label>Scholarship / Discount (₦)</label><input type="number" id="fa-disc" value="0" /></div>
        <div class="field"><label>&nbsp;</label><button type="submit" class="btn btn-primary">Save Bill Account</button></div>
      </form>
    </div>

    <div class="panel-card rise-in">
      <div class="panel-header"><h3>Bursar: Record Installment / Fee Payment</h3></div>
      <form id="fee-pay-form" class="form-grid-3">
        <div class="field"><label>Student</label><select id="fp-student">${studentOptions}</select></div>
        <div class="field"><label>Amount Paid (₦)</label><input type="number" id="fp-amt" required /></div>
        <div class="field">
          <label>Method</label>
          <select id="fp-method"><option>Bank Transfer</option><option>Cash</option><option>POS</option></select>
        </div>
        <div class="field"><label>Teller / Ref No.</label><input type="text" id="fp-ref" /></div>
        <div class="field"><label>&nbsp;</label><button type="submit" class="btn btn-primary">Record Payment</button></div>
      </form>
    </div>

    <div class="panel-card rise-in">
      <div class="panel-header"><h3>Fee Accounts &amp; One-Click WhatsApp / SMS Reminders</h3></div>
      <div class="table-wrap">
        <table>
          <thead><tr><th>Student</th><th>Payable</th><th>Paid</th><th>Balance Due</th><th>Reminders</th></tr></thead>
          <tbody>${acctRows || `<tr><td colspan="5">No student fee accounts yet.</td></tr>`}</tbody>
        </table>
      </div>
    </div>
  `;

  document.getElementById("fee-acct-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      await apiRequest("/bursar/accounts", {
        method: "POST",
        body: {
          student_id: Number(document.getElementById("fa-student").value),
          current_term_bill: Number(document.getElementById("fa-bill").value),
          balance_brought_forward: Number(document.getElementById("fa-bf").value),
          discount_amount: Number(document.getElementById("fa-disc").value),
        },
      });
      showToast("Student fee account updated.");
      await loadPortalData();
      renderBursarSection(outlet);
    } catch (err) {
      showToast(err.message, "error");
    }
  });

  document.getElementById("fee-pay-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      const res = await apiRequest("/bursar/payments", {
        method: "POST",
        body: {
          student_id: Number(document.getElementById("fp-student").value),
          amount_paid: Number(document.getElementById("fp-amt").value),
          payment_method: document.getElementById("fp-method").value,
          reference_code: document.getElementById("fp-ref").value || null,
        },
      });
      showToast(`Payment recorded! Receipt: ${res.receipt_number}`);
      await loadPortalData();
      renderBursarSection(outlet);
    } catch (err) {
      showToast(err.message, "error");
    }
  });

  outlet.querySelectorAll("[data-rem]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      try {
        const res = await apiRequest("/bursar/reminders", {
          method: "POST",
          body: {
            student_id: Number(btn.getAttribute("data-rem")),
            channel: btn.getAttribute("data-ch"),
          },
        });
        const launchUrl = res.whatsapp_url || res.sms_url;
        if (launchUrl) window.open(launchUrl, "_blank", "noopener");
        showToast(`${res.channel} reminder prepared & logged.`);
      } catch (err) {
        showToast(err.message, "error");
      }
    });
  });
}

function renderVpConductSection(outlet) {
  const studentOptions = state.students.map((s) => `<option value="${s.id}">${s.full_name}</option>`).join("");
  const discRows = state.discipline
    .map((d) => `<tr><td>${d.incident_date}</td><td>${d.category} (${d.severity})</td><td>${d.description}</td><td>${d.status}</td></tr>`)
    .join("");
  const auditRows = state.auditLogs
    .map((a) => `<tr><td>${a.actor_role || "-"}</td><td><strong>${a.action}</strong></td><td>${a.details || ""}</td></tr>`)
    .join("");

  outlet.innerHTML = `
    <div class="panel-card rise-in">
      <div class="panel-header"><h3>VP Student Conduct &amp; Discipline Log</h3></div>
      <form id="disc-form" class="form-grid-3">
        <div class="field"><label>Student</label><select id="dc-stu">${studentOptions}</select></div>
        <div class="field"><label>Category</label><select id="dc-cat"><option>CONDUCT</option><option>PUNCTUALITY</option><option>COMMENDATION</option><option>COUNSELING</option></select></div>
        <div class="field"><label>Severity</label><select id="dc-sev"><option>MINOR</option><option>MODERATE</option><option>SEVERE</option><option>POSITIVE</option></select></div>
        <div class="field" style="grid-column: 1 / -1;"><label>Description / Action Taken</label><input type="text" id="dc-desc" required /></div>
        <div class="field"><button type="submit" class="btn btn-primary">Log Conduct Record</button></div>
      </form>
      <div class="table-wrap">
        <table><thead><tr><th>Date</th><th>Category</th><th>Details</th><th>Status</th></tr></thead><tbody>${discRows}</tbody></table>
      </div>
    </div>

    <div class="panel-card rise-in">
      <div class="panel-header"><h3>Audit Trail &amp; Activity Log</h3></div>
      <div class="table-wrap">
        <table><thead><tr><th>Role</th><th>Action</th><th>Details</th></tr></thead><tbody>${auditRows}</tbody></table>
      </div>
    </div>
  `;

  document.getElementById("disc-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      await apiRequest("/discipline", {
        method: "POST",
        body: {
          student_id: Number(document.getElementById("dc-stu").value),
          category: document.getElementById("dc-cat").value,
          severity: document.getElementById("dc-sev").value,
          description: document.getElementById("dc-desc").value,
        },
      });
      showToast("Conduct record saved.");
      await loadPortalData();
      renderVpConductSection(outlet);
    } catch (err) {
      showToast(err.message, "error");
    }
  });
}

function renderSchoolSubSection(outlet) {
  const s = state.school || {};
  const isOwner = isSuperAdminSession();
  const statusLabel = (s.license_status || "ACTIVE").toUpperCase();
  const expiryLabel = formatSubscriptionDate(s);
  const amountLabel = formatSchoolPrice(s);
  const defaultRenewAmt =
    s.billing_currency === "NGN" ? Number(s.annual_price_ngn || 300000) : Number(s.annual_price_usd || 300);

  if (!isOwner) {
    outlet.innerHTML = `
      <div class="panel-card rise-in">
        <div class="panel-header">
          <h3>Subscription Notice (Read-Only)</h3>
          <span class="status-pill ${statusLabel === "EXPIRED" || statusLabel === "SUSPENDED" ? "status-inactive" : "status-active"}">${statusLabel}</span>
        </div>
        <p class="muted">
          School: <strong>${s.name || DEFAULT_SCHOOL_NAME}</strong> · Plan: <strong>${s.subscription_plan || "ANNUAL"}</strong>
        </p>
        <div class="form-grid-3" style="margin-top:0.75rem;">
          <div class="panel-card" style="padding:0.85rem;">
            <small class="muted">Subscription Status</small>
            <div style="margin-top:0.25rem;"><strong>${statusLabel}</strong></div>
          </div>
          <div class="panel-card" style="padding:0.85rem;">
            <small class="muted">Subscription / Renewal Date</small>
            <div style="margin-top:0.25rem;"><strong>${expiryLabel}</strong></div>
          </div>
          <div class="panel-card" style="padding:0.85rem;">
            <small class="muted">Subscription Amount</small>
            <div style="margin-top:0.25rem;"><strong>${amountLabel}</strong></div>
          </div>
        </div>
        <p class="muted" style="margin-top:0.85rem;">
          Subscription editing, license renewal, and school record changes are handled exclusively by <strong>Super Admin</strong>.
        </p>
      </div>
    `;
    return;
  }

  outlet.innerHTML = `
    <div class="panel-card rise-in">
      <div class="panel-header"><h3>Super Admin: School Identity, Logo &amp; Term Settings</h3></div>
      <form id="branding-form" class="form-grid-2">
        <div class="field"><label>School Name</label><input type="text" id="br-name" value="${s.name || ""}" /></div>
        <div class="field"><label>Motto</label><input type="text" id="br-motto" value="${s.motto || ""}" /></div>
        <div class="field"><label>Address</label><input type="text" id="br-addr" value="${s.address || ""}" /></div>
        <div class="field"><label>Phone</label><input type="text" id="br-phone" value="${s.phone || ""}" /></div>
        <div class="field"><label>Session</label><input type="text" id="br-sess" value="${s.current_session || "2026/2027"}" /></div>
        <div class="field"><label>Term</label><input type="text" id="br-term" value="${s.current_term || "First Term"}" /></div>
        <div class="field"><label>Resumption Date</label><input type="text" id="br-res" value="${s.resumption_date || ""}" /></div>
        <div class="field"><label>Upload School Logo</label><input type="file" id="br-logo" accept="image/*" /></div>
        <div class="field"><button type="submit" class="btn btn-primary">Save School Details</button></div>
      </form>
    </div>

    <div class="panel-card rise-in">
      <div class="panel-header"><h3>Super Admin: Subscription &amp; License Renewal (${amountLabel})</h3></div>
      <p class="muted">
        Current Plan: <strong>${s.subscription_plan || "Annual Pro"}</strong> •
        Subscription Amount: <strong>${amountLabel}</strong> •
        Status: <strong>${statusLabel}</strong> •
        Subscription Date: <strong>${expiryLabel}</strong>
      </p>
      <form id="sub-renew-form" class="form-grid-3">
        <div class="field">
          <label>Renewal Period</label>
          <select id="sub-days">
            <option value="365">1 Year (365 Days)</option>
            <option value="730">2 Years (730 Days)</option>
            <option value="120">1 Term (120 Days)</option>
          </select>
        </div>
        <div class="field"><label>Payment Amount (${s.billing_currency || "NGN"})</label><input type="number" id="sub-amt" value="${defaultRenewAmt}" required /></div>
        <div class="field"><label>Payment Reference / Teller</label><input type="text" id="sub-ref" placeholder="TRF-2026-..." /></div>
        <div class="field"><label>&nbsp;</label><button type="submit" class="btn btn-primary">Save Subscription Renewal</button></div>
      </form>
    </div>
  `;

  document.getElementById("branding-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      const logoData = await readImageAsDataUrl(document.getElementById("br-logo"));
      const body = {
        name: document.getElementById("br-name").value,
        motto: document.getElementById("br-motto").value,
        address: document.getElementById("br-addr").value,
        phone: document.getElementById("br-phone").value,
        current_session: document.getElementById("br-sess").value,
        current_term: document.getElementById("br-term").value,
        resumption_date: document.getElementById("br-res").value,
      };
      if (logoData) body.logo_data = logoData;
      await apiRequest(`/schools/${s.id}/branding`, { method: "PUT", body });
      showToast("School details updated.");
      await loadPortalData();
      updateTopbarAndSubscription();
      renderSchoolSubSection(outlet);
    } catch (err) {
      showToast(err.message, "error");
    }
  });

  document.getElementById("sub-renew-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      const referenceCode = document.getElementById("sub-ref")?.value.trim() || "";
      const paymentAmount = Number(document.getElementById("sub-amt")?.value || defaultRenewAmt);

      const renewSchoolId = resolveCurrentSchoolId(typeof s !== "undefined" ? s?.id : null);
        if (!renewSchoolId) {
          showToast("No valid school selected for renewal.", "error");
          return;
        }
        await apiRequest(`/schools/${renewSchoolId}/subscription`, {
        method: "POST",
        body: {
          add_days: Number(document.getElementById("sub-days").value),
          payment_amount: paymentAmount,
          payment_method: "bank_transfer",
          reference_code: referenceCode || null,
          notes: null,
        },
      });

      showToast("Subscription renewed and license extended.");
      await loadPortalData();
      updateTopbarAndSubscription();
      renderSchoolSubSection(outlet);
    } catch (err) {
      showToast(err.message, "error");
    }
  });
}

async function renderStudentParentSection(outlet) {
  const st = state.session?.student || {};
  const testsHtml = (state.cbtTests || [])
    .map(
      (t) => `
        <div class="panel-card" style="margin-bottom:0.85rem;">
          <div class="panel-header">
            <div><strong>${t.title}</strong> <span class="muted">(${t.duration_minutes} mins · ${t.question_count} questions)</span></div>
            <button type="button" class="btn btn-sm btn-primary" data-take-cbt="${t.id}">Start CBT Exam</button>
          </div>
        </div>
      `
    )
    .join("");

  outlet.innerHTML = `
    <div class="panel-card rise-in">
      <div class="panel-header">
        <h3>Official Student Report Card</h3>
        <button type="button" id="stu-open-rc" class="btn btn-primary">View / Print / Export CSV</button>
      </div>
      <p class="muted">Student: <strong>${st.full_name || "Student"}</strong> · Admission No: <strong>${st.admission_number || "-"}</strong></p>
    </div>

    <div class="panel-card rise-in">
      <div class="panel-header"><h3>Available Active &amp; Unlocked CBT Exams</h3></div>
      ${testsHtml || `<p class="muted">No active, unlocked CBT exam available for your class right now.</p>`}
    </div>
  `;

  document.getElementById("stu-open-rc")?.addEventListener("click", () => {
    if (!st.id) {
      showToast("Student ID missing from session.", "error");
      return;
    }
    openReportCardModal(st.id).catch((err) => showToast(err.message, "error"));
  });

  outlet.querySelectorAll("[data-take-cbt]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const testId = Number(btn.getAttribute("data-take-cbt"));
      const testItem = (state.cbtTests || []).find((item) => Number(item.id) === testId);
      if (!testItem) {
        showToast("Selected CBT test was not found.", "error");
        return;
      }

      const schoolCode = state.session?.school?.school_code || state.session?.school?.code || state.school?.school_code || state.school?.code || "";
      const schoolId =
        st.school_id || state.session?.school?.id || state.school?.id || null;

      openModal({
        title: `CBT PIN Verification — ${testItem.title}`,
        html: `
          <form id="student-cbt-pin-form">
            <div class="form-group" style="margin-bottom:0.75rem;">
              <label for="cbt-verify-adm">Admission Number</label>
              <input
                id="cbt-verify-adm"
                name="admission_number"
                type="text"
                class="form-control"
                value="${st.admission_number || ""}"
                required
              />
            </div>
            <div class="form-group" style="margin-bottom:0.75rem;">
              <label for="cbt-verify-pin">CBT PIN</label>
              <input
                id="cbt-verify-pin"
                name="cbt_pin"
                type="password"
                class="form-control"
                placeholder="Enter CBT PIN"
                required
              />
            </div>
            <button type="submit" class="btn btn-primary btn-block">Verify PIN &amp; Start Exam</button>
          </form>
        `,
      });

      const pinForm = document.getElementById("student-cbt-pin-form");
      if (!pinForm) return;

      pinForm.addEventListener("submit", async (ev) => {
        ev.preventDefault();
        const admissionNumber = document.getElementById("cbt-verify-adm").value.trim();
        const cbtPin = document.getElementById("cbt-verify-pin").value.trim();

        try {
          const verifiedData = await apiRequest("/cbt/verify-pin", {
            method: "POST",
            auth: false,
            body: {
              school_code: schoolCode || null,
              school_id: schoolId,
              admission_number: admissionNumber,
              cbt_pin: cbtPin,
              test_id: testId,
            },
          });

          const activeTest = verifiedData.test || testItem;
          const questions = verifiedData.questions || testItem.questions || [];
          const verifiedStudentId = verifiedData.student?.id || st.id;

          const qHtml = questions
            .map(
              (q, idx) => `
                <div class="panel-card" style="margin-bottom:0.75rem;">
                  <p><strong>Q${idx + 1}.</strong> ${q.question_text} <small class="muted">(${q.marks} mk)</small></p>
                  ${["A", "B", "C", "D"]
                    .map(
                      (opt) => `
                        <label style="display:block;margin:4px 0;">
                          <input type="radio" name="cbt_q_${q.id}" value="${opt}" /> ${opt}. ${q["option_" + opt.toLowerCase()]}
                        </label>
                      `
                    )
                    .join("")}
                </div>
              `
            )
            .join("");

          openModal({
            title: `CBT Exam — ${activeTest.title}`,
            html: `
              <form id="student-cbt-submit-form">
                ${qHtml || "<p>No questions found.</p>"}
                <button type="submit" class="btn btn-primary btn-block">Submit CBT Exam</button>
              </form>
            `,
          });

          document
            .getElementById("student-cbt-submit-form")
            ?.addEventListener("submit", async (submitEv) => {
              submitEv.preventDefault();
              const answers = questions.map((q) => {
                const checked = document.querySelector(`input[name="cbt_q_${q.id}"]:checked`);
                return {
                  question_id: q.id,
                  selected_option: checked ? checked.value : null,
                };
              });

              try {
                const res = await apiRequest(`/cbt/tests/${activeTest.id}/submit`, {
                  method: "POST",
                  body: { student_id: verifiedStudentId, answers },
                });
                closeModal();
                showToast(
                  `Submitted! Score: ${res.score_obtained} / ${res.total_marks} (${res.percentage}%)`
                );
              } catch (err) {
                showToast(err.message, "error");
              }
            });
        } catch (err) {
          showToast(err.message, "error");
        }
      });
    });
  });
}

// --- Boot & Event Listeners ---
async function enterPortal() {
  document.getElementById("auth-view")?.classList.add("hidden");
  document.getElementById("portal-shell")?.classList.remove("hidden");
  if (isSuperAdminSession()) {
    state.activeTab = "owner_console";
  }
  updateTopbarAndSubscription();
  renderNav();
  await loadPortalData();
  if (typeof syncSuperSchoolSwitcher === "function") {
    await syncSuperSchoolSwitcher();
  }
  updateTopbarAndSubscription();
  renderNav();
  await renderActiveSection();
}

document.addEventListener("DOMContentLoaded", async () => {
  await hydratePublicSchool("AMANAH");

  const staffCodeInput = document.getElementById("login-school-code");
  const studentCodeInput = document.getElementById("student-school-code");
  staffCodeInput?.addEventListener("blur", () => hydratePublicSchool(staffCodeInput.value));
  studentCodeInput?.addEventListener("blur", () => hydratePublicSchool(studentCodeInput.value));

  document.querySelectorAll(".tab-pill").forEach((tab) => {
    tab.addEventListener("click", () => {
      document.querySelectorAll(".tab-pill").forEach((t) => t.classList.remove("active"));
      tab.classList.add("active");
      const mode = tab.getAttribute("data-auth-mode");
      document.getElementById("staff-login-form")?.classList.toggle("hidden", mode !== "staff");
      document.getElementById("student-login-form")?.classList.toggle("hidden", mode !== "student");
    });
  });

  document.getElementById("staff-login-form")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      state.session = await loginStaff({
        school_code: document.getElementById("login-school-code").value,
        identifier: document.getElementById("login-identifier").value,
        pin_or_password: document.getElementById("login-pin").value,
      });
      showToast(`Welcome, ${state.session.user.full_name}`);
      await enterPortal();
    } catch (err) {
      showToast(err.message, "error");
    }
  });

  document.getElementById("student-login-form")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      state.session = await loginStudentParent({
        school_code: document.getElementById("student-school-code").value,
        admission_number: document.getElementById("student-adm-no").value,
        result_pin: document.getElementById("student-result-pin").value || null,
      });
      showToast(`Welcome, ${state.session.student.full_name}`);
      await enterPortal();
    } catch (err) {
      showToast(err.message, "error");
    }
  });

  document.getElementById("logout-btn")?.addEventListener("click", () => {
    clearSession();
    state.session = null;
    state.activeTab = "overview";
    document.getElementById("portal-shell")?.classList.add("hidden");
    document.getElementById("auth-view")?.classList.remove("hidden");
  });

  document.getElementById("sidebar-toggle")?.addEventListener("click", () => {
    document.getElementById("sidebar")?.classList.toggle("open");
  });

  document.getElementById("modal-close-btn")?.addEventListener("click", closeModal);
  document.getElementById("modal-backdrop")?.addEventListener("click", (e) => {
    if (e.target.id === "modal-backdrop") closeModal();
  });
  document.getElementById("modal-print-btn")?.addEventListener("click", () => window.print());
  document.getElementById("modal-csv-btn")?.addEventListener("click", () => {
    exportCsv(state.latestCsvRows, state.latestCsvFilename);
  });

  const existingSession = loadSession();
  if (existingSession?.access_token) {
    state.session = existingSession;
    await enterPortal();
  }
});



async function syncSuperSchoolSwitcher() {
  bindSuperSchoolSwitcherListener();
  const sel = document.getElementById("super-school-switcher");
  if (!sel) return;
  const roleLabel = (document.getElementById("current-user-role")?.textContent || "").toLowerCase();
  const sessRole = String(state.session?.role || state.session?.user?.role || "").toLowerCase();
  const isSuper =
    (typeof isSuperAdminSession === "function" && isSuperAdminSession()) ||
    sessRole.includes("super") ||
    roleLabel.includes("super");

  if (!isSuper) {
    sel.classList.add("hidden");
    sel.style.setProperty("display", "none", "important");
    return;
  }

  sel.classList.remove("hidden");
  sel.hidden = false;
  sel.style.setProperty("display", "inline-block", "important");

  if (typeof refreshSchoolsForSwitcher === "function") {
    await refreshSchoolsForSwitcher(sel);
  }
}


function applySwitchedSchoolId(rawId) {
  if (_isSchoolSwitchBusy) return;
  _isSchoolSwitchBusy = true;
  setTimeout(() => { _isSchoolSwitchBusy = false; }, 150);
  const cleanId = rawId ? String(rawId).trim() : "";
  const numId = cleanId ? Number(cleanId) : null;
  try {
    if (cleanId) {
      localStorage.setItem("katheer_active_school_id", cleanId);
      localStorage.setItem("active_school_id", cleanId);
      sessionStorage.setItem("katheer_active_school_id", cleanId);
      sessionStorage.setItem("active_school_id", cleanId);
    } else {
      localStorage.removeItem("katheer_active_school_id");
      localStorage.removeItem("active_school_id");
      sessionStorage.removeItem("katheer_active_school_id");
      sessionStorage.removeItem("active_school_id");
    }
  } catch (_) {}

  if (typeof state === "object" && state) {
    state.activeSchoolId = numId;
    if (state.session && typeof state.session === "object") {
      state.session.school_id = numId;
      state.session.active_school_id = numId;
      if (state.session.user && typeof state.session.user === "object") {
        state.session.user.school_id = numId;
      }
    }
    const schools = Array.isArray(state.ownerSchools) ? state.ownerSchools : [];
    const found = schools.find((s) => String(s.id) === cleanId);
    if (found) {
      state.school = found;
      if (state.session) state.session.school = found;
    }
  }
}

function bindSuperSchoolSwitcherListener() {
  const sel = document.getElementById("super-school-switcher");
  if (!sel || sel.dataset.boundSwitch === "true") return;
  sel.dataset.boundSwitch = "true";
  sel.addEventListener("change", async (e) => {
    const chosen = e.target.value;
    applySwitchedSchoolId(chosen);
    try {
      if (typeof loadPortalData === "function") await loadPortalData();
      if (typeof updateTopbarAndSubscription === "function") updateTopbarAndSubscription();
      if (typeof renderNav === "function") renderNav();
      if (typeof renderActiveSection === "function") await renderActiveSection();
      const label = e.target.options[e.target.selectedIndex]?.textContent || "Default School";
      if (typeof showToast === "function") showToast(`Switched to ${label}`);
    } catch (err) {
      console.error("School switch error:", err);
      if (typeof showToast === "function") showToast(err?.message || "Failed to switch school", "error");
    }
  });
}

async function refreshSchoolsForSwitcher(selectEl = null) {
  const sel = selectEl || document.getElementById("super-school-switcher");
  if (!sel) return [];
  let schools = [];
  try {
    const res = await apiRequest("/schools");
    schools = Array.isArray(res) ? res : (res?.schools || []);
    state.ownerSchools = schools;
  } catch (_) {
    if (Array.isArray(state.ownerSchools)) {
      schools = state.ownerSchools;
    }
  }
  const currentVal = getActiveSchoolId() || String(state.session?.school_id || state.session?.user?.school_id || "");
  sel.innerHTML = `<option value="">Default Session School</option>` + schools.map(
    (s) => `<option value="${s.id}" ${String(s.id) === String(currentVal) ? "selected" : ""}>${s.name} (${s.school_code})</option>`
  ).join("");
  return schools;
}


function resolveCurrentSchoolId(fallbackId = null) {
  const candidates = [
    fallbackId,
    getActiveSchoolId(),
    state.school?.id,
    state.session?.school_id,
    state.session?.user?.school_id,
  ];
  for (const val of candidates) {
    if (val !== undefined && val !== null && String(val).trim() !== "" && String(val) !== "undefined") {
      return String(val);
    }
  }
  return "";
}
