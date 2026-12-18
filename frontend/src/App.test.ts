import { describe, expect, it } from "vitest";
import { formatMinutes } from "./lib/api";

describe("formatMinutes", () => {
  it("formats sub-hour and multi-hour durations cleanly", () => {
    expect(formatMinutes(42)).toBe("42 min");
    expect(formatMinutes(185)).toBe("3h 5m");
  });
});
