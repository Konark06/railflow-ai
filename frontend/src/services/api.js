const API_BASE = import.meta.env?.VITE_API_URL || "http://localhost:8000";

export async function fetchNetwork() {
  const res = await fetch(`${API_BASE}/api/network`);
  if (!res.ok) throw new Error("Failed to fetch network topology");
  return res.json();
}

export async function fetchMetrics() {
  const res = await fetch(`${API_BASE}/api/metrics`);
  if (!res.ok) throw new Error("Failed to fetch metrics");
  return res.json();
}

export async function approveRecommendation(trainId, sectionId) {
  const res = await fetch(`${API_BASE}/api/approve`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ train_id: trainId, section_id: sectionId }),
  });
  if (!res.ok) throw new Error("Failed to approve recommendation");
  return res.json();
}
