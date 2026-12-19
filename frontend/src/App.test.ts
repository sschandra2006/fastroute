import { describe, expect, it } from "vitest";
import {
  formatAutoColonTime,
  isoToDraftParts,
  parseTime12To24,
} from "./components/DepartModal";
import { formatCostRange, formatDurationRange, formatMinutes } from "./lib/api";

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
