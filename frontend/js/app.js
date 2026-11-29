import {
  createAdminUser,
  createStaffAssignment,
  createStudent,
  createTimetableSlot,
  fetchAssessmentSheet,
  fetchAttendance,
  fetchClasses,
  fetchReportSheet,
  fetchResultPins,
  fetchSheetLocks,
  fetchStaffUsers,
  fetchStudentUsers,
  fetchSubjects,
  fetchSubscriptions,
  fetchTamperLogs,
  fetchTeachingAnalysis,
  fetchTimetable,
  generateResultPin,
  getCurrentUser,
  loginUser,
  saveAssessmentScores,
  saveReportRemarks,
  signAttendance,
  signTimetablePeriod,
  toggleSheetLock,
  updateStudentSubscription,
} from "./api.js";

const STORAGE_TOKEN_KEY = "portal_access_token";

const state = {
  token: localStorage.getItem(STORAGE_TOKEN_KEY) || null,
  user: null,
  classes: [],
  subjects: [],
  staff: [],
  students: [],
  subscriptions: [],
  currentReportStudentId: null,
};

const el = (id) => document.getElementById(id);

function showToast(message, isError = false) {
  const toast = el("toast");
  if (!toast) return;
  toast.textContent = message;
  toast.classList.toggle("error", Boolean(isError));
  toast.classList.add("show");
  clearTimeout(showToast._timer);
  showToast._timer = setTimeout(() => {
    toast.classList.remove("show");
  }, 3500);
}

function resolveStudentId(rawValue) {
  const cleaned = String(rawValue ?? "").trim();
  if (!cleaned) return null;
  if (/^\d+$/.test(cleaned)) {
    return Number(cleaned);
  }
  const matched = state.students.find(
    (s) =>
      String(s.username || "").toLowerCase() === cleaned.toLowerCase() ||
      String(s.admission_no || "").toLowerCase() === cleaned.toLowerCase()
  );
  return matched ? Number(matched.id) : cleaned;
}

function populateSelect(selectEl, items, placeholder, getValue, getLabel) {
  if (!selectEl) return;
  const previous = selectEl.value;
  selectEl.innerHTML = `<option value="">${placeholder}</option>`;
  for (const item of items || []) {
    const opt = document.createElement("option");
    opt.value = String(getValue(item));
    opt.textContent = getLabel(item);
    selectEl.appendChild(opt);
  }
  if (previous && Array.from(selectEl.options).some((o) => o.value === previous)) {
    selectEl.value = previous;
  }
}

function switchAuthMode(mode) {
  const isParent = mode === "parent";
  el("mode-staff-btn")?.classList.toggle("active", !isParent);
  el("mode-parent-btn")?.classList.toggle("active", isParent);
  el("login-form")?.classList.toggle("hidden", isParent);
  el("parent-lookup-form")?.classList.toggle("hidden", !isParent);
}

function switchTab(tabName) {
  document.querySelectorAll(".nav-btn").forEach((btn) => {
    btn.classList.toggle("active", btn.dataset.tab === tabName);
  });
  document.querySelectorAll(".tab-panel").forEach((panel) => {
    panel.classList.toggle("active", panel.id === `tab-${tabName}`);
  });
}

function applyRoleVisibility(user) {
  const isAdmin = user?.role === "admin";
  const isStaffOrAdmin = user?.role === "admin" || user?.role === "staff";

  document.querySelectorAll(".admin-only").forEach((node) => {
    node.classList.toggle("hidden", !isAdmin);
  });

  if (!isStaffOrAdmin && user?.role === "student") {
    switchTab("reports");
    const reportInput = el("report-student-id");
    if (reportInput && !reportInput.value) {
      reportInput.value = String(user.id);
    }
  }
}

