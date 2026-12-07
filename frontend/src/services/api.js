const API_BASE_URL = (import.meta.env.VITE_API_BASE_URL || "").replace(/\/$/, "");

export async function fetchApplications({ q = "", status = "", area = "" } = {}) {
  const params = new URLSearchParams();
  if (q.trim()) params.set("q", q.trim());
  if (status) params.set("status", status);
  if (area) params.set("area", area);

  const queryString = params.toString();
  const url = `${API_BASE_URL}/api/applications${queryString ? `?${queryString}` : ""}`;
  const res = await fetch(url);
  if (!res.ok) {
    throw new Error("Failed to load applications from backend.");
  }
  return res.json();
}

export async function fetchApplicationDetail(applicationId) {
  const res = await fetch(
    `${API_BASE_URL}/api/applications/${encodeURIComponent(applicationId)}`
  );
  if (!res.ok) {
    throw new Error(`Failed to load application ${applicationId}.`);
  }
  return res.json();
}

export async function submitDecision(payload) {
  const res = await fetch(`${API_BASE_URL}/api/decisions`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  const data = await res.json();
  if (!res.ok) {
    throw new Error(data.error || "Failed to save staff decision.");
  }
  return data;
}

export function getExportCsvUrl() {
  return `${API_BASE_URL}/api/decisions/export`;
}
