import { apiRequest, getToken, downloadCsv } from "./api.js";
import { loginUser, getCurrentUser, checkParentResult, logoutUser } from "./auth.js";

const el = (id) => document.getElementById(id);

const state = {
  user: null,
  portalInfo: null,
  adminData: null,
  teacherData: null,
  reviewRows: [],
  teacherRows: [],
};

function showToast(msg) {
  const t = el("toast");
  if (!t) return;
  t.textContent = msg;
  t.classList.remove("hidden");
  clearTimeout(window.__toastTimer);
  window.__toastTimer = setTimeout(() => t.classList.add("hidden"), 3500);
}

function formatDate(isoStr) {
  if (!isoStr) return "Active";
  const d = new Date(isoStr.endsWith("Z") ? isoStr : `${isoStr}Z`);
  return d.toLocaleString();
}

function showView(viewId) {
  ["auth-view", "admin-view", "teacher-view"].forEach((id) => {
    const node = el(id);
    if (node) node.classList.toggle("hidden", id !== viewId);
  });
}

function renderGradingChips(containerId, rules) {
  const box = el(containerId);
  if (!box) return;
  box.innerHTML = "";
  (rules || []).forEach((r) => {
    const span = document.createElement("span");
    span.className = "chip";
    span.textContent = `${r.grade}: ${r.min_score}–${r.max_score} (${r.remark})`;
    box.appendChild(span);
  });
}

async function refreshPortalHeader() {
  try {
    const info = await apiRequest("/api/portal/info");
    state.portalInfo = info;

    el("auth-school-name").textContent = info.school_name;
    el("auth-school-motto").textContent = info.school_motto || "";
    el("portal-subtitle").textContent = info.session_term;

    const pill = el("lock-status-pill");
    if (info.results_locked) {
      pill.textContent = "Results Locked by Admin";
      pill.className = "pill pill-locked";
    } else {
      pill.textContent = "Results Open";
      pill.className = "pill pill-open";
    }

    const termSelect = el("parent-term-select");
    if (termSelect) {
      termSelect.innerHTML = "";
      (info.terms || [info.session_term]).forEach((t) => {
        const opt = document.createElement("option");
        opt.value = t;
        opt.textContent = t;
        if (t === info.session_term) opt.selected = true;
        termSelect.appendChild(opt);
      });
    }
  } catch (err) {
    console.error("Portal info error:", err);
  }
}

async function enterPortal(user) {
  state.user = user;
  if (user.role === "admin") {
    showView("admin-view");
    el("admin-user-label").textContent = `${user.full_name} (${user.staff_id})`;
    await loadAdminDashboard();
  } else {
    showView("teacher-view");
    el("teacher-user-label").textContent = `${user.full_name} (${user.staff_id})`;
    await loadTeacherDashboard();
  }
}

// ==================== PARENT RESULT RENDERING (ZERO BLINK) ====================
function renderParentResult(data) {
  el("res-school-name").textContent = data.school?.name || "SCHOOL";
  el("res-school-motto").textContent = data.school?.motto || "";
  el("res-school-meta").textContent = [data.school?.address, data.school?.contact].filter(Boolean).join(" • ");
  el("res-session-term").textContent = `${data.session_term} • Official Terminal Report`;

  el("res-student-name").textContent = data.student.full_name;
  el("res-admission-no").textContent = data.student.admission_no;
  el("res-class-name").textContent = [data.student.section, data.student.class_name].filter(Boolean).join(" - ");
  el("res-gender").textContent = data.student.gender;
  el("res-guardian").textContent = data.student.guardian_name || "-";
  el("res-pin-left").textContent = data.pin_remaining_uses;

  const tbody = el("res-scores-tbody");
  tbody.innerHTML = "";

  if (!data.scores || data.scores.length === 0) {
    tbody.innerHTML = `<tr><td colspan="8">No subject scores recorded for ${data.session_term} yet.</td></tr>`;
  } else {
    data.scores.forEach((s) => {
      const tr = document.createElement("tr");
      tr.innerHTML = `
        <td><strong>${s.subject}</strong></td>
        <td>${s.ca1}</td>
        <td>${s.ca2}</td>
        <td>${s.exam}</td>
        <td><strong>${s.total}</strong></td>
        <td><strong>${s.grade}</strong></td>
        <td>${s.remark}</td>
        <td>${s.teacher_comment || "-"}</td>
      `;
      tbody.appendChild(tr);
    });
  }

  el("res-subj-count").textContent = data.summary.subjects_count;
  el("res-grand-total").textContent = data.summary.grand_total;
  el("res-average").textContent = `${data.summary.average}%`;
  el("res-position").textContent = data.summary.position || "-";
  el("res-overall-grade").textContent = `${data.summary.overall_grade} (${data.summary.overall_remark})`;

  el("res-form-remark").textContent = data.summary.form_teacher_remark || "No form teacher remark recorded.";
  el("res-principal-remark").textContent = data.summary.principal_remark || "No principal remark recorded.";

  renderGradingChips("res-grading-key", data.grading_scale);

  el("parent-result-card").classList.remove("hidden");
  el("parent-result-card").scrollIntoView({ behavior: "smooth" });
}

