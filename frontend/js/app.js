import { apiRequest } from "./api.js";
import { clearSession, loadSession, loginStaff, loginStudentParent } from "./auth.js";

const state = {
  session: null,
  activeTab: "overview",
  school: null,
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
  bursar: null,
  discipline: [],
  notices: [],
  auditLogs: [],
  latestCsvRows: null,
  latestCsvFilename: "report-card.csv",
  cbtTimerInterval: null,
};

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

// --- Auth & Chrome ---
async function hydratePublicSchool(code = "AL-HILAL") {
  try {
    const info = await apiRequest(`/schools/public/${encodeURIComponent(code)}`, { auth: false });
    document.getElementById("auth-school-name").textContent = info.name || "Al-Hilal Complete School Portal";
    document.getElementById("auth-school-motto").textContent =
      info.motto || "Multi-School Academic, CBT, Bursar, VP & Operations Platform";
    const logoImg = document.getElementById("auth-school-logo");
    const badge = document.getElementById("auth-logo-fallback");
    if (info.logo_data) {
      logoImg.src = info.logo_data;
      logoImg.classList.remove("hidden");
      badge.classList.add("hidden");
    } else {
      logoImg.classList.add("hidden");
      badge.classList.remove("hidden");
    }
  } catch {
    // Keep defaults if offline or school code not found yet
  }
}

function updateTopbarAndSubscription() {
  const school = state.school || state.session?.school || {};
  document.getElementById("top-school-name").textContent = school.name || "Al-Hilal Complete School Portal";
  document.getElementById("top-term-badge").textContent =
    `${school.current_session || "2026/2027"} • ${school.current_term || "First Term"}`;

  const topLogo = document.getElementById("top-school-logo");
  if (school.logo_data) {
    topLogo.src = school.logo_data;
    topLogo.classList.remove("hidden");
  } else {
    topLogo.classList.add("hidden");
  }

  const priceLabel =
    school.billing_currency === "NGN"
      ? `₦${Number(school.annual_price_ngn || 300000).toLocaleString()}/yr`
      : `$${Number(school.annual_price_usd || 300).toLocaleString()}/yr`;
  document.getElementById("subscription-pill").textContent =
    `${priceLabel} • ${school.license_status || "ACTIVE"}`;

  if (state.session?.mode === "staff") {
    document.getElementById("current-user-name").textContent = state.session.user.full_name;
    document.getElementById("current-user-role").textContent = state.session.user.role;
  } else if (state.session?.mode === "student_parent") {
    document.getElementById("current-user-name").textContent = state.session.student.full_name;
    document.getElementById("current-user-role").textContent = "Parent / Student";
  }
}

function navItemsForSession() {
  if (state.session?.mode === "student_parent") {
    return [
      { id: "student_portal", label: "Report Card & CBT Exam" },
      { id: "notices", label: "School Notices" },
    ];
  }
  const role = state.session?.user?.role;
  const all = [
    { id: "overview", label: "Dashboard Overview", roles: ["admin", "vp", "teacher", "bursar", "parent"] },
    { id: "admin_control", label: "Admin Command & Staff/PINs", roles: ["admin"] },
    { id: "students", label: "Students & Lifecycle", roles: ["admin", "vp", "bursar", "teacher"] },
    { id: "gate_classroom", label: "Gate & Classroom Tracking", roles: ["admin", "vp", "teacher", "bursar"] },
    { id: "timetable_notes", label: "Timetable & Lesson Notes", roles: ["admin", "vp", "teacher"] },
    { id: "cbt", label: "CBT Exams & Lock Control", roles: ["admin", "vp", "teacher"] },
    { id: "academics", label: "Scores, Domains & Report Card", roles: ["admin", "vp", "teacher", "parent"] },
    { id: "bursar", label: "Bursar & Fee Reminders", roles: ["bursar", "admin", "vp"] },
    { id: "vp_conduct", label: "VP Discipline & Audit", roles: ["vp", "admin"] },
    { id: "school_sub", label: "Branding & $300/yr License", roles: ["admin"] },
  ];
  return all.filter((item) => item.roles.includes(role));
}

function renderNav() {
  const nav = document.getElementById("nav-menu");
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
      document.getElementById("sidebar").classList.remove("open");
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
    return;
  }

  const schools = await apiRequest("/schools");
  state.school = schools[0] || state.session.school;
  state.classes = await apiRequest("/classes");
  state.subjects = await apiRequest("/subjects");
  state.students = await apiRequest("/students");

  const role = state.session.user.role;
  if (["admin", "vp", "bursar"].includes(role)) {
    state.staff = await apiRequest("/staff");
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
}

