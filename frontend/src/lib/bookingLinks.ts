import type { RouteHop } from "../types/api";

export interface BookingLink {
  label: string;
  href: string;
  provider:
    | "irctc"
    | "confirmtkt"
    | "redbus"
    | "rapido"
    | "uber"
    | "ola"
    | "nammayatri"
    | "blablacar"
    | "flights";
  copyHint?: string;
  copyMessage?: string;
  autoFills?: boolean;
}

const CITY_STOP_SUFFIXES =
  /\b(bus\s*stand|bus\s*station|central\s*bus\s*station|railway\s*station|junction|jn\.?|x\s*roads?|mgbs|jbs|isbt|airport|metro\s*station|terminal|stand|india|telangana|andhra\s*pradesh|maharashtra|karnataka|tamil\s*nadu|kerala|ut|delhi|goa)\b/gi;

export function toCitySlug(name: string): string {
  const withoutParens = name.replace(/\([^)]*\)/g, " ");
  const beforeComma = withoutParens.split(",")[0] ?? withoutParens;
  const cleaned = beforeComma
    .replace(CITY_STOP_SUFFIXES, " ")
    .replace(/[^a-zA-Z0-9\s-]/g, " ")
    .trim()
    .toLowerCase()
    .replace(/\s+/g, "-")
    .replace(/-+/g, "-")
    .replace(/^-|-$/g, "");
  return cleaned;
}

function extractParenCode(name: string): string | null {
  const m = /\(([A-Z0-9-]{2,6})\)/.exec(name);
  return m ? m[1] : null;
}

