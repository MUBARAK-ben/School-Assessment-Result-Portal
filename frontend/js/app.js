(() => {
  const state = {
    bootstrap: null,
    activeTermId: null,
    structure: { sections: [], classes: [], subjects: [] },
    students: [],
    teachers: [],
    currentScoreRows: [],
  };

  const el = (id) => document.getElementById(id);

  function notify(msg, type = "success") {
    const area = el("toastArea");
    if (!area) return;
    const box = document.createElement("div");
    box.className = `toast ${type}`;
    box.textContent = msg;
    area.appendChild(box);
    setTimeout(() => box.remove(), 4200);
  }

  function applySubscriptionBanner(sub) {
    const banner = el("subBanner");
    const badge = el("subBadge");
    if (!sub) return;

    const status = sub.status || "ACTIVE";
    const days = sub.days_remaining ?? 365;
    badge.textContent = `Annual License: ${status} (${days}d)`;

    if (status === "EXPIRED") {
      banner.textContent = `Annual subscription expired on ${String(sub.expires_at).slice(0, 10)}. Renew in Admin -> Annual Subscription & Settings.`;
      banner.className = "sub-banner expired";
      banner.classList.remove("hidden");
    } else if (status === "DUE_SOON" || status === "GRACE_PERIOD") {
      banner.textContent = `Annual license status: ${status} (${days} days left; expires ${String(sub.expires_at).slice(0, 10)}).`;
      banner.className = "sub-banner";
      banner.classList.remove("hidden");
    } else {
      banner.classList.add("hidden");
    }
  }

  function applyBrandingAndTerms(boot) {
    state.bootstrap = boot;
    const s = boot.settings || {};
    el("brandSchoolName").textContent = s.school_name || "AL-HILAL MODEL ACADEMY";
    el("brandMotto").textContent = s.motto || "";
    el("brandCrest").textContent = (s.school_code || "AH").slice(0, 2).toUpperCase();

    const activeTerm = boot.active_term;
    state.activeTermId = activeTerm ? activeTerm.id : null;
    el("activeTermBadge").textContent = `Term: ${activeTerm ? activeTerm.label : "Unset"}`;

    const lookupTerm = el("lookupTerm");
    const terms = boot.terms || [];
    lookupTerm.innerHTML = terms
      .map((t) => `<option value="${t.id}" ${t.is_active ? "selected" : ""}>${t.label}</option>`)
      .join("");

    applySubscriptionBanner(boot.subscription);
  }

  function switchMainView(viewName) {
    const isParent = viewName === "parent";
    el("parentView").classList.toggle("hidden", !isParent);
    el("staffView").classList.toggle("hidden", isParent);
    el("tabParentBtn").classList.toggle("active", isParent);
    el("tabStaffBtn").classList.toggle("active", !isParent);
  }

  function switchSubTab(subtabName) {
    document.querySelectorAll(".sub-tab-btn").forEach((b) => {
      b.classList.toggle("active", b.dataset.subtab === subtabName);
    });
    document.querySelectorAll(".subtab-panel").forEach((panel) => {
      panel.classList.toggle("hidden", panel.id !== `subtab-${subtabName}`);
    });
    if (subtabName === "subscription" && AuthManager.isAdmin()) {
      loadSubscriptionAndSettings();
    }
  }

  function syncRoleVisibility() {
    const user = AuthManager.getUser();
    const authed = AuthManager.isAuthenticated();
    el("loginCard").classList.toggle("hidden", authed);
    el("workspaceShell").classList.toggle("hidden", !authed);
    el("sessionUserBadge").classList.toggle("hidden", !authed);
    el("logoutBtn").classList.toggle("hidden", !authed);

    if (authed && user) {
      el("sessionUserBadge").textContent = `${user.full_name} (${user.role.toUpperCase()})`;
      el("wsUserHeading").textContent = `${user.full_name}`;
      el("wsUserSub").textContent = `Role: ${user.role.toUpperCase()} • Staff ID: ${user.staff_id}`;
    }

    const adminOnly = AuthManager.isAdmin();
    document.querySelectorAll(".admin-only").forEach((node) => {
      node.classList.toggle("hidden", !adminOnly);
    });
  }

  function populateSelectors() {
    const classes = state.structure.classes || [];
    const subjects = state.structure.subjects || [];
    const sections = state.structure.sections || [];
    const sessions = state.bootstrap?.sessions || [];

    const clsOptions = classes.map((c) => `<option value="${c.id}">${c.name}</option>`).join("");
    const subjOptions = subjects.map((s) => `<option value="${s.id}">${s.name}</option>`).join("");

    ["classAttClass", "scoreClassSelect", "stuClass", "assignClassSelect", "promoteFromClass", "promoteToClass"].forEach(
      (id) => {
        if (el(id)) el(id).innerHTML = clsOptions;
      }
    );

    ["classAttSubject", "assignSubjectSelect"].forEach((id) => {
      if (el(id)) el(id).innerHTML = subjOptions;
    });

    if (el("scoreSubjectSelect")) {
      el("scoreSubjectSelect").innerHTML =
        `<option value="">All Subjects (Broadsheet)</option>` + subjOptions;
    }

    if (el("classSectionSelect")) {
      el("classSectionSelect").innerHTML = sections
        .map((sec) => `<option value="${sec.id}">${sec.name}</option>`)
        .join("");
    }

    if (el("termSessionSelect")) {
      el("termSessionSelect").innerHTML = sessions
        .map((ses) => `<option value="${ses.id}">${ses.name}</option>`)
        .join("");
    }

    if (el("assignTeacherSelect")) {
      el("assignTeacherSelect").innerHTML = (state.teachers || [])
        .map((t) => `<option value="${t.id}">${t.full_name} (${t.staff_id})</option>`)
        .join("");
    }

    if (el("payStudentSelect")) {
      el("payStudentSelect").innerHTML = (state.students || [])
        .map((st) => `<option value="${st.id}">${st.admission_number} — ${st.full_name} (Bal: ₦${st.fee_balance})</option>`)
        .join("");
    }
  }

  async function loadWorkspaceData() {
    syncRoleVisibility();
    if (!AuthManager.isAuthenticated()) return;

    try {
      const struct = await ApiClient.getAcademicStructure();
      state.structure = struct;

      if (AuthManager.isAdmin()) {
        const [ov, stuRes, tchRes] = await Promise.all([
          ApiClient.getAdminOverview(),
          ApiClient.getStudents(),
          ApiClient.getTeachers(),
        ]);
        state.students = stuRes.students || [];
        state.teachers = tchRes.teachers || [];
        renderKpis(ov);
        renderStudentsTable(state.students);
        await Promise.all([loadPins(), loadGradingRules()]);
      } else {
        const assignRes = await ApiClient.getTeacherAssignments(state.activeTermId);
        renderKpis({
          active_term: assignRes.term?.label || "Active Term",
          assigned_classes: (assignRes.assignments || []).length,
          role: "TEACHER",
        });
      }

      populateSelectors();
      await Promise.all([loadSchoolAttendance(), loadClassAttendance()]);
      if (state.structure.classes.length > 0) {
        await loadScoreSheet();
      }
    } catch (err) {
      notify(err.message, "error");
    }
  }

  function renderKpis(ov) {
    const grid = el("kpiGrid");
    const items = AuthManager.isAdmin()
      ? [
          ["Students", ov.students_count ?? 0],
          ["Teachers", ov.teachers_count ?? 0],
          ["Classes", ov.classes_count ?? 0],
          ["Active PINs", ov.active_pins_count ?? 0],
          ["Outstanding Fees", `₦${Number(ov.outstanding_fees || 0).toLocaleString()}`],
          ["Subscription", `${ov.subscription_status || "ACTIVE"} (${ov.days_remaining ?? 365}d)`],
        ]
      : [
          ["Active Term", ov.active_term || "-"],
          ["My Assignments", ov.assigned_classes ?? 0],
          ["Portal Role", ov.role || "TEACHER"],
        ];
    grid.innerHTML = items
      .map(
        ([label, val]) =>
          `<div class="kpi-card"><div class="kpi-label">${label}</div><div class="kpi-val">${val}</div></div>`
      )
      .join("");
  }

  async function loadSchoolAttendance() {
    const res = await ApiClient.getSchoolAttendance();
    const logs = res.logs || [];
    el("schoolAttBody").innerHTML = logs
      .slice(0, 12)
      .map(
        (l) => `<tr>
          <td>${l.teacher_name || l.staff_id}</td>
          <td>${l.attendance_date}</td>
          <td>${String(l.sign_in_time).slice(11, 16)}</td>
          <td>${l.sign_out_time ? String(l.sign_out_time).slice(11, 16) : "-"}</td>
          <td><span class="pill pill-emerald">${l.status}</span></td>
        </tr>`
      )
      .join("") || `<tr><td colspan="5" class="muted-text">No school attendance logs yet.</td></tr>`;
  }

  async function loadClassAttendance() {
    const res = await ApiClient.getClassAttendance();
    const logs = res.logs || [];
    el("classAttBody").innerHTML = logs
      .slice(0, 12)
      .map(
        (l) => `<tr>
          <td>${l.class_name}</td>
          <td>${l.subject_name}</td>
          <td>${l.period_label}</td>
          <td>${l.status}</td>
          <td>${
            !l.exited_at
              ? `<button type="button" class="btn btn-outline btn-sm" onclick="window.__exitClass(${l.id})">Exit</button>`
              : "Done"
          }</td>
        </tr>`
      )
      .join("") || `<tr><td colspan="5" class="muted-text">No classroom sessions logged yet.</td></tr>`;
  }

  window.__exitClass = async (logId) => {
    try {
      await ApiClient.classSignOut({ log_id: logId });
      notify("Signed out of classroom session.");
      await loadClassAttendance();
    } catch (err) {
      notify(err.message, "error");
    }
  };

  async function loadScoreSheet() {
    const classId = Number(el("scoreClassSelect").value);
    if (!classId) return;
    const subjectId = el("scoreSubjectSelect").value ? Number(el("scoreSubjectSelect").value) : null;
    const res = await ApiClient.getResultSheet({
      class_id: classId,
      subject_id: subjectId,
      term_id: state.activeTermId,
    });

    const flatRows = [];
    (res.rows || []).forEach((stRow) => {
      (stRow.subjects || []).forEach((sub) => {
        flatRows.push({
          position: stRow.position,
          student_id: stRow.student_id,
          admission_number: stRow.admission_number,
          full_name: stRow.full_name,
          average_score: stRow.average_score,
          subject_id: sub.subject_id,
          subject_name: sub.subject_name,
          ca_score: sub.ca_score,
          exam_score: sub.exam_score,
          total_score: sub.total_score,
          grade: sub.grade,
        });
      });
    });

    state.currentScoreRows = flatRows;
    el("scoresSheetBody").innerHTML =
      flatRows
        .map(
          (r, idx) => `<tr>
            <td><strong>#${r.position}</strong></td>
            <td class="mono-text">${r.admission_number}</td>
            <td>${r.full_name}</td>
            <td>${r.subject_name}</td>
            <td><input class="score-input" type="number" step="0.5" min="0" max="100" data-idx="${idx}" data-field="ca_score" value="${r.ca_score}" /></td>
            <td><input class="score-input" type="number" step="0.5" min="0" max="100" data-idx="${idx}" data-field="exam_score" value="${r.exam_score}" /></td>
            <td><strong>${r.total_score}</strong></td>
            <td><span class="pill pill-emerald">${r.grade}</span></td>
            <td>${r.average_score}</td>
          </tr>`
        )
        .join("") || `<tr><td colspan="9" class="muted-text">No students or subjects in this selection.</td></tr>`;
  }

  function renderStudentsTable(list) {
    el("studentsDirectoryBody").innerHTML =
      list
        .map(
          (st) => `<tr>
            <td class="mono-text">${st.admission_number}</td>
            <td>${st.full_name}</td>
            <td>${st.class_name}</td>
            <td>₦${Number(st.amount_paid || 0).toLocaleString()}</td>
            <td>₦${Number(st.fee_balance || 0).toLocaleString()}</td>
            <td><span class="pill ${st.fee_cleared ? "pill-emerald" : "pill-gold"}">${
            st.fee_cleared ? "CLEARED" : "PENDING"
          }</span></td>
            <td>
              <button type="button" class="btn btn-outline btn-sm" onclick="window.__toggleFee(${st.id}, ${!st.fee_cleared}, ${st.fee_balance})">
                ${st.fee_cleared ? "Mark Pending" : "Clear Fee"}
              </button>
            </td>
          </tr>`
        )
        .join("") || `<tr><td colspan="7" class="muted-text">No students found.</td></tr>`;
  }

  window.__toggleFee = async (studentId, nextCleared, bal) => {
    try {
      await ApiClient.updateStudentFeeStatus(studentId, {
        fee_cleared: nextCleared,
        fee_balance: nextCleared ? 0 : bal || 10000,
      });
      notify("Student fee status updated.");
      const res = await ApiClient.getStudents();
      state.students = res.students || [];
      renderStudentsTable(state.students);
      populateSelectors();
    } catch (err) {
      notify(err.message, "error");
    }
  };

  async function loadPins() {
    const res = await ApiClient.getPins(state.activeTermId);
    const pins = res.pins || [];
    el("pinsTableBody").innerHTML =
      pins
        .slice(0, 30)
        .map(
          (p) => `<tr>
            <td class="mono-text">${p.serial_number}</td>
            <td class="mono-text"><strong>${p.pin_code}</strong></td>
            <td>${p.batch_code}</td>
            <td>${p.uses_count}/${p.max_uses}</td>
            <td><span class="pill ${p.is_active ? "pill-emerald" : "pill-gold"}">${
            p.is_active ? "ACTIVE" : "DISABLED"
          }</span></td>
            <td class="btn-row">
              <button type="button" class="btn btn-outline btn-sm" onclick="window.__rotatePin(${p.id})">Rotate</button>
              <button type="button" class="btn btn-outline btn-sm" onclick="window.__togglePin(${p.id})">${
            p.is_active ? "Disable" : "Enable"
          }</button>
            </td>
          </tr>`
        )
        .join("") || `<tr><td colspan="6" class="muted-text">No result PINs generated yet.</td></tr>`;
  }

  window.__rotatePin = async (pinId) => {
    try {
      const r = await ApiClient.rotatePin(pinId);
      notify(`${r.message} New PIN: ${r.pin.pin_code}`);
      await loadPins();
    } catch (err) {
      notify(err.message, "error");
    }
  };

  window.__togglePin = async (pinId) => {
    try {
      await ApiClient.togglePin(pinId);
      notify("Result PIN status toggled.");
      await loadPins();
    } catch (err) {
      notify(err.message, "error");
    }
  };

  async function loadGradingRules() {
    const res = await ApiClient.getGradingRules();
    const rules = res.rules || [];
    el("gradingRulesBody").innerHTML = rules
      .map(
        (r) => `<tr>
          <td><strong>${r.grade}</strong></td>
          <td>${r.min_score} - ${r.max_score}</td>
          <td>${r.remark}</td>
        </tr>`
      )
      .join("");
  }

  async function loadSubscriptionAndSettings() {
    try {
      const [subData, auditData] = await Promise.all([
        ApiClient.getSubscription(),
        ApiClient.getAuditLogs(),
      ]);
      const sub = subData.subscription || {};
      applySubscriptionBanner(sub);

      el("subStatusSummary").innerHTML = `
        <div><strong>Status:</strong> ${sub.status} (${sub.days_remaining} days remaining)</div>
        <div><strong>Plan:</strong> ${sub.plan_name} — Annual Fee: ₦${Number(sub.annual_fee_amount || 0).toLocaleString()}</div>
        <div><strong>Expires At:</strong> ${String(sub.expires_at || "").slice(0, 10)} (Grace: ${sub.grace_period_days} days)</div>
        <div><strong>Last Receipt Ref:</strong> <code>${sub.last_renewal_ref || "-"}</code></div>
      `;

      el("renewalHistoryBody").innerHTML =
        (subData.history || [])
          .map(
            (h) => `<tr>
              <td class="mono-text">${h.receipt_ref}</td>
              <td>${h.plan_name}</td>
              <td>₦${Number(h.amount_paid || 0).toLocaleString()}</td>
              <td>${String(h.previous_expiry).slice(0, 10)}</td>
              <td><strong>${String(h.new_expiry).slice(0, 10)}</strong></td>
              <td>${h.renewed_by}</td>
            </tr>`
          )
          .join("") || `<tr><td colspan="6" class="muted-text">No renewals recorded yet.</td></tr>`;

      const s = state.bootstrap?.settings || {};
      el("setSchoolName").value = s.school_name || "";
      el("setMotto").value = s.motto || "";
      el("setPrincipal").value = s.principal_name || "";
      el("setResumption").value = s.next_term_resumption || "";
      el("setResultsPublished").checked = Boolean(s.results_published);
      el("setResultsLocked").checked = Boolean(s.results_locked);
      el("setGradingLocked").checked = Boolean(s.grading_locked);
      el("setEnforceFees").checked = Boolean(s.enforce_fee_clearance);
      el("setEnforceSub").checked = Boolean(sub.enforce_subscription);

      el("auditLogsBody").innerHTML = (auditData.logs || [])
        .slice(0, 20)
        .map(
          (a) => `<tr>
            <td>${a.actor_username}</td>
            <td>${a.actor_role}</td>
            <td><strong>${a.action}</strong></td>
            <td>${a.detail}</td>
            <td class="mono-text">${String(a.created_at).slice(0, 19).replace("T", " ")}</td>
          </tr>`
        )
        .join("");
    } catch (err) {
      notify(err.message, "error");
    }
  }

  function renderReportCard(data) {
    const box = el("resultSheetContainer");
    box.classList.remove("hidden");
    el("printResultBtn").classList.remove("hidden");

    el("repSchoolName").textContent = data.school.name;
    el("repMotto").textContent = data.school.motto;
    el("repAddress").textContent = `${data.school.address} • ${data.school.contact_phone}`;
    el("repTermLabel").textContent = data.term_label;
    el("repVerificationCode").textContent = `Ref: ${data.verification_code}`;

    const st = data.student;
    el("repStudentMeta").innerHTML = `
      <div><strong>Student:</strong> ${st.full_name}</div>
      <div><strong>Admission No:</strong> <code>${st.admission_number}</code></div>
      <div><strong>Class:</strong> ${st.class_name} (${st.section_name})</div>
      <div><strong>Attendance:</strong> ${st.days_present}/${st.days_total} days</div>
    `;

    const sum = data.summary;
    el("repSummaryStrip").innerHTML = `
      <div class="sum-box"><div class="small-text muted-text">Subjects</div><strong>${sum.subjects_count}</strong></div>
      <div class="sum-box"><div class="small-text muted-text">Total Score</div><strong>${sum.total_score}</strong></div>
      <div class="sum-box"><div class="small-text muted-text">Average</div><strong>${sum.average_score}%</strong></div>
      <div class="sum-box"><div class="small-text muted-text">Grade / Remark</div><strong>${sum.overall_grade} (${sum.overall_remark})</strong></div>
      <div class="sum-box"><div class="small-text muted-text">Class Position</div><strong>${sum.class_position}</strong></div>
    `;

    el("repSubjectsBody").innerHTML =
      (data.subjects || [])
        .map(
          (sub) => `<tr>
            <td>${sub.subject_name}</td>
            <td class="mono-text">${sub.subject_code}</td>
            <td>${sub.ca_score}</td>
            <td>${sub.exam_score}</td>
            <td><strong>${sub.total_score}</strong></td>
            <td><span class="pill pill-emerald">${sub.grade}</span></td>
            <td>${sub.remark}</td>
          </tr>`
        )
        .join("") || `<tr><td colspan="7" class="muted-text">No subject scores recorded for this term yet.</td></tr>`;

    const rm = data.remarks || {};
    el("repRemarksGrid").innerHTML = `
      <div class="card">
        <strong>Class Teacher's Remark</strong>
        <p class="small-text mt-md">${rm.teacher_remark || "-"}</p>
      </div>
      <div class="card">
        <strong>Principal's Remark</strong>
        <p class="small-text mt-md">${rm.principal_remark || "-"}</p>
        <p class="small-text muted-text">Next Term Resumption: ${data.school.next_term_resumption || "-"}</p>
      </div>
    `;

    el("repGradingScale").innerHTML = (data.grading_scale || [])
      .map((g) => `<span class="scale-chip">${g.grade}: ${g.min_score}-${g.max_score} (${g.remark})</span>`)
      .join("");
  }

  function bindEvents() {
    el("tabParentBtn").addEventListener("click", () => switchMainView("parent"));
    el("tabStaffBtn").addEventListener("click", () => switchMainView("staff"));

    document.querySelectorAll(".sub-tab-btn").forEach((btn) => {
      btn.addEventListener("click", () => switchSubTab(btn.dataset.subtab));
    });

    el("fillAdminDemoBtn").addEventListener("click", () => {
      el("loginIdentifier").value = "admin";
      el("loginPassword").value = "Admin@123";
    });
    el("fillTeacherDemoBtn").addEventListener("click", () => {
      el("loginIdentifier").value = "TCH-001";
      el("loginPassword").value = "Teacher@123";
    });

    el("staffLoginForm").addEventListener("submit", async (e) => {
      e.preventDefault();
      try {
        await AuthManager.login(el("loginIdentifier").value, el("loginPassword").value);
        notify("Signed in successfully.");
        await loadWorkspaceData();
      } catch (err) {
        notify(err.message, "error");
      }
    });

    el("logoutBtn").addEventListener("click", async () => {
      await AuthManager.logout();
      notify("Signed out.");
      syncRoleVisibility();
    });

    el("resultLookupForm").addEventListener("submit", async (e) => {
      e.preventDefault();
      try {
        const res = await ApiClient.lookupResult({
          admission_number: el("lookupAdmission").value,
          pin_code: el("lookupPin").value,
          term_id: Number(el("lookupTerm").value),
        });
        renderReportCard(res);
        notify("Result verified.");
      } catch (err) {
        notify(err.message, "error");
      }
    });

    el("printResultBtn").addEventListener("click", () => window.print());

    el("schoolSignInBtn").addEventListener("click", async () => {
      try {
        const r = await ApiClient.schoolSignIn({
          term_id: state.activeTermId,
          note: el("schoolAttNote").value,
        });
        notify(r.message);
        await loadSchoolAttendance();
      } catch (err) {
        notify(err.message, "error");
      }
    });

    el("schoolSignOutBtn").addEventListener("click", async () => {
      try {
        const r = await ApiClient.schoolSignOut({ note: el("schoolAttNote").value });
        notify(r.message);
        await loadSchoolAttendance();
      } catch (err) {
        notify(err.message, "error");
      }
    });

    el("exportSchoolAttBtn").addEventListener("click", async () => {
      try {
        await ApiClient.exportAttendanceCsv();
        notify("School attendance CSV downloaded.");
      } catch (err) {
        notify(err.message, "error");
      }
    });

    el("classSignInBtn").addEventListener("click", async () => {
      try {
        const r = await ApiClient.classSignIn({
          class_id: Number(el("classAttClass").value),
          subject_id: Number(el("classAttSubject").value),
          term_id: state.activeTermId,
          period_label: el("classAttPeriod").value,
          topic_note: el("classAttTopic").value,
        });
        notify(r.message);
        await loadClassAttendance();
      } catch (err) {
        notify(err.message, "error");
      }
    });

    el("classSignOutBtn").addEventListener("click", async () => {
      try {
        const res = await ApiClient.getClassAttendance();
        const active = (res.logs || []).find((x) => !x.exited_at);
        if (!active) {
          notify("No active classroom session found.", "error");
          return;
        }
        const r = await ApiClient.classSignOut({ log_id: active.id });
        notify(r.message);
        await loadClassAttendance();
      } catch (err) {
        notify(err.message, "error");
      }
    });

    el("loadScoresBtn").addEventListener("click", () => loadScoreSheet().catch((e) => notify(e.message, "error")));

    el("scoresSheetBody").addEventListener("input", (e) => {
      const inp = e.target.closest(".score-input");
      if (!inp) return;
      const idx = Number(inp.dataset.idx);
      const field = inp.dataset.field;
      if (state.currentScoreRows[idx]) {
        state.currentScoreRows[idx][field] = Number(inp.value || 0);
      }
    });

    el("saveScoresBtn").addEventListener("click", async () => {
      try {
        const items = state.currentScoreRows.map((r) => ({
          student_id: r.student_id,
          subject_id: r.subject_id,
          term_id: state.activeTermId,
          ca_score: Number(r.ca_score || 0),
          exam_score: Number(r.exam_score || 0),
        }));
        const res = await ApiClient.saveScoresBatch(items);
        notify(res.message);
        await loadScoreSheet();
      } catch (err) {
        notify(err.message, "error");
      }
    });

    el("exportResultsCsvBtn").addEventListener("click", async () => {
      try {
        await ApiClient.exportResultsCsv(Number(el("scoreClassSelect").value), state.activeTermId);
        notify("Results CSV downloaded.");
      } catch (err) {
        notify(err.message, "error");
      }
    });

    el("createStudentForm").addEventListener("submit", async (e) => {
      e.preventDefault();
      try {
        const due = Number(el("stuFeeDue").value || 0);
        const paid = Number(el("stuFeePaid").value || 0);
        const bal = Math.max(0, due - paid);
        await ApiClient.createStudent({
          admission_number: el("stuAdmNo").value,
          full_name: el("stuFullName").value,
          class_id: Number(el("stuClass").value),
          gender: el("stuGender").value,
          guardian_name: el("stuGuardian").value,
          guardian_phone: el("stuPhone").value,
          total_fee_due: due,
          amount_paid: paid,
          fee_balance: bal,
          fee_cleared: bal <= 0,
        });
        notify("Student enrolled.");
        e.target.reset();
        await loadWorkspaceData();
      } catch (err) {
        notify(err.message, "error");
      }
    });

    el("feePaymentForm").addEventListener("submit", async (e) => {
      e.preventDefault();
      try {
        const res = await ApiClient.recordFeePayment({
          student_id: Number(el("payStudentSelect").value),
          term_id: state.activeTermId,
          amount: Number(el("payAmount").value),
          payment_method: el("payMethod").value,
          note: el("payNote").value,
        });
        notify(res.message);
        const rcp = res.receipt;
        el("latestReceiptBox").classList.remove("hidden");
        el("latestReceiptBox").innerHTML = `
          <strong>Official Bursary Receipt: ${rcp.receipt_number}</strong><br/>
          Student: ${rcp.student_name} (${rcp.admission_number})<br/>
          Amount Paid: ₦${Number(rcp.amount).toLocaleString()} • Balance Left: ₦${Number(rcp.remaining_balance).toLocaleString()}
        `;
        e.target.reset();
        await loadWorkspaceData();
      } catch (err) {
        notify(err.message, "error");
      }
    });

    el("promoteClassForm").addEventListener("submit", async (e) => {
      e.preventDefault();
      try {
        const res = await ApiClient.promoteStudents({
          from_class_id: Number(el("promoteFromClass").value),
          to_class_id: Number(el("promoteToClass").value),
          carry_over_balance: true,
        });
        notify(res.message);
        await loadWorkspaceData();
      } catch (err) {
        notify(err.message, "error");
      }
    });

    el("studentSearchInput").addEventListener("input", (e) => {
      const q = e.target.value.trim().toLowerCase();
      const filtered = state.students.filter(
        (s) =>
          s.full_name.toLowerCase().includes(q) ||
          s.admission_number.toLowerCase().includes(q)
      );
      renderStudentsTable(filtered);
    });

    el("createSessionForm").addEventListener("submit", async (e) => {
      e.preventDefault();
      try {
        await ApiClient.createSession({ name: el("sessionNameInput").value, set_current: true });
        notify("Academic session created & activated.");
        e.target.reset();
        const boot = await ApiClient.bootstrap();
        applyBrandingAndTerms(boot);
        await loadWorkspaceData();
      } catch (err) {
        notify(err.message, "error");
      }
    });

    el("createTermForm").addEventListener("submit", async (e) => {
      e.preventDefault();
      try {
        await ApiClient.createTerm({
          session_id: Number(el("termSessionSelect").value),
          name: el("termNameInput").value,
          set_active: true,
        });
        notify("Term created & activated.");
        e.target.reset();
        const boot = await ApiClient.bootstrap();
        applyBrandingAndTerms(boot);
        await loadWorkspaceData();
      } catch (err) {
        notify(err.message, "error");
      }
    });

    el("createClassForm").addEventListener("submit", async (e) => {
      e.preventDefault();
      try {
        await ApiClient.createClass({
          section_id: Number(el("classSectionSelect").value),
          name: el("classNameInput").value,
        });
        notify("Class added.");
        e.target.reset();
        await loadWorkspaceData();
      } catch (err) {
        notify(err.message, "error");
      }
    });

    el("createSubjectForm").addEventListener("submit", async (e) => {
      e.preventDefault();
      try {
        await ApiClient.createSubject({
          name: el("subjectNameInput").value,
          code: el("subjectCodeInput").value,
        });
        notify("Subject added.");
        e.target.reset();
        await loadWorkspaceData();
      } catch (err) {
        notify(err.message, "error");
      }
    });

    el("createTeacherForm").addEventListener("submit", async (e) => {
      e.preventDefault();
      try {
        const res = await ApiClient.createTeacher({
          full_name: el("teacherFullName").value,
          staff_id: el("teacherStaffId").value,
        });
        notify(`${res.message} Default password: ${res.teacher.default_password}`);
        e.target.reset();
        await loadWorkspaceData();
      } catch (err) {
        notify(err.message, "error");
      }
    });

    el("assignTeacherForm").addEventListener("submit", async (e) => {
      e.preventDefault();
      try {
        const res = await ApiClient.assignTeacher({
          teacher_id: Number(el("assignTeacherSelect").value),
          class_id: Number(el("assignClassSelect").value),
          subject_id: Number(el("assignSubjectSelect").value),
          term_id: state.activeTermId,
        });
        notify(res.message);
        await loadWorkspaceData();
      } catch (err) {
        notify(err.message, "error");
      }
    });

    el("generatePinsForm").addEventListener("submit", async (e) => {
      e.preventDefault();
      try {
        const res = await ApiClient.generatePins({
          term_id: state.activeTermId,
          quantity: Number(el("pinQtyInput").value),
          max_uses: Number(el("pinMaxUsesInput").value),
          batch_code: el("pinBatchInput").value || undefined,
        });
        notify(res.message);
        await loadPins();
      } catch (err) {
        notify(err.message, "error");
      }
    });

    el("exportPinsCsvBtn").addEventListener("click", async () => {
      try {
        await ApiClient.exportPinsCsv(state.activeTermId);
        notify("Result PINs CSV downloaded.");
      } catch (err) {
        notify(err.message, "error");
      }
    });

    el("createGradeRuleForm").addEventListener("submit", async (e) => {
      e.preventDefault();
      try {
        await ApiClient.createGradingRule({
          grade: el("gradeLetterInput").value,
          min_score: Number(el("gradeMinInput").value),
          max_score: Number(el("gradeMaxInput").value),
          remark: el("gradeRemarkInput").value,
        });
        notify("Grading rule saved.");
        e.target.reset();
        await loadGradingRules();
      } catch (err) {
        notify(err.message, "error");
      }
    });

    el("renewSubscriptionForm").addEventListener("submit", async (e) => {
      e.preventDefault();
      try {
        const res = await ApiClient.renewSubscription({
          years: Number(el("renewYearsSelect").value),
          amount_paid: Number(el("renewAmountInput").value),
          plan_name: el("renewPlanInput").value,
          payment_ref: el("renewRefInput").value || undefined,
          notes: el("renewNotesInput").value,
        });
        notify(res.message);
        el("renewRefInput").value = "";
        await loadSubscriptionAndSettings();
      } catch (err) {
        notify(err.message, "error");
      }
    });

    el("schoolSettingsForm").addEventListener("submit", async (e) => {
      e.preventDefault();
      try {
        await ApiClient.updateSettings({
          school_name: el("setSchoolName").value,
          motto: el("setMotto").value,
          principal_name: el("setPrincipal").value,
          next_term_resumption: el("setResumption").value,
          results_published: el("setResultsPublished").checked,
          results_locked: el("setResultsLocked").checked,
          grading_locked: el("setGradingLocked").checked,
          enforce_fee_clearance: el("setEnforceFees").checked,
          enforce_subscription: el("setEnforceSub").checked,
        });
        notify("Portal settings updated.");
        const boot = await ApiClient.bootstrap();
        applyBrandingAndTerms(boot);
        await loadSubscriptionAndSettings();
      } catch (err) {
        notify(err.message, "error");
      }
    });
  }

  async function init() {
    bindEvents();
    try {
      const boot = await ApiClient.bootstrap();
      applyBrandingAndTerms(boot);
    } catch (err) {
      notify(`Failed to load portal bootstrap: ${err.message}`, "error");
    }

    const restored = await AuthManager.restoreSession();
    if (restored) {
      await loadWorkspaceData();
    } else {
      syncRoleVisibility();
    }
  }

  document.addEventListener("DOMContentLoaded", init);
})();