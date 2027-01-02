import apiClient from './client';

export const adminApi = {
  async getAllUsers() {
    const response = await apiClient.get('/api/admin/users');
    return response.data;
  },

  async createUser(userData) {
    const response = await apiClient.post('/api/admin/users', userData);
    return response.data;
  },

  async updateUser(userId, userData) {
    const response = await apiClient.patch(
      `/api/admin/users/${userId}`,
      userData
    );

    return response.data;
  },

  async getUserOptions() {
    const response = await apiClient.get('/api/users/options');
    return response.data;
  },
};