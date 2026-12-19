import { describe, expect, it } from "vitest";
import {
  formatAutoColonTime,
  isoToDraftParts,
  parseTime12To24,
} from "./components/DepartModal";
import {
  getAvailableVehicleFilters,
  getFirstVehicleFilter,
  orderRoutesTopTwo,
  VEHICLE_FILTERS,
} from "./components/RouteCards";
import { formatCostRange, formatDurationRange, formatMinutes } from "./lib/api";
import type { RouteOption } from "./types/api";

function makeRoute(
  id: string,
  expected_duration_min: number,
  total_cost_inr: number,
  primary_mode: RouteOption["primary_mode"],
  hopModes: string[],
): RouteOption {
  return {
    id,
    name: id,
    primary_mode,
    strategy: "direct_lateral",
    badge: null,
    stops: ["A", "B"],
    polyline: [],
    expected_duration_min,
    duration_range_min: [expected_duration_min, expected_duration_min + 10],
    meat_min: expected_duration_min,
    minutes_saved_vs_baseline: 0,
    catch_probability: 0.9,
    cost: {
      trunk_sunk_inr: 0,
      extra_cost_inr: total_cost_inr,
      total_cost_inr,
      cost_range_inr: [total_cost_inr, total_cost_inr],
      formula: `${total_cost_inr}`,
      items: [],
      cost_per_minute_saved: null,
    },
    hops: hopModes.map((mode, idx) => ({
      step_number: idx + 1,
      from_code: String.fromCharCode(65 + idx),
      to_code: String.fromCharCode(66 + idx),
      from_id: `S${idx}`,
      from_name: `Stop ${idx}`,
      to_id: `S${idx + 1}`,
      to_name: `Stop ${idx + 1}`,
      mode,
      bus_or_service: mode,
      distance_km: 5,
      duration_min: 10,
      duration_range_min: [10, 12],
      traffic_delay_min: 0,
      traffic_status: "clear",
      wait_min: 0,
      depart_offset_min: 0,
      arrive_offset_min: 10,
      depart_time: "10:00 AM",
      depart_window: "10:00 AM",
      arrive_time: "10:10 AM",
      arrive_window: "10:10 AM – 10:12 AM",
      fare_inr: 10,
      mahalakshmi_waived: false,
      geometry: [],
    })),
    ridecheap_quote: null,
    notes: "",
  };
}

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

describe("vehicle filter and top-two ordering", () => {
  it("exposes all vehicle categories in the filter bar", () => {
    expect(VEHICLE_FILTERS.map((f) => f.id)).toEqual([
      "all",
      "bus",
      "train",
      "metro",
      "mmts",
      "airplane",
      "ship",
      "bike",
      "auto",
      "car",
      "walk",
    ]);
  });

  it("classifies routes by the first non-walk vehicle entered from origin", () => {
    expect(getFirstVehicleFilter(makeRoute("r1", 60, 100, "train", ["walk", "train"]))).toBe(
      "train",
    );
    expect(
      getFirstVehicleFilter(makeRoute("r2", 60, 100, "train", ["bike_taxi", "train", "trunk"])),
    ).toBe("bike");
    expect(getFirstVehicleFilter(makeRoute("r3", 60, 100, "metro", ["auto", "metro"]))).toBe(
      "auto",
    );
    expect(
      getFirstVehicleFilter(makeRoute("r4", 60, 100, "metro", ["ordinary", "metro"])),
    ).toBe("bus");
    expect(getFirstVehicleFilter(makeRoute("r5", 60, 100, "car", ["carpool"]))).toBe("car");
    expect(getFirstVehicleFilter(makeRoute("r6", 20, 0, "bus", ["walk"]))).toBe("walk");
  });

  it("orders fastest first, cheapest second when distinct, then remaining routes", () => {
    const mid = makeRoute("mid", 90, 200, "bus", ["ordinary"]);
    const cheapest = makeRoute("cheap", 150, 80, "train", ["train"]);
    const fastest = makeRoute("fast", 45, 500, "airplane", ["airplane"]);
    const other = makeRoute("other", 120, 350, "car", ["car"]);

    const res = orderRoutesTopTwo([mid, cheapest, fastest, other]);
    expect(res.ordered.map((r) => r.id)).toEqual(["fast", "cheap", "mid", "other"]);
    expect(res.quickestRoute?.id).toBe("fast");
    expect(res.cheapestRoute?.id).toBe("cheap");
  });

  it("only returns filter chips for modes that actually have routes", () => {
    const routes = [
      makeRoute("bus1", 60, 100, "bus", ["ordinary"]),
      makeRoute("bike1", 40, 200, "ridecheap", ["bike_taxi", "train"]),
      makeRoute("car1", 50, 500, "car", ["car"]),
      makeRoute("bus2", 70, 90, "bus", ["trunk"]),
    ];
    expect(getAvailableVehicleFilters(routes).map((c) => c.id)).toEqual([
      "all",
      "bus",
      "bike",
      "car",
    ]);
  });

  it("does not duplicate when the fastest route is also the cheapest", () => {
    const r1 = makeRoute("r1", 90, 200, "bus", ["ordinary"]);
    const best = makeRoute("best", 40, 80, "metro", ["metro"]);
    const r3 = makeRoute("r3", 120, 300, "car", ["car"]);

    const res = orderRoutesTopTwo([r1, best, r3]);
    expect(res.ordered.map((r) => r.id)).toEqual(["best", "r1", "r3"]);
    expect(res.quickestRoute?.id).toBe("best");
    expect(res.cheapestRoute?.id).toBe("best");
  });
});
