import maplibregl from "maplibre-gl";
import * as THREE from "three";
import type { RouteHop } from "../types/api";

export type VehicleKind =
  | "bus"
  | "train"
  | "metro"
  | "airplane"
  | "ship"
  | "car"
  | "auto"
  | "bike"
  | "walk";

export const VEHICLE_LABELS: Record<VehicleKind, string> = {
  bus: "Bus",
  train: "Train",
  metro: "Metro",
  airplane: "Flight",
  ship: "Ferry",
  car: "Car",
  auto: "Auto",
  bike: "Bike",
  walk: "Walk",
};

export function resolveVehicleKind(hopMode: string, serviceLabel = ""): VehicleKind {
  const m = hopMode.toLowerCase();
  const s = serviceLabel.toLowerCase();
  if (m === "airplane" || s.includes("flight")) return "airplane";
  if (m === "ship" || s.includes("ferry") || s.includes("ro-ro")) return "ship";
  if (m === "metro" || (m === "metro_rail" && !s.includes("bus"))) return "metro";
  if (m === "train" || m === "mmts" || s.includes("express train") || s.includes("mmts")) {
    return "train";
  }
  if (m === "walk" || s.startsWith("walk ")) return "walk";
  if (m === "bike_taxi" || m === "bike" || s.includes("rapido bike") || s.includes("moto")) {
    return "bike";
  }
  if (m === "auto" || s.includes("auto")) return "auto";
  if (m === "car" || m === "cab" || s.includes("carpool") || s.includes("own car")) {
    return "car";
  }
  if (
    m === "ordinary" ||
    m === "metro_express" ||
    m === "deluxe" ||
    m === "trunk" ||
    m === "bus"
  ) {
    return "bus";
  }
  return "bus";
}

function mat(
  color: number,
  opts?: { metalness?: number; roughness?: number; emissive?: number; emissiveIntensity?: number },
): THREE.MeshStandardMaterial {
  return new THREE.MeshStandardMaterial({
    color,
    metalness: opts?.metalness ?? 0.2,
    roughness: opts?.roughness ?? 0.45,
    emissive: opts?.emissive ?? 0x000000,
    emissiveIntensity: opts?.emissiveIntensity ?? 0,
    transparent: true,
    opacity: 1,
  });
}

function addBox(
  parent: THREE.Object3D,
  w: number,
  d: number,
  h: number,
  x: number,
  y: number,
  z: number,
  material: THREE.Material,
): THREE.Mesh {
  const mesh = new THREE.Mesh(new THREE.BoxGeometry(w, d, h), material);
  mesh.position.set(x, y, z);
  parent.add(mesh);
  return mesh;
}

function addWheel(
  parent: THREE.Object3D,
  x: number,
  y: number,
  z: number,
  radius: number,
  width: number,
  material: THREE.Material,
): THREE.Mesh {
  const geo = new THREE.CylinderGeometry(radius, radius, width, 12);
  geo.rotateZ(Math.PI / 2);
  const mesh = new THREE.Mesh(geo, material);
  mesh.position.set(x, y, z);
  parent.add(mesh);
  return mesh;
}

function addShadowDisc(parent: THREE.Object3D, rx: number, ry: number): THREE.Mesh {
  const geo = new THREE.CircleGeometry(1, 20);
  geo.scale(rx, ry, 1);
  const shadowMat = new THREE.MeshBasicMaterial({
    color: 0x0f172a,
    transparent: true,
    opacity: 0.22,
    depthWrite: false,
  });
  const mesh = new THREE.Mesh(geo, shadowMat);
  mesh.position.set(0, 0, 0.04);
  parent.add(mesh);
  return mesh;
}

