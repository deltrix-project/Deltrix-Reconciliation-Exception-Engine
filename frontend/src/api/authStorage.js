const TOKEN_KEY = 'deltrix_token';
const ROLE_KEY = 'deltrix_role';

export const authStorage = {
  getToken() {
    return localStorage.getItem(TOKEN_KEY);
  },

  getRole() {
    return localStorage.getItem(ROLE_KEY);
  },

  setAuth(token, role) {
    localStorage.setItem(TOKEN_KEY, token);
    localStorage.setItem(ROLE_KEY, role);
  },

  clearAuth() {
    localStorage.removeItem(TOKEN_KEY);
    localStorage.removeItem(ROLE_KEY);
  },

  isAuthenticated() {
    return Boolean(this.getToken());
  },
};