// ==================== ADMIN DASHBOARD ====================
async function loadAdminDashboard() {
  const [overview, teachers, classes, subjects, assignments, students, pins, attendance] = await Promise.all([
    apiRequest("/api/admin/overview"),
    apiRequest("/api/admin/teachers"),
    apiRequest("/api/admin/classes"),
    apiRequest("/api/admin/subjects"),
    apiRequest("/api/admin/assignments"),
    apiRequest("/api/admin/students"),
    apiRequest("/api/admin/pins"),
    apiRequest("/api/admin/attendance"),
  ]);

  state.adminData = { overview, teachers, classes, subjects, assignments, students, pins, attendance };

  el("admin-school-title").textContent = overview.settings.school_name;
  el("admin-active-term").textContent = overview.settings.session_term;

  el("stat-teachers").textContent = overview.counts.teachers;
  el("stat-students").textContent = overview.counts.students;
  el("stat-classes").textContent = overview.counts.classes;
  el("stat-subjects").textContent = overview.counts.subjects;
  el("stat-pins").textContent = overview.counts.active_pins;

  // Global Results Lock Button
  const lockBtn = el("toggle-lock-btn");
  lockBtn.dataset.locked = overview.settings.results_locked ? "true" : "false";
  lockBtn.textContent = overview.settings.results_locked ? "Unlock Results Now" : "Lock Results";
  lockBtn.className = overview.settings.results_locked ? "btn btn-primary" : "btn btn-warning";

  // Grading Scale Lock Button
  const gLockBtn = el("toggle-grading-lock-btn");
  gLockBtn.dataset.locked = overview.settings.grading_locked ? "true" : "false";
  gLockBtn.textContent = overview.settings.grading_locked ? "Unlock Grading Scale" : "Lock Grading Scale";

  // Settings Form
  el("set-school-name").value = overview.settings.school_name;
  el("set-school-motto").value = overview.settings.school_motto || "";
  el("set-school-address").value = overview.settings.school_address || "";
  el("set-school-contact").value = overview.settings.school_contact || "";
  el("set-session-term").value = overview.settings.session_term;
  el("set-lock-message").value = overview.settings.lock_message;

  // Terms Chips & PIN Term Selector
  const termChips = el("terms-list-chips");
  termChips.innerHTML = "";
  const pinTermSel = el("pin-term-select");
  pinTermSel.innerHTML = "";

  overview.terms.forEach((t) => {
    const chip = document.createElement("span");
    chip.className = `chip ${t.is_active ? "chip-active" : ""}`;
    chip.textContent = t.is_active ? `${t.label} (Active)` : t.label;
    termChips.appendChild(chip);

    const opt = document.createElement("option");
    opt.value = t.label;
    opt.textContent = t.label;
    if (t.is_active) opt.selected = true;
    pinTermSel.appendChild(opt);
  });

  // Classes Table & Selects
  const clsBody = el("classes-tbody");
  clsBody.innerHTML = "";
  const assignClsSel = el("assign-class-select");
  const stuClsSel = el("stu-class-select");
  const revClsSel = el("review-class-select");
  [assignClsSel, stuClsSel, revClsSel].forEach((s) => (s.innerHTML = `<option value="">Select Class...</option>`));

  classes.forEach((c) => {
    const tr = document.createElement("tr");
    tr.innerHTML = `<td>${c.section}</td><td><strong>${c.name}</strong></td><td>${c.student_count}</td>`;
    clsBody.appendChild(tr);

    [assignClsSel, stuClsSel, revClsSel].forEach((sel) => {
      const opt = document.createElement("option");
      opt.value = c.id;
      opt.textContent = `${c.name} (${c.section})`;
      sel.appendChild(opt);
    });
  });

  // Subjects Table & Datalist
  const subBody = el("subjects-tbody");
  subBody.innerHTML = "";
  const subList = el("subjects-datalist");
  subList.innerHTML = "";
  subjects.forEach((s) => {
    const tr = document.createElement("tr");
    tr.innerHTML = `<td>${s.code || "-"}</td><td><strong>${s.name}</strong></td>`;
    subBody.appendChild(tr);

    const opt = document.createElement("option");
    opt.value = s.name;
    subList.appendChild(opt);
  });

  // Teachers Table & Select
  const tchBody = el("teachers-tbody");
  tchBody.innerHTML = "";
  const tchSelect = el("assign-teacher-select");
  tchSelect.innerHTML = `<option value="">Select Teacher...</option>`;
  teachers.forEach((t) => {
    const assignedText = t.assignments.map((a) => `${a.class_name} (${a.subject})`).join(", ") || "None";
    const tr = document.createElement("tr");
    tr.innerHTML = `
      <td><strong>${t.staff_id}</strong></td>
      <td>${t.full_name}</td>
      <td>${t.phone || "-"}</td>
      <td>${assignedText}</td>
      <td><button type="button" class="btn btn-danger btn-sm del-tch-btn" data-id="${t.id}">Remove</button></td>
    `;
    tchBody.appendChild(tr);

    const opt = document.createElement("option");
    opt.value = t.id;
    opt.textContent = `${t.full_name} (${t.staff_id})`;
    tchSelect.appendChild(opt);
  });

  // Assignments Table
  const assignBody = el("assignments-tbody");
  assignBody.innerHTML = "";
  assignments.forEach((a) => {
    const tr = document.createElement("tr");
    tr.innerHTML = `
      <td>${a.teacher_name} (${a.staff_id})</td>
      <td>${a.section}</td>
      <td><strong>${a.class_name}</strong></td>
      <td>${a.subject}</td>
      <td><button type="button" class="btn btn-danger btn-sm del-assign-btn" data-id="${a.id}">Unassign</button></td>
    `;
    assignBody.appendChild(tr);
  });

  // Students Table + PIN Select + Remark Select
  const stuBody = el("students-tbody");
  stuBody.innerHTML = "";
  const pinStuSel = el("pin-student-select");
  const remStuSel = el("remark-student-select");
  pinStuSel.innerHTML = `<option value="">Select Student for PIN...</option>`;
  remStuSel.innerHTML = `<option value="">Select Student for Remark...</option>`;

  students.forEach((s) => {
    const feeBadge = s.fee_cleared
      ? `<span class="pill pill-open">Cleared</span>`
      : `<span class="pill pill-locked">Pending</span>`;

    const tr = document.createElement("tr");
    tr.innerHTML = `
      <td><strong>${s.admission_no}</strong></td>
      <td>${s.full_name}</td>
      <td>${s.class_name}</td>
      <td>${s.gender}</td>
      <td>${s.guardian_name || "-"}</td>
      <td>${feeBadge}</td>
      <td class="action-group">
        <button type="button" class="btn btn-outline btn-sm toggle-fee-btn" data-id="${s.id}" data-cleared="${s.fee_cleared ? "true" : "false"}">
          ${s.fee_cleared ? "Mark Pending" : "Mark Cleared"}
        </button>
        <button type="button" class="btn btn-danger btn-sm del-stu-btn" data-id="${s.id}">Delete</button>
      </td>
    `;
    stuBody.appendChild(tr);

    const label = `${s.full_name} (${s.admission_no} • ${s.class_name})`;
    const opt1 = document.createElement("option");
    opt1.value = s.id;
    opt1.textContent = label;
    pinStuSel.appendChild(opt1);

    const opt2 = document.createElement("option");
    opt2.value = s.id;
    opt2.textContent = label;
    remStuSel.appendChild(opt2);
  });

  // PINs Table (with Rotate & Revoke/Activate)
  const pinBody = el("pins-tbody");
  pinBody.innerHTML = "";
  pins.forEach((p) => {
    const statusBadge = p.is_active
      ? `<span class="pill pill-open">Active</span>`
      : `<span class="pill pill-locked">Revoked</span>`;

    const tr = document.createElement("tr");
    tr.innerHTML = `
      <td><strong>${p.pin_code}</strong></td>
      <td>${p.admission_no}</td>
      <td>${p.student_name}</td>
      <td>${p.class_name}</td>
      <td>${p.session_term}</td>
      <td>${p.uses_count} / ${p.max_uses}</td>
      <td>${statusBadge}</td>
      <td class="action-group">
        <button type="button" class="btn btn-outline btn-sm pin-act-btn" data-id="${p.id}" data-act="rotate">Rotate PIN</button>
        <button type="button" class="btn btn-danger btn-sm pin-act-btn" data-id="${p.id}" data-act="${p.is_active ? "revoke" : "activate"}">
          ${p.is_active ? "Revoke" : "Activate"}
        </button>
      </td>
    `;
    pinBody.appendChild(tr);
  });

  // Grading Scale Table
  const gBody = el("grading-scale-tbody");
  gBody.innerHTML = "";
  const disabledAttr = overview.settings.grading_locked ? "disabled" : "";
  overview.grading_scale.forEach((r) => {
    const tr = document.createElement("tr");
    tr.innerHTML = `
      <td><input type="text" class="g-grade score-input" value="${r.grade}" ${disabledAttr} /></td>
      <td><input type="number" class="g-min score-input" step="0.01" min="0" max="100" value="${r.min_score}" ${disabledAttr} /></td>
      <td><input type="number" class="g-max score-input" step="0.01" min="0" max="100" value="${r.max_score}" ${disabledAttr} /></td>
      <td><input type="text" class="g-remark" value="${r.remark}" ${disabledAttr} /></td>
    `;
    gBody.appendChild(tr);
  });

  // Attendance Logs Table
  const attBody = el("admin-attendance-tbody");
  attBody.innerHTML = "";
  attendance.forEach((l) => {
    const tr = document.createElement("tr");
    tr.innerHTML = `
      <td>${l.teacher_name} (${l.staff_id})</td>
      <td><strong>${l.log_type.toUpperCase()}</strong></td>
      <td>${l.class_name ? `${l.class_name} • ${l.subject}` : "School Premises"}</td>
      <td>${formatDate(l.sign_in_time)}</td>
      <td>${formatDate(l.sign_out_time)}</td>
      <td>${l.note || "-"}</td>
    `;
    attBody.appendChild(tr);
  });
}