/** Build a stylized 3D vehicle facing +Y (North) with +Z as Up. */
export function createVehicleModel(kind: VehicleKind): THREE.Group {
  const group = new THREE.Group();
  const darkTire = mat(0x1e293b, { roughness: 0.9, metalness: 0.05 });
  const glass = mat(0x0f172a, { roughness: 0.15, metalness: 0.65 });
  const headlight = mat(0xfef08a, { emissive: 0xfacc15, emissiveIntensity: 0.85 });
  const taillight = mat(0xef4444, { emissive: 0xdc2626, emissiveIntensity: 0.7 });

  if (kind === "bus") {
    addShadowDisc(group, 1.35, 3.0);
    const green = mat(0x16a34a, { roughness: 0.35, metalness: 0.15 });
    const white = mat(0xf8fafc, { roughness: 0.35, metalness: 0.1 });
    addBox(group, 2.0, 5.2, 1.15, 0, 0, 0.95, green);
    addBox(group, 1.98, 5.15, 0.95, 0, 0, 1.95, white);
    // Windshield & side window strip
    addBox(group, 1.72, 0.12, 0.75, 0, 2.58, 1.92, glass);
    addBox(group, 2.02, 4.1, 0.56, 0, 0.05, 1.95, glass);
    // Roof AC pods
    addBox(group, 1.15, 1.4, 0.28, 0, 0.4, 2.55, white);
    addBox(group, 0.9, 0.7, 0.2, 0, -1.4, 2.52, white);
    // Lights
    addBox(group, 0.35, 0.1, 0.18, -0.68, 2.62, 0.85, headlight);
    addBox(group, 0.35, 0.1, 0.18, 0.68, 2.62, 0.85, headlight);
    addBox(group, 0.35, 0.1, 0.18, -0.68, -2.62, 0.85, taillight);
    addBox(group, 0.35, 0.1, 0.18, 0.68, -2.62, 0.85, taillight);
    // Wheels
    addWheel(group, -1.0, 1.55, 0.42, 0.42, 0.28, darkTire);
    addWheel(group, 1.0, 1.55, 0.42, 0.42, 0.28, darkTire);
    addWheel(group, -1.0, -1.55, 0.42, 0.42, 0.28, darkTire);
    addWheel(group, 1.0, -1.55, 0.42, 0.42, 0.28, darkTire);
  } else if (kind === "train") {
    addShadowDisc(group, 1.35, 5.4);
    const blue = mat(0x1d4ed8, { roughness: 0.3, metalness: 0.35 });
    const cream = mat(0xeff6ff, { roughness: 0.3, metalness: 0.2 });
    const orange = mat(0xf97316, { roughness: 0.35, metalness: 0.2 });
    // Locomotive
    addBox(group, 1.85, 3.6, 1.8, 0, 2.9, 1.3, blue);
    addBox(group, 1.88, 3.5, 0.3, 0, 2.9, 1.35, orange);
    addBox(group, 1.4, 0.6, 0.65, 0, 4.45, 2.0, glass);
    // Aerodynamic nose
    const nose = new THREE.Mesh(new THREE.BoxGeometry(1.72, 0.8, 1.1), blue);
    nose.position.set(0, 4.9, 0.98);
    nose.rotation.x = -0.35;
    group.add(nose);
    addBox(group, 0.55, 0.14, 0.28, 0, 5.2, 1.1, headlight);
    // Two passenger coaches
    for (const cy of [-0.95, -4.15]) {
      addBox(group, 1.8, 2.8, 1.65, 0, cy, 1.25, cream);
      addBox(group, 1.84, 2.75, 0.3, 0, cy, 1.75, blue);
      addBox(group, 1.85, 2.35, 0.48, 0, cy, 1.4, glass);
      addBox(group, 1.2, 0.8, 0.18, 0, cy, 2.15, mat(0x94a3b8));
      addBox(group, 0.6, 0.45, 0.65, 0, cy + 1.55, 1.15, darkTire);
    }
    // Bogie wheels
    for (const wy of [4.0, 2.0, -0.1, -1.8, -3.3, -5.0]) {
      addWheel(group, -0.88, wy, 0.32, 0.32, 0.22, darkTire);
      addWheel(group, 0.88, wy, 0.32, 0.32, 0.22, darkTire);
    }
  } else if (kind === "metro") {
    addShadowDisc(group, 1.25, 4.8);
    const silver = mat(0xe2e8f0, { roughness: 0.22, metalness: 0.55 });
    const teal = mat(0x0d9488, { roughness: 0.28, metalness: 0.3 });
    for (const [cy, isLead] of [
      [2.1, true],
      [-2.1, false],
    ] as const) {
      addBox(group, 1.85, 3.8, 1.7, 0, cy, 1.2, silver);
      addBox(group, 1.88, 3.76, 0.34, 0, cy, 0.72, teal);
      addBox(group, 1.88, 3.4, 0.58, 0, cy, 1.52, glass);
      if (isLead) {
        addBox(group, 1.55, 0.42, 0.9, 0, cy + 2.0, 1.38, glass);
        addBox(group, 0.34, 0.12, 0.18, -0.58, cy + 2.12, 0.82, headlight);
        addBox(group, 0.34, 0.12, 0.18, 0.58, cy + 2.12, 0.82, headlight);
      } else {
        addBox(group, 0.34, 0.12, 0.18, -0.58, cy - 1.95, 0.82, taillight);
        addBox(group, 0.34, 0.12, 0.18, 0.58, cy - 1.95, 0.82, taillight);
      }
      addWheel(group, -0.86, cy + 1.15, 0.28, 0.28, 0.2, darkTire);
      addWheel(group, 0.86, cy + 1.15, 0.28, 0.28, 0.2, darkTire);
      addWheel(group, -0.86, cy - 1.15, 0.28, 0.28, 0.2, darkTire);
      addWheel(group, 0.86, cy - 1.15, 0.28, 0.28, 0.2, darkTire);
    }
    addBox(group, 1.45, 0.5, 1.35, 0, 0, 1.1, darkTire);
  } else if (kind === "airplane") {
    addShadowDisc(group, 3.6, 3.2);
    const white = mat(0xffffff, { roughness: 0.25, metalness: 0.3 });
    const skyBlue = mat(0x2563eb, { roughness: 0.3, metalness: 0.3 });
    // Fuselage
    const bodyGeo = new THREE.CylinderGeometry(0.58, 0.42, 6.2, 16);
    const body = new THREE.Mesh(bodyGeo, white);
    body.position.set(0, 0, 1.2);
    group.add(body);
    // Nose cone
    const noseGeo = new THREE.ConeGeometry(0.58, 1.35, 16);
    const nose = new THREE.Mesh(noseGeo, white);
    nose.position.set(0, 3.76, 1.2);
    group.add(nose);
    // Cockpit glass
    addBox(group, 0.65, 0.45, 0.3, 0, 3.15, 1.56, glass);
    // Swept main wings
    const wingGeo = new THREE.BoxGeometry(6.8, 1.25, 0.16);
    const leftWing = new THREE.Mesh(new THREE.BoxGeometry(3.4, 1.15, 0.14), white);
    leftWing.position.set(-1.75, 0.15, 1.12);
    leftWing.rotation.z = -0.22;
    group.add(leftWing);
    const rightWing = new THREE.Mesh(new THREE.BoxGeometry(3.4, 1.15, 0.14), white);
    rightWing.position.set(1.75, 0.15, 1.12);
    rightWing.rotation.z = 0.22;
    group.add(rightWing);
    wingGeo.dispose();
    // Wing engines
    for (const ex of [-1.4, 1.4]) {
      const eng = new THREE.Mesh(new THREE.CylinderGeometry(0.24, 0.2, 0.95, 12), skyBlue);
      eng.position.set(ex, 0.35, 0.85);
      group.add(eng);
    }
    // Tail stabilizer & vertical fin
    addBox(group, 2.5, 0.65, 0.12, 0, -2.55, 1.35, white);
    addBox(group, 0.18, 1.2, 1.35, 0, -2.55, 1.98, skyBlue);
  } else if (kind === "ship") {
    addShadowDisc(group, 1.75, 3.6);
    const navy = mat(0x0f172a, { roughness: 0.4, metalness: 0.25 });
    const red = mat(0xdc2626, { roughness: 0.45 });
    const white = mat(0xf8fafc, { roughness: 0.3 });
    addBox(group, 2.2, 5.4, 0.42, 0, -0.1, 0.32, red);
    addBox(group, 2.25, 5.3, 0.62, 0, -0.05, 0.82, navy);
    // Pointed bow
    const bow = new THREE.Mesh(new THREE.ConeGeometry(1.18, 1.7, 4), navy);
    bow.rotation.y = Math.PI / 4;
    bow.position.set(0, 3.3, 0.72);
    group.add(bow);
    // Passenger decks & bridge
    addBox(group, 1.85, 3.8, 0.85, 0, -0.2, 1.5, white);
    addBox(group, 1.5, 2.1, 0.68, 0, 0.25, 2.22, white);
    addBox(group, 1.56, 0.65, 0.34, 0, 1.0, 2.28, glass);
    // Funnel
    const funnel = new THREE.Mesh(new THREE.CylinderGeometry(0.28, 0.32, 0.9, 12), red);
    funnel.rotation.x = Math.PI / 2;
    funnel.position.set(0, -1.35, 2.38);
    group.add(funnel);
  } else if (kind === "car") {
    addShadowDisc(group, 1.15, 2.1);
    const body = mat(0x0ea5e9, { roughness: 0.25, metalness: 0.45 });
    const white = mat(0xf8fafc, { roughness: 0.25, metalness: 0.2 });
    addBox(group, 1.7, 3.55, 0.65, 0, 0, 0.68, body);
    addBox(group, 1.48, 1.85, 0.62, 0, -0.1, 1.28, white);
    addBox(group, 1.52, 1.55, 0.42, 0, -0.1, 1.3, glass);
    addBox(group, 0.3, 0.1, 0.15, -0.58, 1.78, 0.7, headlight);
    addBox(group, 0.3, 0.1, 0.15, 0.58, 1.78, 0.7, headlight);
    addBox(group, 0.3, 0.1, 0.15, -0.58, -1.78, 0.7, taillight);
    addBox(group, 0.3, 0.1, 0.15, 0.58, -1.78, 0.7, taillight);
    for (const [wx, wy] of [
      [-0.86, 1.1],
      [0.86, 1.1],
      [-0.86, -1.1],
      [0.86, -1.1],
    ]) {
      addWheel(group, wx, wy, 0.34, 0.34, 0.22, darkTire);
    }
  } else if (kind === "auto") {
    addShadowDisc(group, 0.95, 1.55);
    const green = mat(0x16a34a, { roughness: 0.35 });
    const yellow = mat(0xfacc15, { roughness: 0.35 });
    addBox(group, 1.35, 2.35, 0.62, 0, -0.1, 0.58, green);
    addBox(group, 1.32, 2.0, 0.85, 0, -0.18, 1.28, yellow);
    addBox(group, 1.05, 0.1, 0.5, 0, 0.9, 1.26, glass);
    addBox(group, 0.28, 0.12, 0.16, 0, 1.1, 0.62, headlight);
    addWheel(group, 0, 1.0, 0.26, 0.26, 0.18, darkTire);
    addWheel(group, -0.7, -0.82, 0.26, 0.26, 0.18, darkTire);
    addWheel(group, 0.7, -0.82, 0.26, 0.26, 0.18, darkTire);
  } else if (kind === "bike") {
    addShadowDisc(group, 0.72, 1.3);
    const yellow = mat(0xfacc15, { roughness: 0.3 });
    const jacket = mat(0x16a34a, { roughness: 0.5 });
    const helmet = mat(0x0f172a, { roughness: 0.2, metalness: 0.35 });
    addBox(group, 0.38, 1.65, 0.48, 0, 0, 0.58, yellow);
    addBox(group, 0.95, 0.12, 0.1, 0, 0.62, 0.98, darkTire);
    addWheel(group, 0, 0.78, 0.3, 0.3, 0.15, darkTire);
    addWheel(group, 0, -0.78, 0.3, 0.3, 0.15, darkTire);
    // Stylized rider
    addBox(group, 0.52, 0.42, 0.72, 0, -0.05, 1.15, jacket);
    const head = new THREE.Mesh(new THREE.SphereGeometry(0.26, 12, 10), helmet);
    head.position.set(0, 0.02, 1.72);
    group.add(head);
    addBox(group, 0.18, 0.1, 0.12, 0, 0.88, 0.76, headlight);
  } else {
    // walk
    addShadowDisc(group, 0.6, 0.6);
    const shirt = mat(0x16a34a, { roughness: 0.5 });
    const pants = mat(0x1e293b, { roughness: 0.7 });
    const skin = mat(0xfdba74, { roughness: 0.6 });
    const pack = mat(0xf97316, { roughness: 0.5 });
    addBox(group, 0.22, 0.22, 0.82, -0.16, 0, 0.42, pants);
    addBox(group, 0.22, 0.22, 0.82, 0.16, 0, 0.42, pants);
    addBox(group, 0.62, 0.36, 0.85, 0, 0, 1.24, shirt);
    addBox(group, 0.48, 0.24, 0.62, 0, -0.26, 1.28, pack);
    const head = new THREE.Mesh(new THREE.SphereGeometry(0.26, 12, 10), skin);
    head.position.set(0, 0, 1.92);
    group.add(head);
  }

  return group;
}

