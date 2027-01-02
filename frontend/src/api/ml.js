import apiClient from "./client";

export async function getMlInfo() {
  const { data } = await apiClient.get("/api/ml/info");
  return data;
}
