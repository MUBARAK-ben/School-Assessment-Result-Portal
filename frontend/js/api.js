const DEFAULT_LOCAL_API = "http://127.0.0.1:8000";

export const API_BASE =
  window.location.hostname === "127.0.0.1" || window.location.hostname === "localhost"
    ? DEFAULT_LOCAL_API
    : "https://school-assessment-result-portal-1.onrender.com";

async function request(path, { method = "GET", body = null, token = null } = {}) {
  const headers = {};
  if (body !== null) {
    headers["Content-Type"] = "application/json";
  }
  const cleanToken =
    typeof token === "string" && token.trim() && token !== "null" && token !== "undefined"
      ? token.trim()
      : null;
  if (cleanToken) {
    headers.Authorization = `Bearer ${cleanToken}`;
  }

  const res = await fetch(`${API_BASE}${path}`, {
    method,
    headers,
    body: body !== null ? JSON.stringify(body) : null,
  });

  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    const message =
      typeof data.detail === "string"
        ? data.detail
        : Array.isArray(data.detail)
          ? data.detail.map((d) => d.msg || d).join(", ")
          : `Request failed (${res.status})`;
    throw new Error(message);
  }
  return data;
}

// Auth
export function loginUser(username, password) {
  return request("/auth/login", {
    method: "POST",
    body: { username, password },
  });
}

export function getCurrentUser(token) {
  return request("/auth/me", { token });
}

// Lookup & Admin Management
export function fetchClasses(token) {
  return request("/classes", { token });
}

export function fetchSubjects(token) {
  return request("/subjects", { token });
}

export function fetchStaffUsers(token) {
  return request("/admin/users?role=staff", { token });
}

export function fetchStudentUsers(token) {
  return request("/admin/users?role=student", { token });
}

export function createAdminUser(payload, token) {
  return request("/admin/users", {
    method: "POST",
    body: payload,
    token,
  });
}

export function createStudent(payload, token) {
  return request("/admin/students", {
    method: "POST",
    body: payload,
    token,
  });
}

export function createStaffAssignment(payload, token) {
  return request("/admin/assignments", {
    method: "POST",
    body: payload,
    token,
  });
}

// Subscriptions & Billing
export function fetchSubscriptions(token) {
  return request("/admin/subscriptions", { token }).catch(() =>
    request("/subscriptions", { token }).catch(() => ({ items: [] }))
  );
}

export function updateStudentSubscription(payload, token) {
  return request("/admin/subscriptions", {
    method: "POST",
    body: payload,
    token,
  }).catch(() =>
    request("/subscriptions", {
      method: "POST",
      body: payload,
      token,
    })
  );
}

// Assessments & Scores
export function fetchAssessmentSheet(classId, subjectId, token) {
  const params = new URLSearchParams({ class_id: classId, subject_id: subjectId });
  return request(`/staff/scores?${params.toString()}`, { token });
}

export function saveAssessmentScores(payload, token) {
  return request("/assessments/scores", {
    method: "POST",
    body: payload,
    token,
  });
}

// Attendance & Timetable
export function fetchAttendance(dateStr, token) {
  const query = dateStr ? `?date=${encodeURIComponent(dateStr)}` : "";
  return request(`/admin/attendance${query}`, { token }).catch(() =>
    request(`/attendance${query}`, { token })
  );
}

export function signAttendance(payload, token) {
  return request("/attendance/teachers", {
    method: "POST",
    body: payload,
    token,
  });
}

export function fetchTimetable(token) {
  return request("/timetable", { token });
}

export function createTimetableSlot(payload, token) {
  return request("/timetable/slots", {
    method: "POST",
    body: payload,
    token,
  });
}

export function signTimetablePeriod(slotId, token) {
  return request(`/timetable/${slotId}/sign`, {
    method: "POST",
    token,
  });
}

// Management Analysis, Sheet Locks, Tamper Logs, PINs & Report Sheet
export function fetchTeachingAnalysis(token) {
  return request("/admin/teaching-analysis", { token });
}

export function fetchSheetLocks(token) {
  return request("/admin/sheet-locks", { token });
}

export function toggleSheetLock(payload, token) {
  return request("/admin/sheet-locks/toggle", {
    method: "POST",
    body: payload,
    token,
  });
}

export function fetchResultPins(token) {
  return request("/admin/result-pins", { token });
}

export function fetchTamperLogs(token, unacknowledgedOnly = false) {
  return request(`/admin/tamper-logs?unacknowledged_only=${Boolean(unacknowledgedOnly)}`, {
    token,
  });
}

export function generateResultPin(payload, token) {
  return request("/admin/result-pins/generate", {
    method: "POST",
    body: payload,
    token,
  });
}

export function fetchReportSheet(studentId, pin, token) {
  const params = new URLSearchParams();
  if (pin) params.set("pin", pin);
  const query = params.toString() ? `?${params.toString()}` : "";
  return request(`/reports/student/${encodeURIComponent(studentId)}${query}`, {
    token,
  });
}

export function saveReportRemarks(payload, token) {
  return request("/reports/remarks", {
    method: "POST",
    body: payload,
    token,
  });
}