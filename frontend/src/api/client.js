import axios from 'axios';
import { API_BASE_URL } from './config';
import { authStorage } from './authStorage';

const apiClient = axios.create({
  baseURL: API_BASE_URL,
  headers: {
    'Content-Type': 'application/json',
  },
});

// Automatically attach JWT to every API request
apiClient.interceptors.request.use(
  (config) => {
    const token = authStorage.getToken();

    if (token) {
      config.headers.Authorization = `Bearer ${token}`;
    }

    return config;
  },
  (error) => Promise.reject(error)
);

// Handle API errors consistently
apiClient.interceptors.response.use(
  (response) => response,
  (error) => {
    const status = error.response?.status;
    const data = error.response?.data;

    if (status === 401) {
      authStorage.clearAuth();

      if (window.location.pathname !== '/login') {
        window.location.href = '/login';
      }
    }

    const normalizedError = {
      status: status || 0,
      error: data?.error || 'Network Error',
      message: data?.message || error.message || 'Something went wrong',
      path: data?.path || '',
      timestamp: data?.timestamp || new Date().toISOString(),
    };

    return Promise.reject(normalizedError);
  }
);

export default apiClient;