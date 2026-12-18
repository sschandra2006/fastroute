import type { OptimizeRequest, OptimizeResponse } from "../types/api";

const API_BASE = import.meta.env.VITE_API_BASE_URL?.trim() || "/api";

export async function evaluateJourney(
  payload: OptimizeRequest,
  persist = false,
): Promise<OptimizeResponse> {
  const endpoint = persist ? "/journey/evaluate" : "/optimize";
  const res = await fetch(`${API_BASE}${endpoint}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!res.ok) {
    throw new Error(`API error (${res.status}): ${await res.text()}`);
  }
  return (await res.json()) as OptimizeResponse;
}

export function formatMinutes(mins: number): string {
  const rounded = Math.round(mins);
  const h = Math.floor(rounded / 60);
  const m = rounded % 60;
  return h > 0 ? `${h}h ${m}m` : `${m} min`;
}