async function enterPortal(user) {
  if (state.isParentLookup) return;
  state.user = user;
  el("auth-view")?.classList.add("hidden");
  el("portal-view")?.classList.remove("hidden");
  el("current-user-label").textContent = `${user.full_name} (${user.username}) • ${user.role}`;
  applyRoleVisibility(user);

  try {
    const [classes, subjects] = await Promise.all([
      fetchClasses(state.token).catch(() => []),
      fetchSubjects(state.token).catch(() => []),
    ]);
    state.classes = Array.isArray(classes) ? classes : classes.items || [];
    state.subjects = Array.isArray(subjects) ? subjects : subjects.items || [];

    populateSelect(el("score-class-select"), state.classes, "-- Select Class --", (c) => c.id, (c) => c.name);
    populateSelect(el("score-subject-select"), state.subjects, "-- Select Subject --", (s) => s.id, (s) => s.name);
    populateSelect(el("student-class-select"), state.classes, "-- Select Class --", (c) => c.id, (c) => c.name);
    populateSelect(el("slot-class-select"), state.classes, "-- Select Class --", (c) => c.id, (c) => c.name);
    populateSelect(el("slot-subject-select"), state.subjects, "-- Select Subject --", (s) => s.id, (s) => s.name);
    populateSelect(el("assign-class-select"), state.classes, "-- Select Class --", (c) => c.id, (c) => c.name);
    populateSelect(el("assign-subject-select"), state.subjects, "-- Select Subject --", (s) => s.id, (s) => s.name);
    if (user.role === "admin" || user.role === "staff") {
      const [staffList, studentList] = await Promise.all([
        fetchStaffUsers(state.token).catch(() => []),
        fetchStudentUsers(state.token).catch(() => []),
      ]);
      state.staff = Array.isArray(staffList) ? staffList : staffList.items || [];
      state.students = Array.isArray(studentList) ? studentList : studentList.items || [];

      populateSelect(
        el("attendance-staff-select"),
        state.staff,
        "-- Select Staff --",
        (u) => u.id,
        (u) => `${u.full_name} (${u.username})`
      );
      populateSelect(
        el("slot-teacher-select"),
        state.staff,
        "-- Select Teacher --",
        (u) => u.id,
        (u) => `${u.full_name} (${u.username})`
      );
    
      populateSelect(
        el("assign-staff-select"),
        state.staff,
        "-- Select Teacher --",
       (u) => u.id,
       (u) => `${u.full_name} (${u.username})`
      );
  }
    await Promise.all([
      loadAttendanceList().catch(() => {}),
      loadTimetableList().catch(() => {}),
      user.role === "admin" ? loadManagementData().catch(() => {}) : Promise.resolve(),
    ]);
  } catch (err) {
    showToast(err.message || "Failed to load portal data", true);
  }
}

// Auth Listeners
el("mode-staff-btn")?.addEventListener("click", () => switchAuthMode("staff"));
el("mode-parent-btn")?.addEventListener("click", () => switchAuthMode("parent"));

el("login-form")?.addEventListener("submit", async (e) => {
  e.preventDefault();
  el("login-error").textContent = "";
  const username = el("login-username").value.trim();
  const password = el("login-password").value;

 try {
      const res = await loginUser(username, password);
      const token = res?.access_token ?? res?.token ?? res?.data?.access_token;
      if (!token) throw new Error("No access token returned by server.");
      state.token = token;
      localStorage.setItem(STORAGE_TOKEN_KEY, token);
      const me = res.user || (await getCurrentUser(token));
      await enterPortal(me);
      showToast(`Welcome back, ${me.full_name}`);
    } catch (err) {
      el("login-error").textContent = err.message;
    }
});

el("parent-lookup-form")?.addEventListener("submit", async (e) => {
  e.preventDefault();
  el("parent-lookup-error").textContent = "";
  const rawStudent = el("parent-student-id").value.trim();
  const pin = el("parent-pin").value.trim();

  try {
    state.token = null;
    state.user = null;
    state.isParentLookup = true;
    localStorage.removeItem(STORAGE_TOKEN_KEY);

    const report = await fetchReportSheet(rawStudent, pin, null);
    el("auth-view")?.classList.add("hidden");
    el("portal-view")?.classList.remove("hidden");
    el("current-user-label").textContent = "Parent Result Lookup";
    document.querySelectorAll(".admin-only").forEach((n) => n.classList.add("hidden"));
    document.querySelectorAll(".nav-btn").forEach((btn) => {
      const isReportTab = btn.dataset.tab === "reports";
      btn.classList.toggle("hidden", !isReportTab);
    });
renderReportSheet(report);
switchTab("reports");
  } catch (err) {
    console.error("Parent lookup failed:", err);
    state.isParentLookup = false;
    el("parent-lookup-error").textContent = err.message;
  }
});

