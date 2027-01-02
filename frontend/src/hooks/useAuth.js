import { useState } from 'react';
import { authApi } from '../api/auth';
import { authStorage } from '../api/authStorage';

export function useAuth() {
  const [token, setToken] = useState(() => authStorage.getToken());
  const [role, setRole] = useState(() => authStorage.getRole());

  const login = async (email, password) => {
    const response = await authApi.login(email, password);

    setToken(response.token);
    setRole(response.role);

    return response;
  };

  const logout = () => {
    authApi.logout();
    setToken(null);
    setRole(null);
  };

  return {
    token,
    role,
    isAuthenticated: Boolean(token),
    login,
    logout,
  };
}