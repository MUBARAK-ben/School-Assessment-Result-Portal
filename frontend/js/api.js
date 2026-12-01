const ApiClient = (() => {
  const TOKEN_KEY = "ahma_v4_token";

  function getToken() {
    return sessionStorage.getItem(TOKEN_KEY) || "";
  }

  function setToken(token) {
    if (token) {
      sessionStorage.setItem(TOKEN_KEY, token);
    } else {
      sessionStorage.removeItem(TOKEN_KEY);
    }
  }

  function buildUrl(path, params = null) {
    if (!params || typeof params !== "object") return path;
    const qs = new URLSearchParams();
    Object.entries(params).forEach(([k, v]) => {
      if (v !== undefined && v !== null && String(v).trim() !== "") {
        qs.set(k, String(v));
      }
    });
    const str = qs.toString();
    return str ? `${path}${path.includes("?") ? "&" : "?"}${str}` : path;
  }

  async function request(path, options = {}) {
    const headers = { ...(options.headers || {}) };
    if (options.body !== undefined && !headers["Content-Type"]) {
      headers["Content-Type"] = "application/json";
    }
    const token = getToken();
    if (token) {
      headers["Authorization"] = `Bearer ${token}`;
    }

    const res = await fetch(path, { ...options, headers });
    const ct = res.headers.get("content-type") || "";
    const payload = ct.includes("application/json")
      ? await res.json()
      : { detail: await res.text() };

    if (!res.ok) {
      const msg =
        (typeof payload.detail === "string" && payload.detail) ||
        payload.message ||
        `Request failed (${res.status})`;
      const err = new Error(msg);
      err.status = res.status;
      err.data = payload;
      throw err;
    }
    return payload;
  }

  async function downloadCsv(path, params = null, fallbackName = "export.csv") {
    const url = buildUrl(path, params);
    const headers = {};
    const token = getToken();
    if (token) headers["Authorization"] = `Bearer ${token}`;

    const res = await fetch(url, { method: "GET", headers });
    if (!res.ok) {
      throw new Error(await res.text() || `CSV export failed (${res.status})`);
    }
    const blob = await res.blob();
    const disp = res.headers.get("content-disposition") || "";
    const match = disp.match(/filename="?([^";]+)"?/i);
    const filename = match ? match[1] : fallbackName;

    const objUrl = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = objUrl;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(objUrl);
  }

  return {
    getToken,
    setToken,
    request,
    downloadCsv,

    // Public & Result Lookup
    health: () => request("/api/health"),
    bootstrap: () => request("/api/public/bootstrap"),
    lookupResult: (body) =>
      request("/api/public/result-lookup", { method: "POST", body: JSON.stringify(body) }),

    // Auth
    login: (body) =>
      request("/api/auth/login", { method: "POST", body: JSON.stringify(body) }),
    logout: () => request("/api/auth/logout", { method: "POST", body: JSON.stringify({}) }),
    me: () => request("/api/auth/me"),

    // Annual Subscription
    getSubscription: () => request("/api/admin/subscription"),
    renewSubscription: (body) =>
      request("/api/admin/subscription/renew", { method: "POST", body: JSON.stringify(body) }),

    // Academic & Teacher Assignments
    getAcademicStructure: () => request("/api/academic/structure"),
    getTeacherAssignments: (termId = null) =>
      request(buildUrl("/api/teacher/assignments", { term_id: termId })),

    // Students, Fees & Promotion
    getStudents: (params = {}) => request(buildUrl("/api/students", params)),
    createStudent: (body) =>
      request("/api/admin/students", { method: "POST", body: JSON.stringify(body) }),
    updateStudentFeeStatus: (studentId, body) =>
      request(`/api/admin/students/${studentId}/fee-status`, {
        method: "PUT",
        body: JSON.stringify(body),
      }),
    recordFeePayment: (body) =>
      request("/api/admin/fees/payments", { method: "POST", body: JSON.stringify(body) }),
    getFeePayments: () => request("/api/admin/fees/payments"),
    promoteStudents: (body) =>
      request("/api/admin/students/promote", { method: "POST", body: JSON.stringify(body) }),

    // Grading & PINs
    getGradingRules: () => request("/api/grading-rules"),
    createGradingRule: (body) =>
      request("/api/admin/grading-rules", { method: "POST", body: JSON.stringify(body) }),
    getPins: (termId = null) => request(buildUrl("/api/admin/pins", { term_id: termId })),
    generatePins: (body) =>
      request("/api/admin/pins/generate", { method: "POST", body: JSON.stringify(body) }),
    rotatePin: (pinId) =>
      request(`/api/admin/pins/${pinId}/rotate`, { method: "POST", body: JSON.stringify({}) }),
    togglePin: (pinId) =>
      request(`/api/admin/pins/${pinId}/toggle`, { method: "PUT", body: JSON.stringify({}) }),
    exportPinsCsv: (termId = null) =>
      downloadCsv("/api/admin/pins/export.csv", { term_id: termId }, "al_hilal_result_pins.csv"),

    // Scores & CSV
    getResultSheet: (params) => request(buildUrl("/api/results/sheet", params)),
    saveScoresBatch: (items) =>
      request("/api/results/batch-save", { method: "POST", body: JSON.stringify({ items }) }),
    exportResultsCsv: (classId, termId = null) =>
      downloadCsv(
        "/api/results/export.csv",
        { class_id: classId, term_id: termId },
        `results_class_${classId}.csv`
      ),

    // Dual Attendance
    schoolSignIn: (body = {}) =>
      request("/api/attendance/school/sign-in", { method: "POST", body: JSON.stringify(body) }),
    schoolSignOut: (body = {}) =>
      request("/api/attendance/school/sign-out", { method: "POST", body: JSON.stringify(body) }),
    getSchoolAttendance: () => request("/api/attendance/school"),
    classSignIn: (body) =>
      request("/api/attendance/class/sign-in", { method: "POST", body: JSON.stringify(body) }),
    classSignOut: (body) =>
      request("/api/attendance/class/sign-out", { method: "POST", body: JSON.stringify(body) }),
    getClassAttendance: () => request("/api/attendance/class"),
    exportAttendanceCsv: () =>
      downloadCsv("/api/attendance/export.csv", null, "al_hilal_teacher_attendance.csv"),

    // Admin Overview, Structure, Teachers & Audit
    getAdminOverview: () => request("/api/admin/overview"),
    updateSettings: (body) =>
      request("/api/admin/settings", { method: "PUT", body: JSON.stringify(body) }),
    createSession: (body) =>
      request("/api/admin/sessions", { method: "POST", body: JSON.stringify(body) }),
    createTerm: (body) =>
      request("/api/admin/terms", { method: "POST", body: JSON.stringify(body) }),
    createClass: (body) =>
      request("/api/admin/classes", { method: "POST", body: JSON.stringify(body) }),
    createSubject: (body) =>
      request("/api/admin/subjects", { method: "POST", body: JSON.stringify(body) }),
    getTeachers: () => request("/api/admin/teachers"),
    createTeacher: (body) =>
      request("/api/admin/teachers", { method: "POST", body: JSON.stringify(body) }),
    assignTeacher: (body) =>
      request("/api/admin/assignments", { method: "POST", body: JSON.stringify(body) }),
    getAuditLogs: () => request("/api/admin/audit-logs"),
  };
})();