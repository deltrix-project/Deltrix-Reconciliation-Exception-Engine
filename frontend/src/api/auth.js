import apiClient from './client';
import { authStorage } from './authStorage';

export const authApi = {
  async login(email, password) {
    const response = await apiClient.post('/api/auth/login', {
      email,
      password,
    });

    const { token, role } = response.data;

    authStorage.setAuth(token, role);

    return response.data;
  },

  logout() {
    authStorage.clearAuth();
  },

  getCurrentRole() {
    return authStorage.getRole();
  },

  isAuthenticated() {
    return authStorage.isAuthenticated();
  },
};