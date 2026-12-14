import { apiRequest, setToken } from "./api.js";

const SESSION_STORAGE_KEY = "al_hilal_session_v3";

export function saveSession(sessionObj) {
  sessionStorage.setItem(SESSION_STORAGE_KEY, JSON.stringify(sessionObj));
  if (sessionObj?.access_token) {
    setToken(sessionObj.access_token);
  }
}

export function loadSession() {
  try {
    const raw = sessionStorage.getItem(SESSION_STORAGE_KEY);
    return raw ? JSON.parse(raw) : null;
  } catch {
    return null;
  }
}

export function updateSessionSchool(updatedSchool) {
  const current = loadSession();
  if (!current || !updatedSchool) return null;
  const next = {
    ...current,
    school: {
      ...(current.school || {}),
      ...updatedSchool,
    },
  };
  saveSession(next);
  return next;
}

export function clearSession() {
  sessionStorage.removeItem(SESSION_STORAGE_KEY);
  setToken("");
}

export async function loginStaff({ school_code, identifier, pin_or_password }) {
  const cleanCode = (school_code || "").trim().toUpperCase();
  const cleanIdentifier = (identifier || "").trim();
  const res = await apiRequest("/auth/staff-login", {
    method: "POST",
    auth: false,
    body: {
      school_code: cleanCode,
      identifier: cleanIdentifier,
      pin_or_password,
    },
  });
  const session = {
    mode: "staff",
    access_token: res.access_token,
    user: res.user,
    school: res.school,
  };
  saveSession(session);
  return session;
}

export async function loginStudentParent({ school_code, admission_number, result_pin }) {
  const cleanCode = (school_code || "").trim().toUpperCase();
  const cleanAdmission = (admission_number || "").trim();
  const cleanPin = typeof result_pin === "string" ? result_pin.trim() || null : result_pin || null;
  const res = await apiRequest("/auth/student-portal", {
    method: "POST",
    auth: false,
    body: {
      school_code: cleanCode,
      admission_number: cleanAdmission,
      result_pin: cleanPin,
    },
  });
  const session = {
    mode: "student_parent",
    access_token: res.access_token,
    student: res.student,
    school: res.school,
  };
  saveSession(session);
  return session;
}