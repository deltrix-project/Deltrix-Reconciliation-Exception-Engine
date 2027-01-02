import apiClient from './client';

export const clientsApi = {
  async getAll() {
    const response = await apiClient.get('/api/clients');
    return response.data;
  },
};