el("logout-btn")?.addEventListener("click", () => {
  state.token = null;
  state.user = null;
  state.isParentLookup = false;
  localStorage.removeItem(STORAGE_TOKEN_KEY);
  document.querySelectorAll(".nav-btn").forEach((btn) => btn.classList.remove("hidden"));
  el("portal-view")?.classList.add("hidden");
  el("auth-view")?.classList.remove("hidden");
});

document.querySelectorAll(".nav-btn").forEach((btn) => {
  btn.addEventListener("click", () => {
    switchTab(btn.dataset.tab);
  });
});

// Assessments
el("load-scores-btn")?.addEventListener("click", async () => {
  const classId = Number(el("score-class-select").value);
  const subjectId = Number(el("score-subject-select").value);
  if (!classId || !subjectId) {
    showToast("Please select both class and subject", true);
    return;
  }

  try {
    const sheet = await fetchAssessmentSheet(classId, subjectId, state.token);
    const rows = Array.isArray(sheet) ? sheet : sheet.students || sheet.scores || [];
    const isLocked = Boolean(sheet?.is_locked);
    const lockInputs = isLocked && state.user?.role !== "admin";
    const tbody = el("scores-tbody");
    tbody.innerHTML = "";

    const roster = rows.length
      ? rows
      : state.students.filter((s) => Number(s.class_id) === classId);

    if (!roster.length) {
      tbody.innerHTML = `<tr><td colspan="8" class="muted">No students found for this class.</td></tr>`;
      return;
    }

    for (const r of roster) {
      const sid = r.student_id ?? r.id;
      const ca1 = Number(r.ca1 ?? 0);
      const ca2 = Number(r.ca2 ?? 0);
      const exam = Number(r.exam ?? 0);
      const total = Number(r.total ?? ca1 + ca2 + exam);
      const tr = document.createElement("tr");
      tr.dataset.studentId = String(sid);
      tr.innerHTML = `
        <td>${sid}</td>
        <td>${r.admission_no || r.username || "-"}</td>
        <td>${r.student_name || r.full_name || "Student"}</td>
        <td><input type="number" step="0.5" min="0" class="ca1-input" value="${ca1}" ${lockInputs ? "disabled" : ""} /></td>
        <td><input type="number" step="0.5" min="0" class="ca2-input" value="${ca2}" ${lockInputs ? "disabled" : ""} /></td>
        <td><input type="number" step="0.5" min="0" class="exam-input" value="${exam}" ${lockInputs ? "disabled" : ""} /></td>
        <td class="total-cell">${total}</td>
        <td class="grade-cell">${r.grade || "-"}</td>
      `;
      tbody.appendChild(tr);
    }

    const saveBtn = el("save-scores-btn");
    if (saveBtn) saveBtn.disabled = lockInputs;

    el("scores-status").textContent = lockInputs
      ? "This sheet is locked by Admin. Editing is disabled."
      : isLocked
      ? "Sheet loaded (Locked — Admin override active)."
      : "Sheet loaded.";
  } catch (err) {
    showToast(err.message, true);
  }
});

el("save-scores-btn")?.addEventListener("click", async () => {
  const classId = Number(el("score-class-select").value);
  const subjectId = Number(el("score-subject-select").value);
  if (!classId || !subjectId) {
    showToast("Select class and subject first", true);
    return;
  }

  const entries = Array.from(el("scores-tbody").querySelectorAll("tr[data-student-id]")).map((tr) => ({
    student_id: Number(tr.dataset.studentId),
    ca1: Number(tr.querySelector(".ca1-input")?.value || 0),
    ca2: Number(tr.querySelector(".ca2-input")?.value || 0),
    exam: Number(tr.querySelector(".exam-input")?.value || 0),
  }));

  try {
    await saveAssessmentScores({ class_id: classId, subject_id: subjectId, scores: entries }, state.token);
    el("scores-status").textContent = "Scores saved successfully.";
    showToast("Assessment scores saved");
  } catch (err) {
    el("scores-status").textContent = err.message;
    showToast(err.message, true);
  }
});