async function loadAdminReviewSheet() {
  const classId = el("review-class-select").value;
  const subject = el("review-subject-input").value.trim();
  if (!classId || !subject) {
    showToast("Select a class and subject first.");
    return;
  }

  const res = await apiRequest(`/api/admin/results-review?class_id=${classId}&subject=${encodeURIComponent(subject)}`);
  state.reviewRows = res.rows || [];
  const tbody = el("admin-review-tbody");
  tbody.innerHTML = "";

  if (state.reviewRows.length === 0) {
    tbody.innerHTML = `<tr><td colspan="9">No student records found for this selection.</td></tr>`;
    return;
  }

  state.reviewRows.forEach((r) => {
    const tr = document.createElement("tr");
    tr.innerHTML = `
      <td><strong>${r.admission_no}</strong></td>
      <td>${r.full_name}</td>
      <td>${r.ca1}</td>
      <td>${r.ca2}</td>
      <td>${r.exam}</td>
      <td><strong>${r.total}</strong></td>
      <td><strong>${r.grade}</strong></td>
      <td>${r.remark}</td>
      <td>${r.teacher_comment || "-"}</td>
    `;
    tbody.appendChild(tr);
  });
}

// ==================== TEACHER DASHBOARD ====================
async function loadTeacherDashboard() {
  const data = await apiRequest("/api/teacher/dashboard");
  state.teacherData = data;

  el("teacher-term-label").textContent = data.session_term;
  const lockBadge = el("teacher-lock-badge");
  if (data.results_locked) {
    lockBadge.textContent = "Results Locked (Read-Only)";
    lockBadge.className = "pill pill-locked";
  } else {
    lockBadge.textContent = "Results Open for Entry";
    lockBadge.className = "pill pill-open";
  }

  el("teacher-lock-warning").classList.toggle("hidden", !data.results_locked);
  el("save-scores-btn").disabled = data.results_locked;

  renderGradingChips("teacher-grading-key", data.grading_scale);

  // School Clock Status
  const schInBtn = el("school-signin-btn");
  const schOutBtn = el("school-signout-btn");
  if (data.active_school_session) {
    el("school-clock-status").textContent = `Signed IN to school since ${formatDate(data.active_school_session.sign_in_time)}`;
    schInBtn.classList.add("hidden");
    schOutBtn.classList.remove("hidden");
    schOutBtn.dataset.logId = data.active_school_session.id;
  } else {
    el("school-clock-status").textContent = "Status: Not signed in to school.";
    schInBtn.classList.remove("hidden");
    schOutBtn.classList.add("hidden");
  }

  // Class Clock Status
  const clsInBtn = el("class-signin-btn");
  const clsOutBtn = el("class-signout-btn");
  if (data.active_class_session) {
    el("class-clock-status").textContent = `Inside ${data.active_class_session.class_name} (${data.active_class_session.subject}) since ${formatDate(data.active_class_session.sign_in_time)}`;
    clsInBtn.classList.add("hidden");
    clsOutBtn.classList.remove("hidden");
    clsOutBtn.dataset.logId = data.active_class_session.id;
  } else {
    el("class-clock-status").textContent = "Status: Not currently inside a class session.";
    clsInBtn.classList.remove("hidden");
    clsOutBtn.classList.add("hidden");
  }

  // Assignments Dropdowns
  const classSignSel = el("class-signin-select");
  const scoreAssignSel = el("teacher-assignment-select");
  classSignSel.innerHTML = "";
  scoreAssignSel.innerHTML = "";

  if (!data.assignments || data.assignments.length === 0) {
    classSignSel.innerHTML = `<option value="">No assigned classes</option>`;
    scoreAssignSel.innerHTML = `<option value="">No assigned classes</option>`;
    el("teacher-scores-tbody").innerHTML = `<tr><td colspan="9">No classes or subjects assigned to your account yet.</td></tr>`;
  } else {
    data.assignments.forEach((a) => {
      const label = `${a.class_name} — ${a.subject}`;
      const opt1 = document.createElement("option");
      opt1.value = JSON.stringify({ class_name: a.class_name, subject: a.subject });
      opt1.textContent = label;
      classSignSel.appendChild(opt1);

      const opt2 = document.createElement("option");
      opt2.value = JSON.stringify({ class_id: a.class_id, subject: a.subject });
      opt2.textContent = label;
      scoreAssignSel.appendChild(opt2);
    });
    await loadTeacherScoreSheet();
  }

  // Personal Attendance Logs
  const logsBody = el("teacher-logs-tbody");
  logsBody.innerHTML = "";
  (data.attendance_logs || []).forEach((l) => {
    const tr = document.createElement("tr");
    tr.innerHTML = `
      <td><strong>${l.log_type.toUpperCase()}</strong></td>
      <td>${l.class_name ? `${l.class_name} (${l.subject})` : "School Premises"}</td>
      <td>${formatDate(l.sign_in_time)}</td>
      <td>${formatDate(l.sign_out_time)}</td>
      <td>${l.note || "-"}</td>
    `;
    logsBody.appendChild(tr);
  });
}

