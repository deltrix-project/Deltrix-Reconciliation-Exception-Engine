import apiClient from "./client";

export async function analyzeWithCopilot(payload) {
  const { data } = await apiClient.post("/api/ai/analyze", payload);
  return data;
}