// Attendance
async function loadAttendanceList() {
  const dateVal = el("attendance-date")?.value || "";
  const data = await fetchAttendance(dateVal, state.token);
  const items = Array.isArray(data) ? data : data.items || [];
  const tbody = el("attendance-tbody");
  if (!tbody) return;
  tbody.innerHTML = items.length
    ? items
        .map(
          (row) => `
        <tr>
          <td>${row.staff_name || row.staff_id}</td>
          <td>${row.attendance_date || row.date || "-"}</td>
          <td>${row.status}</td>
        </tr>`
        )
        .join("")
    : `<tr><td colspan="3" class="muted">No attendance records yet.</td></tr>`;
}

el("attendance-form")?.addEventListener("submit", async (e) => {
  e.preventDefault();
  try {
    await signAttendance(
      {
        staff_id: Number(el("attendance-staff-select").value || state.user.id),
        date: el("attendance-date").value || new Date().toISOString().slice(0, 10),
        status: el("attendance-status").value,
      },
      state.token
    );
    el("attendance-msg").textContent = "Attendance recorded.";
    showToast("Attendance saved");
    await loadAttendanceList();
  } catch (err) {
    el("attendance-msg").textContent = err.message;
    showToast(err.message, true);
  }
});

// Timetable
async function loadTimetableList() {
  const data = await fetchTimetable(state.token);
  const slots = Array.isArray(data) ? data : data.items || [];
  const tbody = el("timetable-tbody");
  if (!tbody) return;
  tbody.innerHTML = slots.length
    ? slots
        .map(
          (s) => `
        <tr>
          <td>${s.day_of_week || s.day || "-"}</td>
          <td>${s.period_label || s.period || "-"}</td>
          <td>${s.class_name || s.class_id}</td>
          <td>${s.subject_name || s.subject_id}</td>
          <td>${s.teacher_name || s.staff_id}</td>
          <td><button type="button" class="btn-secondary sign-slot-btn" data-slot-id="${s.id}">Sign Period</button></td>
        </tr>`
        )
        .join("")
    : `<tr><td colspan="6" class="muted">No timetable slots configured yet.</td></tr>`;

  tbody.querySelectorAll(".sign-slot-btn").forEach((btn) => {
    btn.addEventListener("click", async () => {
      try {
        await signTimetablePeriod(btn.dataset.slotId, state.token);
        showToast("Period signed in");
      } catch (err) {
        showToast(err.message, true);
      }
    });
  });
}

el("timetable-slot-form")?.addEventListener("submit", async (e) => {
  e.preventDefault();
  try {
    await createTimetableSlot(
      {
        staff_id: Number(el("slot-teacher-select").value),
        class_id: Number(el("slot-class-select").value),
        subject_id: Number(el("slot-subject-select").value),
        day_of_week: el("slot-day").value,
        period_label: el("slot-period").value.trim(),
      },
      state.token
    );
    e.target.reset();
    showToast("Timetable slot added");
    await loadTimetableList();
  } catch (err) {
    showToast(err.message, true);
  }
});

// Admin: Create Student, Create Teacher, Subscriptions, Sheet Locks, PINs & Analysis
el("add-student-form")?.addEventListener("submit", async (e) => {
  e.preventDefault();
  const payload = {
    username: el("student-username").value.trim(),
    full_name: el("student-fullname").value.trim(),
    password: el("student-password").value,
    class_id: el("student-class-select").value ? Number(el("student-class-select").value) : null,
    gender: el("student-gender").value || null,
    parent_phone: el("student-parent-phone").value.trim() || null,
  };

  try {
    const created = await createStudent(payload, state.token);
    state.students.push(created);
    const msg = `Student "${created.full_name}" created (ID: ${created.id}, Admission: ${created.username}).`;
    el("add-student-status").textContent = msg;
    el("report-student-id").value = String(created.id);
    el("sub-student-id").value = String(created.id);
    e.target.reset();
    showToast(msg);
  } catch (err) {
    el("add-student-status").textContent = err.message;
    showToast(err.message, true);
  }
});