async function loadTeacherScoreSheet() {
  const raw = el("teacher-assignment-select").value;
  if (!raw) return;
  const { class_id, subject } = JSON.parse(raw);

  const res = await apiRequest(`/api/teacher/class-scores?class_id=${class_id}&subject=${encodeURIComponent(subject)}`);
  state.teacherRows = res.students || [];
  const tbody = el("teacher-scores-tbody");
  tbody.innerHTML = "";

  if (state.teacherRows.length === 0) {
    tbody.innerHTML = `<tr><td colspan="9">No students enrolled in this class yet.</td></tr>`;
    return;
  }

  const locked = Boolean(state.teacherData?.results_locked);
  const dis = locked ? "disabled" : "";

  state.teacherRows.forEach((st) => {
    const tr = document.createElement("tr");
    tr.dataset.studentId = st.student_id;
    tr.innerHTML = `
      <td><strong>${st.admission_no}</strong></td>
      <td>${st.full_name}</td>
      <td><input type="number" class="score-input ca1-in" min="0" max="20" step="0.5" value="${st.ca1}" ${dis} /></td>
      <td><input type="number" class="score-input ca2-in" min="0" max="20" step="0.5" value="${st.ca2}" ${dis} /></td>
      <td><input type="number" class="score-input exam-in" min="0" max="60" step="0.5" value="${st.exam}" ${dis} /></td>
      <td class="row-total"><strong>${st.total}</strong></td>
      <td class="row-grade">${st.grade}</td>
      <td class="row-remark">${st.remark}</td>
      <td><input type="text" class="comment-input t-comment" value="${st.teacher_comment || ""}" placeholder="Remark..." ${dis} /></td>
    `;
    tbody.appendChild(tr);
  });
}