function renderKpis() {
  const strip = document.getElementById("kpi-strip");
  if (state.session?.mode === "student_parent") {
    strip.innerHTML = `
      <div class="kpi-card"><small>Admission No.</small><strong>${state.session.student.admission_number}</strong></div>
      <div class="kpi-card"><small>Class</small><strong>${state.session.student.class_name || "N/A"}</strong></div>
      <div class="kpi-card"><small>Open CBT Exams</small><strong data-counter="${state.cbtTests.length}">0</strong></div>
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
          <h2>${sc.name || "AL-HILAL MODEL ACADEMY"}</h2>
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

// --- Section Renderers ---
async function renderActiveSection() {
  renderKpis();
  const outlet = document.getElementById("section-outlet");

  if (state.session?.mode === "student_parent") {
    await renderStudentParentSection(outlet);
    return;
  }

  switch (state.activeTab) {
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

function renderOverviewSection(outlet) {
  const noticesHtml = (state.notices || [])
    .map((n) => `<li><strong>${n.title}</strong> (${n.audience}): ${n.body}</li>`)
    .join("");
  outlet.innerHTML = `
    <div class="panel-card rise-in">
      <div class="panel-header">
        <h2>${state.school?.name || "Al-Hilal Complete School Portal"} — Command Center</h2>
        <span class="status-pill status-active">${state.session.user.role.toUpperCase()}</span>
      </div>
      <p class="muted">Use the navigation menu on the left to switch across dedicated sections for Admin, VP, Teacher, Bursar, and Student/Parent workflows.</p>
      <h3>School Notices &amp; Calendar</h3>
      <ul>${noticesHtml || `<li class="muted">No active notices posted yet.</li>`}</ul>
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
        <div class="field"><label>Admission Number</label><input type="text" id="stu-adm" placeholder="AHL/2026/002" required /></div>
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
  const isAdmin = state.session.user.role === "admin";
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
  const isVpOrAdmin = ["vp", "admin"].includes(state.session.user.role);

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
  const isAdmin = state.session.user.role === "admin";
  const classOptions = state.classes.map((c) => `<option value="${c.id}">${c.name}</option>`).join("");
  const subjectOptions = state.subjects.map((s) => `<option value="${s.id}">${s.name}</option>`).join("");
  const testOptions = state.cbtTests.map((t) => `<option value="${t.id}">${t.title} (${t.question_count} Qs)</option>`).join("");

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
  `;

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
  outlet.innerHTML = `
    <div class="panel-card rise-in">
      <div class="panel-header"><h3>Self-Service School Branding, Logo &amp; Term Settings</h3></div>
      <form id="branding-form" class="form-grid-2">
        <div class="field"><label>School Name</label><input type="text" id="br-name" value="${s.name || ""}" /></div>
        <div class="field"><label>Motto</label><input type="text" id="br-motto" value="${s.motto || ""}" /></div>
        <div class="field"><label>Session</label><input type="text" id="br-sess" value="${s.current_session || "2026/2027"}" /></div>
        <div class="field"><label>Term</label><input type="text" id="br-term" value="${s.current_term || "First Term"}" /></div>
        <div class="field"><label>Resumption Date</label><input type="text" id="br-res" value="${s.resumption_date || ""}" /></div>
        <div class="field"><label>Upload School Logo</label><input type="file" id="br-logo" accept="image/*" /></div>
        <div class="field"><button type="submit" class="btn btn-primary">Save School Branding</button></div>
      </form>
    </div>

    <div class="panel-card rise-in">
      <div class="panel-header"><h3>Subscription &amp; License ($300/yr Benchmark / Custom NGN or USD)</h3></div>
      <p class="muted">
        Current Plan: <strong>${s.subscription_plan || "Annual Pro"}</strong> •
        Benchmark Annual Fee: <strong>$${Number(s.annual_price_usd || 300).toLocaleString()} / ₦${Number(s.annual_price_ngn || 300000).toLocaleString()}</strong> •
        Status: <strong>${s.license_status || "ACTIVE"}</strong>
      </p>
      <form id="sub-renew-form" class="form-grid-3">
        <div class="field"><label>Add Days</label><input type="number" id="sub-days" value="365" min="30" /></div>
        <div class="field"><label>Payment Amount</label><input type="number" id="sub-amt" value="${s.billing_currency === "NGN" ? s.annual_price_ngn || 300000 : s.annual_price_usd || 300}" /></div>
        <div class="field"><label>&nbsp;</label><button type="submit" class="btn btn-secondary">Renew Subscription</button></div>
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
        current_session: document.getElementById("br-sess").value,
        current_term: document.getElementById("br-term").value,
        resumption_date: document.getElementById("br-res").value,
      };
      if (logoData) body.logo_data = logoData;
      await apiRequest(`/schools/${s.id}/branding`, { method: "PUT", body });
      showToast("School branding updated.");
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
      await apiRequest(`/schools/${s.id}/subscription`, {
        method: "POST",
        body: {
          add_days: Number(document.getElementById("sub-days").value),
          payment_amount: Number(document.getElementById("sub-amt").value),
        },
      });
      showToast("Subscription renewed.");
      await loadPortalData();
      updateTopbarAndSubscription();
      renderSchoolSubSection(outlet);
    } catch (err) {
      showToast(err.message, "error");
    }
  });
}

