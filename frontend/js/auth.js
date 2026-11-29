import { apiRequest, setToken } from "./api.js";

export async function loginUser(username, password) {
  const data = await apiRequest("/api/auth/login", {
    method: "POST",
    body: JSON.stringify({ username, password }),
  });
  if (!data || !data.access_token) {
    throw new Error("No access token returned by server.");
  }
  setToken(data.access_token);
  return data;
}

export async function getCurrentUser() {
  return apiRequest("/api/auth/me");
}

export async function checkParentResult(admissionNo, pinCode, sessionTerm) {
  return apiRequest("/api/parent/check-result", {
    method: "POST",
    body: JSON.stringify({
      admission_no: admissionNo,
      pin_code: pinCode,
      session_term: sessionTerm,
    }),
  });
}

export function logoutUser() {
  setToken("");
}