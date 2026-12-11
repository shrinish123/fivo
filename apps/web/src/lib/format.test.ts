import { describe, expect, it } from "vitest";

import { formatExact } from "./format";

describe("formatExact", () => {
  // 03:45 UTC on 11 Dec is 9:15 am in India and 7:45 pm on the 10th in LA.
  const instant = "2026-12-11T03:45:00Z";

  it("is the time on the user's own clock", () => {
    expect(formatExact(instant, "Asia/Kolkata")).toMatch(/11.*9:15/);
    expect(formatExact(instant, "America/Los_Angeles")).toMatch(/10.*7:45/);
  });

  it("has no timezone name or GMT offset after it", () => {
    for (const tz of ["Asia/Kolkata", "America/Los_Angeles", "Europe/London", undefined]) {
      expect(formatExact(instant, tz)).not.toMatch(/GMT|UTC|IST|PST|[+-]\d{1,2}:\d{2}/);
    }
  });

  it("uses the device's clock for a timezone the browser doesn't know", () => {
    expect(formatExact(instant, "Mars/Olympus_Mons")).toBe(formatExact(instant));
  });
});