el("add-teacher-form")?.addEventListener("submit", async (e) => {
  e.preventDefault();
  const payload = {
    username: el("teacher-username").value.trim(),
    full_name: el("teacher-fullname").value.trim(),
    email: el("teacher-email").value.trim() || null,
    password: el("teacher-password").value,
    role: "staff",
  };

  try {
    const created = await createAdminUser(payload, state.token);
    state.staff.push(created);
    const msg = `Teacher "${created.full_name}" created (ID: ${created.id}).`;
    el("add-teacher-status").textContent = msg;
    e.target.reset();
    showToast(msg);
  } catch (err) {
    el("add-teacher-status").textContent = err.message;
    showToast(err.message, true);
  }
});

el("assign-staff-form")?.addEventListener("submit", async (e) => {
  e.preventDefault();
  const payload = {
    staff_id: Number(el("assign-staff-select").value),
    class_id: Number(el("assign-class-select").value),
    subject_id: Number(el("assign-subject-select").value),
  };

  try {
    const created = await createStaffAssignment(payload, state.token);
    const msg = `Assigned ${created.staff_name} to ${created.subject_name} (${created.class_name}).`;
    el("assign-staff-status").textContent = msg;
    e.target.reset();
    showToast(msg);
  } catch (err) {
    el("assign-staff-status").textContent = err.message;
    showToast(err.message, true);
  }
});
async function loadSubscriptionsTable() {
  const res = await fetchSubscriptions(state.token).catch(() => ({ items: [] }));
  const items = Array.isArray(res) ? res : res.items || [];
  state.subscriptions = items;
  const tbody = el("subscriptions-tbody");
  if (!tbody) return;
  tbody.innerHTML = items.length
    ? items
        .map(
          (sub) => `
        <tr>
          <td>${sub.student_id}</td>
          <td>${sub.admission_no || "-"}</td>
          <td>${sub.student_name || "-"}</td>
          <td>${sub.plan || "-"}</td>
          <td>${sub.status}</td>
          <td>${sub.reference || "-"}</td>
          <td>${sub.pin_code || sub.pin || "-"}</td>
          <td>${sub.updated_at ? new Date(sub.updated_at).toLocaleString() : "-"}</td>
        </tr>`
        )
        .join("")
    : `<tr><td colspan="8" class="muted">No subscriptions recorded yet.</td></tr>`;
}

el("subscription-form")?.addEventListener("submit", async (e) => {
  e.preventDefault();
  const resolvedId = resolveStudentId(el("sub-student-id").value);
  const payload = {
    student_id: resolvedId,
    plan: el("sub-plan").value.trim(),
    status: el("sub-status").value,
    reference: el("sub-reference").value.trim() || null,
  };

  try {
    const updated = await updateStudentSubscription(payload, state.token);
    const pinText = updated.pin_code || updated.pin || "N/A";
    el("subscription-status").textContent = `Subscription set to "${updated.status}" for Student #${updated.student_id}. PIN: ${pinText}`;
    if (updated.pin_code && el("report-pin")) {
      el("report-pin").value = updated.pin_code;
    }
    showToast("Subscription & PIN updated");
    await Promise.all([loadSubscriptionsTable(), loadManagementData()]);
  } catch (err) {
    el("subscription-status").textContent = err.message;
    showToast(err.message, true);
  }
});

