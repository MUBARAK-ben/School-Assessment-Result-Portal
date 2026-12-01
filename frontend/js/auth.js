const AuthManager = (() => {
  let currentUser = null;

  function getUser() {
    return currentUser;
  }

  function isAdmin() {
    return currentUser?.role === "admin";
  }

  function isAuthenticated() {
    return Boolean(currentUser && ApiClient.getToken());
  }

  async function restoreSession() {
    if (!ApiClient.getToken()) {
      currentUser = null;
      return null;
    }
    try {
      const profile = await ApiClient.me();
      currentUser = profile;
      return currentUser;
    } catch (_) {
      ApiClient.setToken("");
      currentUser = null;
      return null;
    }
  }

  async function login(identifier, password) {
    const res = await ApiClient.login({ identifier, password });
    ApiClient.setToken(res.access_token);
    currentUser = res.user;
    return currentUser;
  }

  async function logout() {
    try {
      await ApiClient.logout();
    } catch (_) {
      // Ignore network errors during logout cleanup
    } finally {
      ApiClient.setToken("");
      currentUser = null;
    }
  }

  return {
    getUser,
    isAdmin,
    isAuthenticated,
    restoreSession,
    login,
    logout,
  };
})();