function extractServicePairCodes(serviceLabel: string): [string, string] | null {
  const m = /\(([A-Z0-9]{2,5})\s*(?:→|->|-)\s*([A-Z0-9]{2,5})\b/.exec(serviceLabel);
  if (m) return [m[1], m[2]];
  return null;
}

function hopCoords(hop: RouteHop): {
  fromLat: number;
  fromLon: number;
  toLat: number;
  toLon: number;
} | null {
  if (!hop.geometry || hop.geometry.length < 2) return null;
  const start = hop.geometry[0];
  const end = hop.geometry[hop.geometry.length - 1];
  return {
    fromLat: start[0],
    fromLon: start[1],
    toLat: end[0],
    toLon: end[1],
  };
}

function buildUberUrl(hop: RouteHop): string {
  const coords = hopCoords(hop);
  const pName = encodeURIComponent(hop.from_name);
  const dName = encodeURIComponent(hop.to_name);
  if (!coords) {
    return (
      `https://m.uber.com/ul/?action=setPickup` +
      `&pickup[nickname]=${pName}&pickup[formatted_address]=${pName}` +
      `&dropoff[nickname]=${dName}&dropoff[formatted_address]=${dName}`
    );
  }
  return (
    `https://m.uber.com/ul/?action=setPickup` +
    `&pickup[latitude]=${coords.fromLat}&pickup[longitude]=${coords.fromLon}` +
    `&pickup[nickname]=${pName}&pickup[formatted_address]=${pName}` +
    `&dropoff[latitude]=${coords.toLat}&dropoff[longitude]=${coords.toLon}` +
    `&dropoff[nickname]=${dName}&dropoff[formatted_address]=${dName}`
  );
}

function buildOlaUrl(hop: RouteHop): string {
  const coords = hopCoords(hop);
  const pName = encodeURIComponent(hop.from_name);
  const dName = encodeURIComponent(hop.to_name);
  if (!coords) {
    return `https://book.olacabs.com/?address=${pName}&drop_address=${dName}`;
  }
  return (
    `https://book.olacabs.com/?lat=${coords.fromLat}&lng=${coords.fromLon}` +
    `&drop_lat=${coords.toLat}&drop_lng=${coords.toLon}` +
    `&address=${pName}&drop_address=${dName}`
  );
}

function buildRapidoUrl(hop: RouteHop): string {
  const coords = hopCoords(hop);
  const pName = encodeURIComponent(hop.from_name);
  const dName = encodeURIComponent(hop.to_name);
  if (!coords) {
    return `https://www.rapido.bike/?pickup_name=${pName}&drop_name=${dName}`;
  }
  return (
    `https://www.rapido.bike/?pickup_lat=${coords.fromLat}&pickup_lng=${coords.fromLon}` +
    `&drop_lat=${coords.toLat}&drop_lng=${coords.toLon}` +
    `&pickup_name=${pName}&drop_name=${dName}`
  );
}

function buildBlaBlaCarUrl(hop: RouteHop): string {
  const coords = hopCoords(hop);
  const fn = encodeURIComponent(hop.from_name);
  const tn = encodeURIComponent(hop.to_name);
  if (!coords) {
    return `https://www.blablacar.in/search?fn=${fn}&tn=${tn}`;
  }
  const fc = encodeURIComponent(`${coords.fromLat},${coords.fromLon}`);
  const tc = encodeURIComponent(`${coords.toLat},${coords.toLon}`);
  return `https://www.blablacar.in/search?fn=${fn}&tn=${tn}&fc=${fc}&tc=${tc}`;
}

function buildNammaYatriUrl(hop: RouteHop): string {
  const coords = hopCoords(hop);
  const pName = encodeURIComponent(hop.from_name);
  const dName = encodeURIComponent(hop.to_name);
  if (!coords) {
    return `https://www.nammayatri.in/?srcName=${pName}&dstName=${dName}`;
  }
  return (
    `https://www.nammayatri.in/?srcLat=${coords.fromLat}&srcLon=${coords.fromLon}` +
    `&dstLat=${coords.toLat}&dstLon=${coords.toLon}` +
    `&srcName=${pName}&dstName=${dName}`
  );
}

/** Return real HTTPS booking redirect links for an individual route hop with From → To pre-filled. */
export function getHopBookingLinks(hop: RouteHop): BookingLink[] {
  const mode = hop.mode.toLowerCase();
  const svc = hop.bus_or_service.toLowerCase();

  if (mode === "walk" || mode === "metro" || mode === "metro_rail") {
    return [];
  }

  // Trains & suburban rail → IRCTC (+ pre-filled ConfirmTkt when station codes are known)
  if (mode === "train" || mode === "mmts" || svc.includes("train") || svc.includes("rail")) {
    const pair = extractServicePairCodes(hop.bus_or_service);
    const fromCode = pair?.[0] ?? extractParenCode(hop.from_name) ?? "";
    const toCode = pair?.[1] ?? extractParenCode(hop.to_name) ?? "";
    const links: BookingLink[] = [
      {
        label: fromCode && toCode ? `IRCTC (${fromCode}→${toCode})` : "Book on IRCTC",
        href: "https://www.irctc.co.in/nget/train-search",
        provider: "irctc",
        copyHint: fromCode && toCode ? `${fromCode} to ${toCode}` : undefined,
        copyMessage:
          fromCode && toCode
            ? `Copied "${fromCode} to ${toCode}" — IRCTC doesn't support URL auto-fill; paste it or use ConfirmTkt.`
            : undefined,
        autoFills: false,
      },
    ];
    if (fromCode && toCode) {
      links.push({
        label: `ConfirmTkt (${fromCode}→${toCode})`,
        href: `https://www.confirmtkt.com/rbooking-d/trains/from/${encodeURIComponent(fromCode)}/to/${encodeURIComponent(toCode)}`,
        provider: "confirmtkt",
        autoFills: true,
      });
    }
    return links;
  }

  // Flights → Google Flights pre-filled with origin & destination airport codes
  if (mode === "airplane" || svc.includes("flight")) {
    const pair = extractServicePairCodes(hop.bus_or_service);
    const fromCode = pair?.[0] ?? extractParenCode(hop.from_name) ?? toCitySlug(hop.from_name);
    const toCode = pair?.[1] ?? extractParenCode(hop.to_name) ?? toCitySlug(hop.to_name);
    const q = encodeURIComponent(`Flights from ${fromCode} to ${toCode}`);
    return [
      {
        label: `Book Flight (${fromCode}→${toCode})`,
        href: `https://www.google.com/travel/flights?q=${q}`,
        provider: "flights",
        autoFills: true,
      },
    ];
  }

  const hopCopyText = `${hop.from_name} → ${hop.to_name}`;

  // Bike Taxi → Rapido (clipboard hint — no public prefill URL), Uber & Ola (auto-fill supported)
  if (mode === "bike_taxi" || mode === "bike" || svc.includes("bike") || svc.includes("moto")) {
    return [
      {
        label: "Rapido",
        href: buildRapidoUrl(hop),
        provider: "rapido",
        copyHint: hopCopyText,
        copyMessage: `Copied "${hopCopyText}" — Rapido has no public web auto-fill URL; paste it in Rapido (Uber/Ola auto-fill directly).`,
        autoFills: false,
      },
      { label: "Uber", href: buildUberUrl(hop), provider: "uber", autoFills: true },
      { label: "Ola", href: buildOlaUrl(hop), provider: "ola", autoFills: true },
    ];
  }

  // Auto Rickshaw → Namma Yatri (clipboard hint), Ola & Uber (auto-fill supported)
  if (mode === "auto" || svc.includes("auto")) {
    return [
      {
        label: "Namma Yatri",
        href: buildNammaYatriUrl(hop),
        provider: "nammayatri",
        copyHint: hopCopyText,
        copyMessage: `Copied "${hopCopyText}" — Namma Yatri has no public web auto-fill URL; paste it in the app (Uber/Ola auto-fill directly).`,
        autoFills: false,
      },
      { label: "Ola", href: buildOlaUrl(hop), provider: "ola", autoFills: true },
      { label: "Uber", href: buildUberUrl(hop), provider: "uber", autoFills: true },
    ];
  }

  // Carpool / BlaBlaCar → BlaBlaCar India (instead of Uber/Ola)
  if (mode === "carpool" || svc.includes("blablacar") || svc.includes("carpool")) {
    return [
      {
        label: "BlaBlaCar",
        href: buildBlaBlaCarUrl(hop),
        provider: "blablacar",
        copyHint: hopCopyText,
        copyMessage: `Copied "${hopCopyText}" — paste it in BlaBlaCar if search fields aren't pre-filled.`,
        autoFills: false,
      },
    ];
  }

  // Car / Cab → Uber, Ola
  if (mode === "car" || mode === "cab" || svc.includes("cab") || svc.includes("car")) {
    return [
      { label: "Uber", href: buildUberUrl(hop), provider: "uber", autoFills: true },
      { label: "Ola", href: buildOlaUrl(hop), provider: "ola", autoFills: true },
    ];
  }

  // Buses (trunk, deluxe, metro_express, ordinary, bus) → redBus with From → To city slug
  if (
    mode === "trunk" ||
    mode === "deluxe" ||
    mode === "metro_express" ||
    mode === "ordinary" ||
    mode === "bus" ||
    svc.includes("bus") ||
    svc.includes("express")
  ) {
    const fromSlug = toCitySlug(hop.from_name);
    const toSlug = toCitySlug(hop.to_name);
    const href =
      fromSlug && toSlug && fromSlug !== toSlug
        ? `https://www.redbus.in/${fromSlug}-to-${toSlug}-bus`
        : "https://www.redbus.in/bus-tickets";
    return [
      {
        label: "Book on redBus",
        href,
        provider: "redbus",
      },
    ];
  }

  return [];
}