async function loadManagementData() {
  await loadSubscriptionsTable();

  const [analysis, pins, locks, logs] = await Promise.all([
    fetchTeachingAnalysis(state.token).catch(() => ({})),
    fetchResultPins(state.token).catch(() => []),
    fetchSheetLocks(state.token).catch(() => []),
    fetchTamperLogs(state.token, false).catch(() => []),
  ]);

  const overviewEl = el("management-overview");
  if (overviewEl) {
    overviewEl.innerHTML = `
      <div class="stat-box"><strong>Assignments</strong><span>${analysis.teaching_coverage_records ?? 0}</span></div>
      <div class="stat-box"><strong>Term Scores</strong><span>${analysis.term_score_records ?? 0}</span></div>
      <div class="stat-box"><strong>Locked Sheets</strong><span>${analysis.sheet_locks_count ?? 0}</span></div>
      <div class="stat-box"><strong>Result PINs</strong><span>${analysis.result_pins_count ?? 0}</span></div>
      <div class="stat-box"><strong>Tamper Logs</strong><span>${Array.isArray(logs) ? logs.length : 0}</span></div>
    `;
  }

  // Render Record Sheet Locks
  const lockRows = Array.isArray(locks) ? locks : locks.items || [];
  const locksTbody = el("sheet-locks-tbody");
  if (locksTbody) {
    locksTbody.innerHTML = lockRows.length
      ? lockRows
          .map((sheet) => {
            const locked = Boolean(sheet.is_locked);
            const classLabel =
              sheet.class_name ||
              state.classes.find((c) => Number(c.id) === Number(sheet.class_id))?.name ||
              sheet.class_id ||
              "-";
            const subjectLabel =
              sheet.subject_name ||
              state.subjects.find((s) => Number(s.id) === Number(sheet.subject_id))?.name ||
              sheet.subject_id ||
              "-";
            const termLabel = sheet.term_session || sheet.term || "2026/2027 First Term";

            return `
              <tr>
                <td>${classLabel}</td>
                <td>${subjectLabel}</td>
                <td>${termLabel}</td>
                <td>${locked ? "Locked" : "Unlocked"}</td>
                <td>
                  <button
                    type="button"
                    class="${locked ? "btn-secondary" : "btn-primary"} btn-sheet-lock"
                    data-sheet-id="${sheet.id}"
                    data-class-id="${sheet.class_id ?? ""}"
                    data-subject-id="${sheet.subject_id ?? ""}"
                    data-locked="${locked}"
                  >
                    ${locked ? "Unlock Sheet" : "Lock Sheet"}
                  </button>
                </td>
              </tr>`;
          })
          .join("")
      : `<tr><td colspan="5" class="muted">No record sheets found.</td></tr>`;
  }

  const pinRows = Array.isArray(pins) ? pins : pins.items || [];
  const pinsTbody = el("pins-tbody");
  if (pinsTbody) {
    pinsTbody.innerHTML = pinRows.length
      ? pinRows
          .map(
            (p) => `
          <tr>
            <td>${p.pin_code}</td>
            <td>${p.serial_number || "-"}</td>
            <td>${p.bound_student_id ?? "Unbound"}</td>
            <td>${p.uses_count ?? 0}/${p.max_uses ?? 5}</td>
            <td>${p.is_active ? "Yes" : "No"}</td>
          </tr>`
          )
          .join("")
      : `<tr><td colspan="5" class="muted">No result PINs generated yet.</td></tr>`;
  }
}

// Admin: Lock / Unlock Record Sheet Handler
// Admin: Lock / Unlock Record Sheet Handler
el("sheet-locks-tbody")?.addEventListener("click", async (e) => {
  const btn = e.target.closest(".btn-sheet-lock");
  if (!btn) return;

  const classId = Number(btn.dataset.classId);
  const subjectId = Number(btn.dataset.subjectId);
  if (!classId || !subjectId) return;

  btn.disabled = true;
  try {
    const updated = await toggleSheetLock({ class_id: classId, subject_id: subjectId }, state.token);
    const statusText = updated.is_locked ? "Record sheet locked." : "Record sheet unlocked.";
    if (el("sheet-lock-status")) el("sheet-lock-status").textContent = statusText;
    showToast(statusText);
    await loadManagementData();
  } catch (err) {
    if (el("sheet-lock-status")) el("sheet-lock-status").textContent = err.message;
    showToast(err.message, true);
  } finally {
    btn.disabled = false;
  }
});

