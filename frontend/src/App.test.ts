import { describe, expect, it } from "vitest";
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
});
