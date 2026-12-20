import type {
  NearestStopsResponse,
  OptimizeRequest,
  OptimizeResponse,
  PlaceReverseResponse,
  PlaceSearchResponse,
} from "../types/api";

const API_BASE = (import.meta.env.VITE_API_BASE_URL?.trim() || "/api").replace(/\/+$/, "");

const ALLOWED_DEEP_LINK_SCHEMES = new Set([
  "https:",
  "uber:",
  "olacabs:",
  "nammayatri:",
  "rapido:",
]);

export function sanitizeDeepLink(raw: string): string | null {
  try {
    const parsed = new URL(raw);
    return ALLOWED_DEEP_LINK_SCHEMES.has(parsed.protocol) ? parsed.toString() : null;
  } catch {
    return null;
  }
}

async function readSafeErrorMessage(res: Response, fallback: string): Promise<string> {
  try {
    const data = (await res.json()) as { detail?: unknown };
    if (typeof data.detail === "string" && data.detail.trim()) {
      return data.detail.trim().slice(0, 180);
    }
  } catch {
    // Non-JSON error body; do not expose raw HTML/stack traces in UI.
  }
  return `${fallback} (${res.status})`;
}

export async function evaluateJourney(
  payload: OptimizeRequest,
  persist = false,
  signal?: AbortSignal,
): Promise<OptimizeResponse> {
  const endpoint = persist ? "/journey/evaluate" : "/optimize";
  const res = await fetch(`${API_BASE}${endpoint}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
    signal,
  });
  if (!res.ok) {
    throw new Error(await readSafeErrorMessage(res, "API error"));
  }
  return (await res.json()) as OptimizeResponse;
}

export async function searchPlaces(
  query: string,
  bias?: { lat: number; lon: number },
  signal?: AbortSignal,
): Promise<PlaceSearchResponse> {
  const params = new URLSearchParams({ q: query });
  if (bias) {
    params.set("lat", String(bias.lat));
    params.set("lon", String(bias.lon));
  }
  const res = await fetch(`${API_BASE}/places/search?${params.toString()}`, { signal });
  if (!res.ok) {
    throw new Error(`Place search error (${res.status})`);
  }
  return (await res.json()) as PlaceSearchResponse;
}

export async function reverseGeocode(
  lat: number,
  lon: number,
  signal?: AbortSignal,
): Promise<PlaceReverseResponse> {
  const params = new URLSearchParams({ lat: String(lat), lon: String(lon) });
  const res = await fetch(`${API_BASE}/places/reverse?${params.toString()}`, { signal });
  if (!res.ok) {
    throw new Error(`Reverse geocode error (${res.status})`);
  }
  return (await res.json()) as PlaceReverseResponse;
}

export async function fetchNearestStop(
  lat: number,
  lon: number,
  signal?: AbortSignal,
): Promise<NearestStopsResponse> {
  const params = new URLSearchParams({ lat: String(lat), lon: String(lon) });
  const res = await fetch(`${API_BASE}/stops/nearest?${params.toString()}`, { signal });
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
  const l = Math.round(low);
  const h = Math.round(high);
  if (l === h) return formatMinutes(l);
  const lh = Math.floor(l / 60);
  const hh = Math.floor(h / 60);
  if (lh === 0 && hh === 0) return `${l}–${h} min`;
  return `${formatMinutes(l)} – ${formatMinutes(h)}`;
}

export function formatCostRange([low, high]: [number, number]): string {
  const l = Math.round(low);
  const h = Math.round(high);
  return l === h ? `₹${l}` : `₹${l}–₹${h}`;
}