function setGroupOpacity(obj: THREE.Object3D, opacity: number): void {
  obj.traverse((child) => {
    if (child instanceof THREE.Mesh) {
      const m = child.material;
      if (m instanceof THREE.MeshStandardMaterial) {
        m.opacity = opacity;
      } else if (m instanceof THREE.MeshBasicMaterial) {
        m.opacity = 0.22 * opacity;
      }
    }
  });
}

export function disposeObject3D(obj: THREE.Object3D): void {
  obj.traverse((child) => {
    if (child instanceof THREE.Mesh) {
      child.geometry.dispose();
      if (Array.isArray(child.material)) {
        child.material.forEach((m) => m.dispose());
      } else {
        child.material.dispose();
      }
    }
  });
}

export interface RoutePointSample {
  lat: number;
  lon: number;
  bearingRad: number; // rotation.z in MapLibre+Three right-handed (+Y North, +X East)
  kind: VehicleKind;
  hopIndex: number;
  hopProgress: number; // 0..1 within active hop
  segIndex: number; // index of preceding vertex in track.pts
  hop: RouteHop | null;
}

export interface CompiledRouteTrack {
  pts: [number, number][];
  cumDist: number[];
  totalDist: number;
  hopSpans: {
    startDist: number;
    endDist: number;
    kind: VehicleKind;
    hop: RouteHop | null;
  }[];
}

