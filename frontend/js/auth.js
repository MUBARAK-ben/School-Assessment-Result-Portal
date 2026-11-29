import { fetchMeApi, getToken, loginApi, setToken } from "./api.js";

const USER_KEY = "portal_current_user";

export function getStoredUser() {
  try {
    const raw = localStorage.getItem(USER_KEY);
    return raw ? JSON.parse(raw) : null;
  } catch {
    return null;
  }
}

export function setStoredUser(user) {
  if (user) {
    localStorage.setItem(USER_KEY, JSON.stringify(user));
  } else {
    localStorage.removeItem(USER_KEY);
  }
}

export async function loginWithCredentials(username, password) {
  const data = await loginApi(username, password);
  const token = data?.access_token ?? data?.token ?? data?.data?.access_token;
  if (!token) {
    throw new Error("No access token returned by server");
  }
  setToken(token);
  setStoredUser(data.user ?? data?.data?.user ?? null);
  return data.user ?? data?.data?.user ?? data;
}

export async function restoreSession() {
  if (!getToken()) return null;
  try {
    const me = await fetchMeApi();
    setStoredUser(me);
    return me;
  } catch {
    logoutUser();
    return null;
  }
}

export function logoutUser() {
  setToken(null);
  setStoredUser(null);
}