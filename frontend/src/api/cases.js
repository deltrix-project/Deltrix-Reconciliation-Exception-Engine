import apiClient from "./client";

export const casesApi = {
  // BLOCK 1: List cases with optional filters

  async listCases({ status, sort = "priority", clientId } = {}) {
    const params = { sort };

    if (status) {
      params.status = status;
    }

    if (clientId != null && clientId !== "") {
      params.clientId = clientId;
    }

    const response = await apiClient.get("/api/cases", {
      params,
    });

    return response.data;
  },

  // BLOCK 2: Retrieve case details

  async getCase(caseId) {
    const response = await apiClient.get(`/api/cases/${caseId}`);

    return response.data;
  },

  // BLOCK 3: Update case status or owner

  async patchCase(caseId, caseData) {
    const response = await apiClient.patch(`/api/cases/${caseId}`, caseData);

    return response.data;
  },

  // BLOCK 4: Append a manual note

  async addEvent(caseId, note) {
    const response = await apiClient.post(`/api/cases/${caseId}/events`, {
      type: "NOTE",
      note,
    });

    return response.data;
  },
};
