export const API_BASE = (() => {
  const host = window.location.hostname;
  if (host === "127.0.0.1" || host === "localhost") {
    return "http://127.0.0.1:8000/api";
  }
  return `${window.location.origin}/api`;
})();

export function getToken() {
  return sessionStorage.getItem("al_hilal_token") || "";
}

export function setToken(token) {
  if (token) {
    sessionStorage.setItem("al_hilal_token", token);
  } else {
    sessionStorage.removeItem("al_hilal_token");
  }
}

export async function apiRequest(path, { method = "GET", body = null, auth = true } = {}) {
  const headers = { "Content-Type": "application/json" };
  const token = getToken();
  if (auth && token) {
    headers.Authorization = `Bearer ${token}`;
  }

  const options = { method, headers };
  if (body !== null && body !== undefined) {
    options.body = JSON.stringify(body);
  }

  const response = await fetch(`${API_BASE}${path}`, options);
  const contentType = response.headers.get("content-type") || "";
  const data = contentType.includes("application/json")
    ? await response.json()
    : await response.text();

  if (!response.ok) {
    const detail =
      typeof data === "object" && data?.detail
        ? typeof data.detail === "string"
          ? data.detail
          : JSON.stringify(data.detail)
        : `Request failed (${response.status})`;
    throw new Error(detail);
  }

  return data;
}

export function generatePins(payload) {
  return apiRequest("/pins/generate", {
    method: "POST",
    body: payload,
  });
}

export function togglePins(payload) {
  return apiRequest("/pins/toggle", {
    method: "POST",
    body: payload,
  });
}

export function fetchPinSlips(schoolId, classId = null) {
  const params = new URLSearchParams({ school_id: String(schoolId) });
  if (classId !== null && classId !== undefined && classId !== "") {
    params.set("class_id", String(classId));
  }
  return apiRequest(`/pins/slips?${params.toString()}`, {
    method: "GET",
  });
}