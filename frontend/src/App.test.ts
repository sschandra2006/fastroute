import { describe, expect, it } from "vitest";
import {
  formatAutoColonTime,
  isoToDraftParts,
  parseTime12To24,
} from "./components/DepartModal";
import { formatCostRange, formatDurationRange, formatMinutes } from "./lib/api";
import { getHopBookingLinks, toCitySlug } from "./lib/bookingLinks";
import {
  buildTrailCoordinates,
  compileRouteTrack,
  resolveVehicleKind,
  sampleRouteTrack,
} from "./lib/vehicle3d";
import type { RouteHop } from "./types/api";

describe("formatting helpers", () => {
  it("formats durations cleanly", () => {
    expect(formatMinutes(42)).toBe("42 min");
    expect(formatMinutes(185)).toBe("3h 5m");
    expect(formatDurationRange([25, 34])).toBe("25–34 min");
    expect(formatDurationRange([250, 290])).toBe("4h 10m – 4h 50m");
  });

  it("formats cost ranges cleanly", () => {
    expect(formatCostRange([430, 430])).toBe("₹430");
    expect(formatCostRange([465, 475])).toBe("₹465–₹475");
  });

  it("converts 12h AM/PM time and rejects invalid times", () => {
    expect(parseTime12To24("8:30", "AM")).toBe("08:30");
    expect(parseTime12To24("12:15", "AM")).toBe("00:15");
    expect(parseTime12To24("12:00", "PM")).toBe("12:00");
    expect(parseTime12To24("7:48", "PM")).toBe("19:48");
    expect(parseTime12To24("13:00", "PM")).toBeNull();
    expect(parseTime12To24("08:75", "AM")).toBeNull();
    expect(formatAutoColonTime("08", "0")).toBe("08:");
    expect(formatAutoColonTime("0830", "")).toBe("08:30");
    expect(formatAutoColonTime("08", "08:")).toBe("08");

    const parts = isoToDraftParts("2026-12-21T20:05");
    expect(parts).toEqual({ date: "2026-12-21", timeText: "08:05", meridiem: "PM" });
  });
});

describe("3D vehicle track helpers", () => {
  it("maps every transit mode to the matching 3D vehicle", () => {
    expect(resolveVehicleKind("trunk", "TGSRTC Express")).toBe("bus");
    expect(resolveVehicleKind("ordinary", "City Bus")).toBe("bus");
    expect(resolveVehicleKind("train", "Satavahana Express")).toBe("train");
    expect(resolveVehicleKind("mmts", "MMTS Local")).toBe("train");
    expect(resolveVehicleKind("metro", "Hyderabad Metro")).toBe("metro");
    expect(resolveVehicleKind("airplane", "IndiGo 6E")).toBe("airplane");
    expect(resolveVehicleKind("ship", "Coastal Ferry")).toBe("ship");
    expect(resolveVehicleKind("car", "Own Car")).toBe("car");
    expect(resolveVehicleKind("auto", "Namma Yatri Auto")).toBe("auto");
    expect(resolveVehicleKind("bike_taxi", "Rapido Bike")).toBe("bike");
    expect(resolveVehicleKind("walk", "Walk to station")).toBe("walk");
  });

  it("switches vehicle kind smoothly across multi-hop track progress", () => {
    const baseHop = {
      from_code: "A",
      to_code: "B",
      from_id: "A",
      from_name: "A",
      to_id: "B",
      to_name: "B",
      distance_km: 10,
      duration_min: 20,
      duration_range_min: [18, 24] as [number, number],
      traffic_delay_min: 0,
      traffic_status: "clear" as const,
      wait_min: 0,
      depart_offset_min: 0,
      arrive_offset_min: 20,
      depart_time: "09:00 AM",
      arrive_time: "09:20 AM",
      arrive_window: "09:18–09:24 AM",
      fare_inr: 30,
      mahalakshmi_waived: false,
    };
    const hops: RouteHop[] = [
      {
        ...baseHop,
        step_number: 1,
        mode: "bus",
        bus_or_service: "City Bus",
        geometry: [
          [17.4, 78.4],
          [17.5, 78.4],
        ],
      },
      {
        ...baseHop,
        step_number: 2,
        mode: "train",
        bus_or_service: "Express Train",
        geometry: [
          [17.5, 78.4],
          [17.7, 78.4],
        ],
      },
      {
        ...baseHop,
        step_number: 3,
        mode: "bike_taxi",
        bus_or_service: "Rapido Bike",
        geometry: [
          [17.7, 78.4],
          [17.75, 78.4],
        ],
      },
    ];
    const track = compileRouteTrack(hops, [], "bus");
    expect(sampleRouteTrack(track, 0.1)?.kind).toBe("bus");
    expect(sampleRouteTrack(track, 0.5)?.kind).toBe("train");
    expect(sampleRouteTrack(track, 0.95)?.kind).toBe("bike");
    const mid = sampleRouteTrack(track, 0.5)!;
    expect(mid.kind).toBe("train");
    expect(mid.hopIndex).toBe(1);
    const trail = buildTrailCoordinates(track, mid);
    expect(trail[0]).toEqual([78.4, 17.4]);
    expect(trail[trail.length - 1]).toEqual([mid.lon, mid.lat]);
  });
});

