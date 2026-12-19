import type {
  NearestStopsResponse,
  OptimizeRequest,
  OptimizeResponse,
  PlaceSearchResponse,
} from "../types/api";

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

export async function searchPlaces(
  query: string,
  bias?: { lat: number; lon: number },
): Promise<PlaceSearchResponse> {
  const params = new URLSearchParams({ q: query });
  if (bias) {
    params.set("lat", String(bias.lat));
    params.set("lon", String(bias.lon));
  }
  const res = await fetch(`${API_BASE}/places/search?${params.toString()}`);
  if (!res.ok) {
    throw new Error(`Place search error (${res.status})`);
  }
  return (await res.json()) as PlaceSearchResponse;
}

export async function fetchNearestStop(
  lat: number,
  lon: number,
): Promise<NearestStopsResponse> {
  const res = await fetch(`${API_BASE}/stops/nearest?lat=${lat}&lon=${lon}`);
  if (!res.ok) {
    throw new Error(`Nearest stop error (${res.status})`);
  }
  return (await res.json()) as NearestStopsResponse;
}

export function formatMinutes(mins: number): string {
  const rounded = Math.round(mins);
  const h = Math.floor(rounded / 60);
  const m = rounded % 60;
  return h > 0 ? `${h}h ${m}m` : `${m} min`;
}

export function formatDurationRange([low, high]: [number, number]): string {
  if (low === high) return formatMinutes(low);
  const lh = Math.floor(low / 60);
  const hh = Math.floor(high / 60);
  if (lh === 0 && hh === 0) return `${low}–${high} min`;
  return `${formatMinutes(low)} – ${formatMinutes(high)}`;
}

export function formatCostRange([low, high]: [number, number]): string {
  const l = Math.round(low);
  const h = Math.round(high);
  return l === h ? `₹${l}` : `₹${l}–₹${h}`;
}