function haversineApproxM(aLat: number, aLon: number, bLat: number, bLon: number): number {
  const rad = Math.PI / 180;
  const dLat = (bLat - aLat) * rad;
  const dLon = (bLon - aLon) * rad;
  const avgLat = ((aLat + bLat) * 0.5) * rad;
  const x = dLon * Math.cos(avgLat);
  return Math.hypot(x, dLat) * 6371000;
}

/** Precompute arc-length lookup per hop so 3D vehicles move at constant speed with exact modes. */
export function compileRouteTrack(
  hops: RouteHop[],
  fallbackPolyline: [number, number][],
  fallbackMode: string,
): CompiledRouteTrack {
  const pts: [number, number][] = [];
  const cumDist: number[] = [];
  const hopSpans: CompiledRouteTrack["hopSpans"] = [];

  const pushPts = (
    raw: [number, number][],
    kind: VehicleKind,
    hop: RouteHop | null,
  ) => {
    if (raw.length < 2) return;
    const spanStart = cumDist.length > 0 ? cumDist[cumDist.length - 1] : 0;
    for (let i = 0; i < raw.length; i++) {
      const p = raw[i];
      if (pts.length > 0) {
        const prev = pts[pts.length - 1];
        const seg = haversineApproxM(prev[0], prev[1], p[0], p[1]);
        if (seg < 0.5 && i > 0) continue;
        pts.push(p);
        cumDist.push(cumDist[cumDist.length - 1] + seg);
      } else {
        pts.push(p);
        cumDist.push(0);
      }
    }
    const spanEnd = cumDist[cumDist.length - 1];
    if (spanEnd > spanStart) {
      hopSpans.push({ startDist: spanStart, endDist: spanEnd, kind, hop });
    }
  };

  for (const hop of hops) {
    const g = hop.geometry && hop.geometry.length >= 2 ? hop.geometry : [];
    if (g.length >= 2) {
      pushPts(g, resolveVehicleKind(hop.mode, hop.bus_or_service), hop);
    }
  }

  if (pts.length < 2 && fallbackPolyline.length >= 2) {
    pushPts(fallbackPolyline, resolveVehicleKind(fallbackMode), hops[0] ?? null);
  }

  const totalDist = cumDist.length > 0 ? cumDist[cumDist.length - 1] : 0;
  return { pts, cumDist, totalDist, hopSpans };
}