describe("booking redirect links", () => {
  const mkHop = (overrides: Partial<RouteHop>): RouteHop => ({
    step_number: 1,
    from_code: "A",
    to_code: "B",
    from_id: "A",
    from_name: "Secunderabad Junction (SC)",
    to_id: "B",
    to_name: "Vijayawada Jn (BZA)",
    mode: "train",
    bus_or_service: "Satavahana Express #12714 (SC → BZA)",
    distance_km: 270,
    duration_min: 240,
    duration_range_min: [230, 260],
    traffic_delay_min: 0,
    traffic_status: "clear",
    wait_min: 10,
    depart_offset_min: 10,
    arrive_offset_min: 250,
    depart_time: "09:00 AM",
    arrive_time: "01:00 PM",
    arrive_window: "12:55–01:15 PM",
    fare_inr: 250,
    mahalakshmi_waived: false,
    geometry: [
      [17.4344, 78.5018],
      [16.5186, 80.6199],
    ],
    ...overrides,
  });

  it("redirects trains to IRCTC (with station copy hint) and pre-filled ConfirmTkt", () => {
    const links = getHopBookingLinks(mkHop({}));
    expect(links[0].provider).toBe("irctc");
    expect(links[0].href).toBe("https://www.irctc.co.in/nget/train-search");
    expect(links[0].copyHint).toBe("SC to BZA");
    expect(links[1].provider).toBe("confirmtkt");
    expect(links[1].href).toBe("https://www.confirmtkt.com/rbooking-d/trains/from/SC/to/BZA");
  });

  it("redirects buses to redBus with clean city slugs", () => {
    expect(toCitySlug("Hyderabad Bus Stand (MGBS)")).toBe("hyderabad");
    const links = getHopBookingLinks(
      mkHop({
        mode: "trunk",
        bus_or_service: "TGSRTC Express Bus",
        from_name: "Hyderabad (MGBS)",
        to_name: "Vijayawada Bus Stand",
      }),
    );
    expect(links).toHaveLength(1);
    expect(links[0].provider).toBe("redbus");
    expect(links[0].href).toBe("https://www.redbus.in/hyderabad-to-vijayawada-bus");
  });

  it("redirects bike hops to Rapido, Uber, and Ola with exact hop coordinates", () => {
    const links = getHopBookingLinks(
      mkHop({
        mode: "bike_taxi",
        bus_or_service: "Rapido Bike to Station",
        from_name: "Godavarikhani Bus Stand",
        to_name: "MANCHIRYAL (MCI)",
        geometry: [
          [18.7485, 79.5125],
          [18.8787, 79.4488],
        ],
      }),
    );
    expect(links.map((l) => l.provider)).toEqual(["rapido", "uber", "ola"]);
    for (const lnk of links) {
      expect(lnk.href.startsWith("https://")).toBe(true);
      expect(lnk.href).toContain("18.7485");
      expect(lnk.href).toContain("18.8787");
    }
  });

  it("redirects flights to Google Flights with airport IATA codes", () => {
    const links = getHopBookingLinks(
      mkHop({
        mode: "airplane",
        bus_or_service: "Live Flight 6E 202 (HYD → DEL · non-stop)",
        from_name: "Hyderabad Airport (HYD)",
        to_name: "Delhi Airport (DEL)",
      }),
    );
    expect(links[0].provider).toBe("flights");
    expect(links[0].href).toContain("HYD");
    expect(links[0].href).toContain("DEL");
  });
});