// ==================== EVENT LISTENERS ====================
function bindEvents() {
  // Auth Mode Tabs
  el("mode-staff-btn")?.addEventListener("click", () => {
    el("mode-staff-btn").classList.add("active");
    el("mode-parent-btn").classList.remove("active");
    el("login-form").classList.remove("hidden");
    el("parent-lookup-form").classList.add("hidden");
  });

  el("mode-parent-btn")?.addEventListener("click", () => {
    el("mode-parent-btn").classList.add("active");
    el("mode-staff-btn").classList.remove("active");
    el("parent-lookup-form").classList.remove("hidden");
    el("login-form").classList.add("hidden");
  });

  // Login
  el("login-form")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    el("login-error").textContent = "";
    try {
      const res = await loginUser(el("login-username").value.trim(), el("login-password").value);
      const me = res.user || (await getCurrentUser());
      await enterPortal(me);
      showToast(`Signed in as ${me.full_name}`);
    } catch (err) {
      el("login-error").textContent = err.message || "Sign-in failed.";
    }
  });

  // Parent Result Lookup
  el("parent-lookup-form")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    el("parent-lookup-error").textContent = "";
    try {
      const data = await checkParentResult(
        el("parent-student-id").value.trim(),
        el("parent-pin").value.trim(),
        el("parent-term-select")?.value || ""
      );
      renderParentResult(data);
      showToast("Official result loaded.");
    } catch (err) {
      el("parent-result-card").classList.add("hidden");
      el("parent-lookup-error").textContent = err.message || "Could not load result.";
    }
  });

  el("print-result-btn")?.addEventListener("click", () => window.print());
  el("close-result-btn")?.addEventListener("click", () => el("parent-result-card").classList.add("hidden"));

  // Logout
  document.querySelectorAll(".logout-btn").forEach((btn) => {
    btn.addEventListener("click", async () => {
      logoutUser();
      state.user = null;
      showView("auth-view");
      await refreshPortalHeader();
      showToast("Logged out.");
    });
  });

  // Admin Sub-Tabs
  document.querySelectorAll(".nav-pill").forEach((pill) => {
    pill.addEventListener("click", () => {
      document.querySelectorAll(".nav-pill").forEach((p) => p.classList.remove("active"));
      pill.classList.add("active");
      const target = pill.dataset.adminTab;
      document.querySelectorAll(".admin-panel").forEach((panel) => {
        panel.classList.toggle("hidden", panel.id !== target);
      });
    });
  });

  // Lock / Unlock Results
  el("toggle-lock-btn")?.addEventListener("click", async () => {
    const locked = el("toggle-lock-btn").dataset.locked === "true";
    try {
      await apiRequest("/api/admin/settings", {
        method: "PUT",
        body: JSON.stringify({ results_locked: !locked }),
      });
      await loadAdminDashboard();
      await refreshPortalHeader();
      showToast(!locked ? "Results are now LOCKED." : "Results are now UNLOCKED.");
    } catch (err) {
      showToast(err.message);
    }
  });

  // Lock / Unlock Grading Scale
  el("toggle-grading-lock-btn")?.addEventListener("click", async () => {
    const gLocked = el("toggle-grading-lock-btn").dataset.locked === "true";
    try {
      await apiRequest("/api/admin/settings", {
        method: "PUT",
        body: JSON.stringify({ grading_locked: !gLocked }),
      });
      await loadAdminDashboard();
      showToast(!gLocked ? "Grading scale locked." : "Grading scale unlocked.");
    } catch (err) {
      showToast(err.message);
    }
  });

  // Save Grading Scale
  el("save-grading-btn")?.addEventListener("click", async () => {
    const rows = Array.from(el("grading-scale-tbody").querySelectorAll("tr"));
    const rules = rows.map((tr, idx) => ({
      grade: tr.querySelector(".g-grade").value.trim(),
      min_score: Number(tr.querySelector(".g-min").value || 0),
      max_score: Number(tr.querySelector(".g-max").value || 0),
      remark: tr.querySelector(".g-remark").value.trim(),
      sort_order: idx + 1,
    }));

    try {
      const res = await apiRequest("/api/admin/grading-scale", {
        method: "PUT",
        body: JSON.stringify({ rules }),
      });
      showToast(res.message);
      await loadAdminDashboard();
    } catch (err) {
      showToast(err.message);
    }
  });

  // Add Term
  el("add-term-form")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      const res = await apiRequest("/api/admin/terms", {
        method: "POST",
        body: JSON.stringify({
          label: el("term-label-input").value.trim(),
          set_active: el("term-set-active").checked,
        }),
      });
      e.target.reset();
      showToast(res.message);
      await loadAdminDashboard();
      await refreshPortalHeader();
    } catch (err) {
      showToast(err.message);
    }
  });

  // Add Class
  el("add-class-form")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      const res = await apiRequest("/api/admin/classes", {
        method: "POST",
        body: JSON.stringify({
          section: el("cls-section").value,
          name: el("cls-name").value.trim(),
        }),
      });
      e.target.reset();
      showToast(res.message);
      await loadAdminDashboard();
    } catch (err) {
      showToast(err.message);
    }
  });

  // Add Subject
  el("add-subject-form")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      const res = await apiRequest("/api/admin/subjects", {
        method: "POST",
        body: JSON.stringify({
          name: el("sub-name").value.trim(),
          code: el("sub-code").value.trim(),
        }),
      });
      e.target.reset();
      showToast(res.message);
      await loadAdminDashboard();
    } catch (err) {
      showToast(err.message);
    }
  });

  // Add Teacher
  el("add-teacher-form")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      const res = await apiRequest("/api/admin/teachers", {
        method: "POST",
        body: JSON.stringify({
          staff_id: el("tch-staff-id").value.trim(),
          full_name: el("tch-name").value.trim(),
          phone: el("tch-phone").value.trim(),
          email: el("tch-email").value.trim(),
          password: el("tch-password").value,
        }),
      });
      e.target.reset();
      showToast(res.message);
      await loadAdminDashboard();
    } catch (err) {
      showToast(err.message);
    }
  });

  // Assign Teacher
  el("assign-teacher-form")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      const res = await apiRequest("/api/admin/assignments", {
        method: "POST",
        body: JSON.stringify({
          teacher_id: Number(el("assign-teacher-select").value),
          class_id: Number(el("assign-class-select").value),
          subject: el("assign-subject-input").value.trim(),
        }),
      });
      e.target.reset();
      showToast(res.message);
      await loadAdminDashboard();
    } catch (err) {
      showToast(err.message);
    }
  });

  // Add Student
  el("add-student-form")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      const res = await apiRequest("/api/admin/students", {
        method: "POST",
        body: JSON.stringify({
          admission_no: el("stu-adm").value.trim(),
          full_name: el("stu-name").value.trim(),
          gender: el("stu-gender").value,
          class_id: Number(el("stu-class-select").value),
          guardian_name: el("stu-guardian").value.trim(),
          guardian_phone: el("stu-phone").value.trim(),
          fee_cleared: el("stu-fee-cleared").value === "true",
        }),
      });
      e.target.reset();
      showToast(res.message);
      await loadAdminDashboard();
    } catch (err) {
      showToast(err.message);
    }
  });

  // Generate PIN
  el("generate-pin-form")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      const res = await apiRequest("/api/admin/pins", {
        method: "POST",
        body: JSON.stringify({
          student_id: Number(el("pin-student-select").value),
          session_term: el("pin-term-select").value,
          max_uses: Number(el("pin-max-uses").value) || 10,
        }),
      });
      const banner = el("latest-pin-banner");
      banner.textContent = `Generated PIN for ${res.student_name} (${res.admission_no}, ${res.session_term}): ${res.pin_code}`;
      banner.classList.remove("hidden");
      showToast("Result PIN generated!");
      await loadAdminDashboard();
    } catch (err) {
      showToast(err.message);
    }
  });

  // Save Term Remarks
  el("term-remark-form")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      const res = await apiRequest("/api/admin/term-remarks", {
        method: "POST",
        body: JSON.stringify({
          student_id: Number(el("remark-student-select").value),
          form_teacher_remark: el("form-teacher-remark-input").value.trim(),
          principal_remark: el("principal-remark-input").value.trim(),
        }),
      });
      e.target.reset();
      showToast(res.message);
    } catch (err) {
      showToast(err.message);
    }
  });

  // Save Portal Settings
  el("settings-form")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      await apiRequest("/api/admin/settings", {
        method: "PUT",
        body: JSON.stringify({
          school_name: el("set-school-name").value.trim(),
          school_motto: el("set-school-motto").value.trim(),
          school_address: el("set-school-address").value.trim(),
          school_contact: el("set-school-contact").value.trim(),
          active_session_term: el("set-session-term").value.trim(),
          lock_message: el("set-lock-message").value.trim(),
        }),
      });
      showToast("Portal settings saved.");
      await loadAdminDashboard();
      await refreshPortalHeader();
    } catch (err) {
      showToast(err.message);
    }
  });

  // Delegated Admin Actions (Delete, Fee Toggle, PIN Rotate/Revoke)
  document.body.addEventListener("click", async (e) => {
    const btn = e.target;
    if (btn.classList.contains("del-tch-btn")) {
      await apiRequest(`/api/admin/teachers/${btn.dataset.id}`, { method: "DELETE" });
      showToast("Teacher removed.");
      await loadAdminDashboard();
    } else if (btn.classList.contains("del-assign-btn")) {
      await apiRequest(`/api/admin/assignments/${btn.dataset.id}`, { method: "DELETE" });
      showToast("Assignment removed.");
      await loadAdminDashboard();
    } else if (btn.classList.contains("del-stu-btn")) {
      await apiRequest(`/api/admin/students/${btn.dataset.id}`, { method: "DELETE" });
      showToast("Student deleted.");
      await loadAdminDashboard();
    } else if (btn.classList.contains("toggle-fee-btn")) {
      const nextCleared = btn.dataset.cleared !== "true";
      await apiRequest(`/api/admin/students/${btn.dataset.id}/fee`, {
        method: "PATCH",
        body: JSON.stringify({ fee_cleared: nextCleared }),
      });
      showToast("Fee status updated.");
      await loadAdminDashboard();
    } else if (btn.classList.contains("pin-act-btn")) {
      const res = await apiRequest(`/api/admin/pins/${btn.dataset.id}/action`, {
        method: "POST",
        body: JSON.stringify({ action: btn.dataset.act }),
      });
      showToast(res.message);
      await loadAdminDashboard();
    }
  });

  // Admin Review Load, CSV Export & Print
  el("load-review-btn")?.addEventListener("click", loadAdminReviewSheet);
  el("print-review-btn")?.addEventListener("click", () => window.print());
  el("export-review-csv-btn")?.addEventListener("click", () => {
    const rows = [["Admission No", "Student Name", "CA 1", "CA 2", "Exam", "Total", "Grade", "Remark", "Teacher Note"]];
    state.reviewRows.forEach((r) => rows.push([r.admission_no, r.full_name, r.ca1, r.ca2, r.exam, r.total, r.grade, r.remark, r.teacher_comment]));
    downloadCsv("results-review.csv", rows);
  });

  // CSV Exports for Students, PINs & Attendance
  el("export-students-csv-btn")?.addEventListener("click", () => {
    const list = state.adminData?.students || [];
    const rows = [["Admission No", "Full Name", "Section", "Class", "Gender", "Guardian", "Fee Cleared"]];
    list.forEach((s) => rows.push([s.admission_no, s.full_name, s.section, s.class_name, s.gender, s.guardian_name || "", s.fee_cleared ? "Yes" : "No"]));
    downloadCsv("students.csv", rows);
  });

  el("export-pins-csv-btn")?.addEventListener("click", () => {
    const list = state.adminData?.pins || [];
    const rows = [["PIN Code", "Admission No", "Student Name", "Class", "Term", "Uses", "Max Uses", "Active"]];
    list.forEach((p) => rows.push([p.pin_code, p.admission_no, p.student_name, p.class_name, p.session_term, p.uses_count, p.max_uses, p.is_active ? "Yes" : "No"]));
    downloadCsv("result-pins.csv", rows);
  });

  el("export-attendance-csv-btn")?.addEventListener("click", () => {
    const list = state.adminData?.attendance || [];
    const rows = [["Teacher", "Staff ID", "Type", "Class", "Subject", "Sign-In", "Sign-Out", "Note"]];
    list.forEach((l) => rows.push([l.teacher_name, l.staff_id, l.log_type, l.class_name || "", l.subject || "", l.sign_in_time, l.sign_out_time || "", l.note || ""]));
    downloadCsv("attendance-logs.csv", rows);
  });

  // Teacher Attendance Sign-In / Sign-Out
  el("school-signin-btn")?.addEventListener("click", async () => {
    try {
      const res = await apiRequest("/api/teacher/attendance/sign-in", {
        method: "POST",
        body: JSON.stringify({ log_type: "school", note: el("school-signin-note").value.trim() }),
      });
      el("school-signin-note").value = "";
      showToast(res.message);
      await loadTeacherDashboard();
    } catch (err) {
      showToast(err.message);
    }
  });

  el("school-signout-btn")?.addEventListener("click", async () => {
    try {
      const logId = el("school-signout-btn").dataset.logId;
      const res = await apiRequest(`/api/teacher/attendance/${logId}/sign-out`, { method: "POST" });
      showToast(res.message);
      await loadTeacherDashboard();
    } catch (err) {
      showToast(err.message);
    }
  });

  el("class-signin-btn")?.addEventListener("click", async () => {
    const raw = el("class-signin-select").value;
    if (!raw) return showToast("No assigned class selected.");
    const { class_name, subject } = JSON.parse(raw);
    try {
      const res = await apiRequest("/api/teacher/attendance/sign-in", {
        method: "POST",
        body: JSON.stringify({
          log_type: "class",
          class_name,
          subject,
          note: el("class-signin-note").value.trim(),
        }),
      });
      el("class-signin-note").value = "";
      showToast(res.message);
      await loadTeacherDashboard();
    } catch (err) {
      showToast(err.message);
    }
  });

  el("class-signout-btn")?.addEventListener("click", async () => {
    try {
      const logId = el("class-signout-btn").dataset.logId;
      const res = await apiRequest(`/api/teacher/attendance/${logId}/sign-out`, { method: "POST" });
      showToast(res.message);
      await loadTeacherDashboard();
    } catch (err) {
      showToast(err.message);
    }
  });

  // Teacher Score Sheet Load, Live Total, Save, CSV & Print
  el("load-sheet-btn")?.addEventListener("click", loadTeacherScoreSheet);
  el("teacher-assignment-select")?.addEventListener("change", loadTeacherScoreSheet);
  el("print-teacher-btn")?.addEventListener("click", () => window.print());

  el("teacher-scores-tbody")?.addEventListener("input", (e) => {
    const tr = e.target.closest("tr");
    if (!tr) return;
    const ca1 = Number(tr.querySelector(".ca1-in")?.value || 0);
    const ca2 = Number(tr.querySelector(".ca2-in")?.value || 0);
    const exam = Number(tr.querySelector(".exam-in")?.value || 0);
    tr.querySelector(".row-total").innerHTML = `<strong>${ca1 + ca2 + exam}</strong>`;
  });

  el("save-scores-btn")?.addEventListener("click", async () => {
    const raw = el("teacher-assignment-select").value;
    if (!raw) return;
    const { class_id, subject } = JSON.parse(raw);

    const rows = Array.from(el("teacher-scores-tbody").querySelectorAll("tr[data-student-id]"));
    const scores = rows.map((tr) => ({
      student_id: Number(tr.dataset.studentId),
      ca1: Number(tr.querySelector(".ca1-in").value || 0),
      ca2: Number(tr.querySelector(".ca2-in").value || 0),
      exam: Number(tr.querySelector(".exam-in").value || 0),
      teacher_comment: tr.querySelector(".t-comment")?.value.trim() || "",
    }));

    try {
      const res = await apiRequest("/api/teacher/class-scores", {
        method: "POST",
        body: JSON.stringify({ class_id, subject, scores }),
      });
      showToast(res.message);
      await loadTeacherScoreSheet();
    } catch (err) {
      showToast(err.message);
    }
  });

  el("export-teacher-csv-btn")?.addEventListener("click", () => {
    const rows = [["Admission No", "Student Name", "CA 1", "CA 2", "Exam", "Total", "Grade", "Remark", "Teacher Remark"]];
    Array.from(el("teacher-scores-tbody").querySelectorAll("tr[data-student-id]")).forEach((tr) => {
      const cells = tr.querySelectorAll("td");
      rows.push([
        cells[0]?.textContent.trim() || "",
        cells[1]?.textContent.trim() || "",
        tr.querySelector(".ca1-in")?.value || 0,
        tr.querySelector(".ca2-in")?.value || 0,
        tr.querySelector(".exam-in")?.value || 0,
        cells[5]?.textContent.trim() || 0,
        cells[6]?.textContent.trim() || "",
        cells[7]?.textContent.trim() || "",
        tr.querySelector(".t-comment")?.value.trim() || "",
      ]);
    });
    downloadCsv("class-scores.csv", rows);
  });
}

// ==================== BOOTSTRAP ====================
async function init() {
  bindEvents();
  await refreshPortalHeader();

  if (getToken()) {
    try {
      const me = await getCurrentUser();
      await enterPortal(me);
      return;
    } catch {
      logoutUser();
    }
  }
  showView("auth-view");
}

init();