function bearingFromMercator(aLat: number, aLon: number, bLat: number, bLon: number): number {
  const ma = maplibregl.MercatorCoordinate.fromLngLat([aLon, aLat], 0);
  const mb = maplibregl.MercatorCoordinate.fromLngLat([bLon, bLat], 0);
  const east = mb.x - ma.x;
  const north = -(mb.y - ma.y);
  if (Math.abs(east) < 1e-12 && Math.abs(north) < 1e-12) return 0;
  return Math.atan2(-east, north);
}

export function sampleRouteTrack(track: CompiledRouteTrack, progress: number): RoutePointSample | null {
  if (track.pts.length < 2 || track.totalDist <= 0 || track.hopSpans.length === 0) return null;
  const t = Math.max(0, Math.min(1, progress));
  const target = t * track.totalDist;

  let lo = 0;
  let hi = track.cumDist.length - 1;
  while (lo + 1 < hi) {
    const mid = (lo + hi) >> 1;
    if (track.cumDist[mid] <= target) lo = mid;
    else hi = mid;
  }

  const d0 = track.cumDist[lo];
  const d1 = track.cumDist[hi];
  const frac = d1 > d0 ? (target - d0) / (d1 - d0) : 0;
  const p0 = track.pts[lo];
  const p1 = track.pts[hi];
  const lat = p0[0] + (p1[0] - p0[0]) * frac;
  const lon = p0[1] + (p1[1] - p0[1]) * frac;
  const bearingRad = bearingFromMercator(p0[0], p0[1], p1[0], p1[1]);

  let hopIndex = track.hopSpans.length - 1;
  for (let i = 0; i < track.hopSpans.length; i++) {
    if (target <= track.hopSpans[i].endDist) {
      hopIndex = i;
      break;
    }
  }
  const span = track.hopSpans[hopIndex];
  const spanLen = Math.max(1, span.endDist - span.startDist);
  const hopProgress = Math.max(0, Math.min(1, (target - span.startDist) / spanLen));

  return {
    lat,
    lon,
    bearingRad,
    kind: span.kind,
    hopIndex,
    hopProgress,
    segIndex: lo,
    hop: span.hop,
  };
}