el("generate-pin-btn")?.addEventListener("click", async () => {
  try {
    const created = await generateResultPin({}, state.token);
    el("pin-output").textContent = `Generated PIN: ${created.pin_code} (${created.serial_number})`;
    showToast(`Generated PIN ${created.pin_code}`);
    await loadManagementData();
  } catch (err) {
    showToast(err.message, true);
  }
});

// Report Sheet
function renderReportSheet(report) {
  state.currentReportStudentId = report.student?.id ?? null;
  el("report-sheet-container")?.classList.remove("hidden");

  if (report.template) {
    el("rep-school-name").textContent = report.template.school_name || "AL-HILAL MODEL ACADEMY";
    el("rep-term-info").textContent = `${report.template.academic_session || "2026/2027"} • ${report.template.current_term || "First Term"}`;
  }

  const st = report.student || {};
  el("rep-student-meta").innerHTML = `
    <div><strong>Name:</strong> ${st.full_name || "-"}</div>
    <div><strong>Admission No.:</strong> ${st.username || "-"}</div>
    <div><strong>Class:</strong> ${st.class_name || st.class_id || "-"}</div>
    <div><strong>Position:</strong> ${report.position || "-"} / ${report.class_size || "-"}</div>
  `;

  const scores = report.scores || [];
  el("rep-scores-tbody").innerHTML = scores.length
    ? scores
        .map(
          (sc) => `
        <tr>
          <td>${sc.subject_name}</td>
          <td>${sc.ca1}</td>
          <td>${sc.ca2}</td>
          <td>${sc.exam}</td>
          <td>${sc.total}</td>
          <td>${sc.grade}</td>
          <td>${sc.remark || "-"}</td>
        </tr>`
        )
        .join("")
    : `<tr><td colspan="7" class="muted">No scores recorded for this term yet.</td></tr>`;

  const summaryBox = el("rep-summary-box");
  if (summaryBox) {
    summaryBox.innerHTML = `
      <div><strong>Grand Total:</strong> ${report.grand_total ?? 0} / ${report.max_obtainable ?? 0}</div>
      <div><strong>Average:</strong> ${report.average ?? 0}%</div>
      <div><strong>Overall Grade:</strong> ${report.overall_grade || "-"}</div>
      <div><strong>Principal Remark:</strong> ${report.summary?.principal_remark || "-"}</div>
    `;
  }

  if (!state.isParentLookup) {
    const remarkInput = el("principal-remark-input");
    if (remarkInput) {
      remarkInput.value = report.summary?.principal_remark || "";
    }
  }
}

el("report-lookup-form")?.addEventListener("submit", async (e) => {
  e.preventDefault();
  el("report-error").textContent = "";
  const studentIdOrAdm = resolveStudentId(el("report-student-id").value);
  const pin = el("report-pin").value.trim() || null;

  if (!studentIdOrAdm) {
    el("report-error").textContent = "Please enter a Student ID or Admission No.";
    return;
  }

  try {
    const report = await fetchReportSheet(studentIdOrAdm, pin, state.token);
    renderReportSheet(report);
switchTab("reports");
  } catch (err) {
    el("report-error").textContent = err.message;
    showToast(err.message, true);
  }
});

el("save-remark-btn")?.addEventListener("click", async () => {
  const targetId = state.currentReportStudentId || resolveStudentId(el("report-student-id").value);
  const remark = el("principal-remark-input").value.trim();
  if (!targetId) {
    showToast("Load a student report first", true);
    return;
  }

  try {
    await saveReportRemarks({ student_id: targetId, principal_remark: remark }, state.token);
    showToast("Principal remark saved");
  } catch (err) {
    showToast(err.message, true);
  }
});

el("print-report-btn")?.addEventListener("click", () => {
  window.print();
});

// Initial Session Check
(async function init() {
  if (state.token) {
    try {
      const me = await getCurrentUser(state.token);
      await enterPortal(me);
      return;
    } catch {
      localStorage.removeItem(STORAGE_TOKEN_KEY);
      state.token = null;
    }
  }
  el("auth-view")?.classList.remove("hidden");
  el("portal-view")?.classList.add("hidden");
})();