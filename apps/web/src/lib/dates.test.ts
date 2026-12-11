import { afterEach, describe, expect, it, vi } from "vitest";

import { dateInZone, middayInZone, minutesInZone, monthRange, shiftDate, todayInZone } from "./dates";

afterEach(() => {
  vi.useRealTimers();
});

describe("dateInZone", () => {
  it("files an instant under the day it is in that timezone", () => {
    // 19:30 UTC on 8 Dec is 01:00 on 9 Dec in India and 11:30 on 8 Dec in LA.
    const instant = "2026-12-08T19:30:00+00:00";
    expect(dateInZone(instant, "Asia/Kolkata")).toBe("2026-12-09");
    expect(dateInZone(instant, "America/Los_Angeles")).toBe("2026-12-08");
    expect(dateInZone(instant, "UTC")).toBe("2026-12-08");
  });

  it("falls back to the device for a timezone it doesn't know", () => {
    expect(dateInZone("2026-12-08T12:00:00+00:00", "Mars/Olympus_Mons")).toMatch(
      /^2026-12-0[89]$/,
    );
  });
});

describe("minutesInZone", () => {
  it("is the wall clock's minutes since midnight in that timezone", () => {
    // 15:12 UTC is 8:42 pm in India and 7:12 am in LA.
    expect(minutesInZone("2026-12-10T15:12:00Z", "Asia/Kolkata")).toBe(20 * 60 + 42);
    expect(minutesInZone("2026-12-10T15:12:00Z", "America/Los_Angeles")).toBe(7 * 60 + 12);
    expect(minutesInZone("2026-12-10T18:30:00Z", "Asia/Kolkata")).toBe(0);
  });

  it("falls back to the device's clock for a timezone the browser doesn't know", () => {
    const here = minutesInZone("2026-12-10T15:12:00Z");
    expect(minutesInZone("2026-12-10T15:12:00Z", "Mars/Olympus_Mons")).toBe(here);
  });
});

describe("todayInZone", () => {
  it("is the user's date, not UTC's", () => {
    vi.useFakeTimers();
    vi.setSystemTime(new Date("2026-11-30T20:00:00Z")); // 01:30 on 1 Dec in India
    expect(todayInZone("Asia/Kolkata")).toBe("2026-12-01");
    expect(todayInZone("UTC")).toBe("2026-11-30");
  });
});

describe("middayInZone", () => {
  it.each([
    ["Asia/Kolkata", "2026-12-09T06:30:00.000Z"],
    ["America/Los_Angeles", "2026-12-09T20:00:00.000Z"],
    ["Pacific/Kiritimati", "2026-12-08T22:00:00.000Z"],
    ["UTC", "2026-12-09T12:00:00.000Z"],
  ])("is 12:00 on that date in %s", (timeZone, expected) => {
    const iso = middayInZone("2026-12-09", timeZone);
    expect(iso).toBe(expected);
    // ...and so stays on that date there.
    expect(dateInZone(iso, timeZone)).toBe("2026-12-09");
  });
});

describe("shiftDate", () => {
  it("moves by days, months and years", () => {
    expect(shiftDate("2026-12-28", { days: 7 })).toBe("2027-01-04");
    expect(shiftDate("2026-11-15", { months: 3 })).toBe("2027-02-15");
    expect(shiftDate("2026-11-15", { years: 1 })).toBe("2027-11-15");
  });

  it("lands on the last day of a shorter month", () => {
    expect(shiftDate("2027-01-31", { months: 1 })).toBe("2027-02-28");
    expect(shiftDate("2028-02-29", { years: 1 })).toBe("2029-02-28");
  });
});

describe("monthRange", () => {
  it("is the month's first and last day", () => {
    expect(monthRange("2026-12-08")).toEqual({ start: "2026-12-01", end: "2026-12-31" });
    expect(monthRange("2028-02-10")).toEqual({ start: "2028-02-01", end: "2028-02-29" });
  });
});