/** Build [lon, lat][] GeoJSON coordinates matching the vehicle tip pixel-for-pixel. */
export function buildTrailCoordinates(
  track: CompiledRouteTrack,
  sample: RoutePointSample,
): [number, number][] {
  const coords: [number, number][] = [];
  const limit = Math.min(sample.segIndex, track.pts.length - 1);
  for (let i = 0; i <= limit; i++) {
    coords.push([track.pts[i][1], track.pts[i][0]]);
  }
  coords.push([sample.lon, sample.lat]);
  return coords;
}

function lerpAngle(current: number, target: number, alpha: number): number {
  let diff = target - current;
  while (diff > Math.PI) diff -= Math.PI * 2;
  while (diff < -Math.PI) diff += Math.PI * 2;
  return current + diff * alpha;
}

function easeOutCubic(t: number): number {
  return 1 - Math.pow(1 - t, 3);
}

export interface Vehicle3DState {
  visible: boolean;
  lat: number;
  lon: number;
  bearingRad: number;
  kind: VehicleKind;
  hopProgress: number;
  reducedMotion: boolean;
}

export interface Vehicle3DLayerController {
  layer: maplibregl.CustomLayerInterface;
  setState: (next: Vehicle3DState) => void;
  dispose: () => void;
}

const ALL_KINDS: VehicleKind[] = [
  "bus",
  "train",
  "metro",
  "airplane",
  "ship",
  "car",
  "auto",
  "bike",
  "walk",
];