async function renderStudentParentSection(outlet) {
  const st = state.session.student;
  const testsHtml = (state.cbtTests || [])
    .map(
      (t) => `
      <div class="panel-card" style="margin-bottom:0.85rem;">
        <div class="panel-header">
          <div><strong>${t.title}</strong> <span class="muted">(${t.duration_minutes} mins • ${t.question_count} questions)</span></div>
          <button type="button" class="btn btn-sm btn-primary" data-take-cbt="${t.id}">Start CBT Exam</button>
        </div>
      </div>`
    )
    .join("");

  outlet.innerHTML = `
    <div class="panel-card rise-in">
      <div class="panel-header">
        <h3>Official Student Report Card</h3>
        <button type="button" id="stu-open-rc" class="btn btn-primary">View / Print / Export CSV</button>
      </div>
      <p class="muted">Student: <strong>${st.full_name}</strong> • Admission No: <strong>${st.admission_number}</strong></p>
    </div>

    <div class="panel-card rise-in">
      <div class="panel-header"><h3>Available Active &amp; Unlocked CBT Exams</h3></div>
      ${testsHtml || `<p class="muted">No active, unlocked CBT exam available for your class right now.</p>`}
    </div>
  `;

  document.getElementById("stu-open-rc").addEventListener("click", () => openReportCardModal(st.id));

  outlet.querySelectorAll("[data-take-cbt]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const testId = Number(btn.getAttribute("data-take-cbt"));
      const test = state.cbtTests.find((item) => item.id === testId);
      if (!test) return;

      const qHtml = (test.questions || [])
        .map(
          (q, idx) => `
          <div class="panel-card" style="margin-bottom:0.75rem;">
            <p><strong>Q${idx + 1}.</strong> ${q.question_text} <small class="muted">(${q.marks} mk)</small></p>
            ${["A", "B", "C", "D"]
              .map(
                (opt) => `
              <label style="display:block;margin:4px 0;">
                <input type="radio" name="cbt_q_${q.id}" value="${opt}" /> ${opt}. ${q["option_" + opt.toLowerCase()]}
              </label>`
              )
              .join("")}
          </div>`
        )
        .join("");

      openModal({
        title: `CBT Exam — ${test.title}`,
        html: `
          <form id="student-cbt-submit-form">
            ${qHtml || "<p>No questions found.</p>"}
            <button type="submit" class="btn btn-primary btn-block">Submit CBT Exam</button>
          </form>
        `,
      });

      document.getElementById("student-cbt-submit-form").addEventListener("submit", async (ev) => {
        ev.preventDefault();
        const answers = (test.questions || []).map((q) => {
          const checked = document.querySelector(`input[name="cbt_q_${q.id}"]:checked`);
          return { question_id: q.id, selected_option: checked ? checked.value : null };
        });
        try {
          const res = await apiRequest(`/cbt/tests/${test.id}/submit`, {
            method: "POST",
            body: { student_id: st.id, answers },
          });
          closeModal();
          showToast(`Submitted! Score: ${res.score_obtained} / ${res.total_marks} (${res.percentage}%)`);
        } catch (err) {
          showToast(err.message, "error");
        }
      });
    });
  });
}

// --- Boot & Event Listeners ---
async function enterPortal() {
  document.getElementById("auth-view").classList.add("hidden");
  document.getElementById("portal-shell").classList.remove("hidden");
  updateTopbarAndSubscription();
  renderNav();
  await loadPortalData();
  updateTopbarAndSubscription();
  renderNav();
  await renderActiveSection();
}

document.addEventListener("DOMContentLoaded", async () => {
  await hydratePublicSchool("AL-HILAL");

  document.querySelectorAll(".tab-pill").forEach((tab) => {
    tab.addEventListener("click", () => {
      document.querySelectorAll(".tab-pill").forEach((t) => t.classList.remove("active"));
      tab.classList.add("active");
      const mode = tab.getAttribute("data-auth-mode");
      document.getElementById("staff-login-form").classList.toggle("hidden", mode !== "staff");
      document.getElementById("student-login-form").classList.toggle("hidden", mode !== "student");
    });
  });

  document.getElementById("staff-login-form").addEventListener("submit", async (e) => {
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

  document.getElementById("student-login-form").addEventListener("submit", async (e) => {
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

  document.getElementById("logout-btn").addEventListener("click", () => {
    clearSession();
    state.session = null;
    document.getElementById("portal-shell").classList.add("hidden");
    document.getElementById("auth-view").classList.remove("hidden");
  });

  document.getElementById("sidebar-toggle").addEventListener("click", () => {
    document.getElementById("sidebar").classList.toggle("open");
  });

  document.getElementById("modal-close-btn").addEventListener("click", closeModal);
  document.getElementById("modal-backdrop").addEventListener("click", (e) => {
    if (e.target.id === "modal-backdrop") closeModal();
  });
  document.getElementById("modal-print-btn").addEventListener("click", () => window.print());
  document.getElementById("modal-csv-btn").addEventListener("click", () => {
    exportCsv(state.latestCsvRows, state.latestCsvFilename);
  });

  const existingSession = loadSession();
  if (existingSession?.access_token) {
    state.session = existingSession;
    await enterPortal();
  }
});