/** Create a zero-lag Three.js CustomLayerInterface rendered inside MapLibre's WebGL context. */
export function createVehicle3DLayer(id = "fastroute-3d-vehicle"): Vehicle3DLayerController {
  let map: maplibregl.Map | null = null;
  let camera: THREE.Camera | null = null;
  let scene: THREE.Scene | null = null;
  let renderer: THREE.WebGLRenderer | null = null;
  let root: THREE.Group | null = null;
  let haloRing: THREE.Mesh | null = null;
  let pulseRing: THREE.Mesh | null = null;

  const models = new Map<VehicleKind, THREE.Group>();
  let currentKind: VehicleKind = "bus";
  let outgoingKind: VehicleKind | null = null;
  let transitionStartMs = 0;
  const transitionMs = 460;

  let smoothBearing = 0;
  let initializedPos = false;
  let lastRenderMs = performance.now();

  const state: Vehicle3DState = {
    visible: false,
    lat: 17.5,
    lon: 78.5,
    bearingRad: 0,
    kind: "bus",
    hopProgress: 0,
    reducedMotion: false,
  };

  const layer: maplibregl.CustomLayerInterface = {
    id,
    type: "custom",
    renderingMode: "3d",

    onAdd(mapInstance, gl) {
      map = mapInstance;
      camera = new THREE.Camera();
      scene = new THREE.Scene();

      // Clean daylight rig for crisp 3D depth on OSM basemap
      const ambient = new THREE.HemisphereLight(0xffffff, 0x64748b, 1.6);
      const sun = new THREE.DirectionalLight(0xffffff, 1.45);
      sun.position.set(140, -110, 220);
      const rim = new THREE.DirectionalLight(0xdcfce7, 0.7);
      rim.position.set(-120, 120, 90);
      scene.add(ambient, sun, rim);

      root = new THREE.Group();
      scene.add(root);

      // Crisp MapAnim-style white halo ring beneath every vehicle so it pops on any map road
      const haloGeo = new THREE.RingGeometry(2.65, 3.25, 36);
      const haloMat = new THREE.MeshBasicMaterial({
        color: 0xffffff,
        transparent: true,
        opacity: 0.92,
        side: THREE.DoubleSide,
        depthWrite: false,
      });
      haloRing = new THREE.Mesh(haloGeo, haloMat);
      haloRing.position.set(0, 0, 0.08);
      root.add(haloRing);

      // Soft expanding pulse ring on hop vehicle switch
      const pulseGeo = new THREE.RingGeometry(2.8, 3.45, 36);
      const pulseMat = new THREE.MeshBasicMaterial({
        color: 0x16a34a,
        transparent: true,
        opacity: 0,
        side: THREE.DoubleSide,
        depthWrite: false,
      });
      pulseRing = new THREE.Mesh(pulseGeo, pulseMat);
      pulseRing.position.set(0, 0, 0.1);
      root.add(pulseRing);

      for (const k of ALL_KINDS) {
        const m = createVehicleModel(k);
        m.visible = false;
        root.add(m);
        models.set(k, m);
      }

      renderer = new THREE.WebGLRenderer({
        canvas: mapInstance.getCanvas(),
        context: gl,
        antialias: true,
      });
      renderer.autoClear = false;
    },

    render(_gl, args) {
      if (!map || !camera || !scene || !renderer || !root) return;
      if (!state.visible) return;

      const now = performance.now();
      const dt = Math.min(0.05, Math.max(0.001, (now - lastRenderMs) / 1000));
      lastRenderMs = now;

      // Exact coordinate lock to the drawn route polyline (zero corner-cutting off-route!)
      // Only steering bearing is smoothly damped for natural rotation around curves.
      if (!initializedPos) {
        smoothBearing = state.bearingRad;
        initializedPos = true;
      } else {
        const rotLerp = Math.min(1, dt * 12);
        smoothBearing = lerpAngle(smoothBearing, state.bearingRad, rotLerp);
      }

      // Softly cross-scale and fade when switching vehicle across hops
      if (state.kind !== currentKind) {
        outgoingKind = currentKind;
        currentKind = state.kind;
        transitionStartMs = now;
      }

      const tRaw = state.reducedMotion ? 1 : Math.min(1, (now - transitionStartMs) / transitionMs);
      const easeIn = easeOutCubic(tRaw);

      if (pulseRing) {
        const pMat = pulseRing.material as THREE.MeshBasicMaterial;
        if (outgoingKind !== null && tRaw < 1 && !state.reducedMotion) {
          pulseRing.scale.setScalar(1 + easeIn * 1.35);
          pMat.opacity = (1 - easeIn) * 0.72;
        } else {
          pMat.opacity = 0;
        }
      }

      for (const [k, m] of models) {
        if (k === currentKind) {
          m.visible = true;
          const sc = outgoingKind !== null && tRaw < 1 ? 0.18 + 0.82 * easeIn : 1;
          const popZ = outgoingKind !== null && tRaw < 1 ? (1 - easeIn) * 0.8 : 0;
          m.scale.setScalar(sc);
          m.position.set(0, 0, popZ);
          setGroupOpacity(m, outgoingKind !== null && tRaw < 1 ? easeIn : 1);
        } else if (k === outgoingKind && tRaw < 1) {
          m.visible = true;
          const fadeOut = 1 - easeIn;
          m.scale.setScalar(0.18 + 0.82 * fadeOut);
          m.position.set(0, 0, easeIn * 0.6);
          setGroupOpacity(m, fadeOut);
        } else {
          m.visible = false;
        }
      }
      if (tRaw >= 1) {
        outgoingKind = null;
      }

      // Subtle alive motion (plane altitude arc, ship wave bob, pedestrian stride)
      let altitudeM = 0;
      let rollRad = 0;
      let pitchRad = 0;
      if (currentKind === "airplane") {
        const arc = Math.sin(Math.PI * state.hopProgress);
        altitudeM = arc * Math.max(80, Math.min(1200, Math.pow(2, Math.max(0, 14 - map.getZoom())) * 9));
        pitchRad = state.reducedMotion ? 0 : Math.cos(Math.PI * state.hopProgress) * 0.14;
      } else if (currentKind === "ship" && !state.reducedMotion) {
        rollRad = Math.sin(now * 0.0032) * 0.06;
        pitchRad = Math.sin(now * 0.0021) * 0.03;
      } else if (currentKind === "walk" && !state.reducedMotion) {
        const activeM = models.get("walk");
        if (activeM && activeM.visible) {
          activeM.position.z += Math.abs(Math.sin(now * 0.011)) * 0.18;
        }
      }

      const merc = maplibregl.MercatorCoordinate.fromLngLat(
        [state.lon, state.lat],
        altitudeM,
      );

      // Bold, highly visible MapAnim-style sizing across city (z15) and intercity (z6) zoom levels
      const zoom = map.getZoom();
      const baseScale = merc.meterInMercatorCoordinateUnits();
      const visualFactor = Math.max(6.2, Math.min(5800, Math.pow(2, 16.3 - zoom) * 7.2));
      const s = baseScale * visualFactor;

      if (haloRing) {
        haloRing.visible = currentKind !== "airplane";
        haloRing.scale.setScalar(currentKind === "train" || currentKind === "metro" ? 1.55 : 1.0);
      }

      const modelMatrix = new THREE.Matrix4()
        .makeTranslation(merc.x, merc.y, merc.z)
        .scale(new THREE.Vector3(s, -s, s))
        .multiply(new THREE.Matrix4().makeRotationZ(smoothBearing))
        .multiply(new THREE.Matrix4().makeRotationX(pitchRad))
        .multiply(new THREE.Matrix4().makeRotationY(rollRad));

      const rawMatrix =
        args.defaultProjectionData?.mainMatrix ??
        (args as unknown as Float64Array);
      const viewProj = new THREE.Matrix4().fromArray(rawMatrix as ArrayLike<number>);
      camera.projectionMatrix = viewProj.multiply(modelMatrix);

      renderer.resetState();
      renderer.render(scene, camera);

      if (outgoingKind !== null && tRaw < 1) {
        map.triggerRepaint();
      }
    },

    onRemove() {
      for (const m of models.values()) {
        disposeObject3D(m);
      }
      if (haloRing) disposeObject3D(haloRing);
      if (pulseRing) disposeObject3D(pulseRing);
      haloRing = null;
      pulseRing = null;
      models.clear();
      renderer = null;
      scene = null;
      camera = null;
      root = null;
      map = null;
    },
  };

  return {
    layer,
    setState(next: Vehicle3DState) {
      if (!state.visible && next.visible) {
        initializedPos = false;
        currentKind = next.kind;
        outgoingKind = null;
      }
      state.visible = next.visible;
      state.lat = next.lat;
      state.lon = next.lon;
      state.bearingRad = next.bearingRad;
      state.kind = next.kind;
      state.hopProgress = next.hopProgress;
      state.reducedMotion = next.reducedMotion;
    },
    dispose() {
      for (const m of models.values()) {
        disposeObject3D(m);
      }
      models.clear();
    },
  };
}
