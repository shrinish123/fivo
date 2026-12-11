/**
 * Calendar dates the way the user lives them.
 *
 * A timestamp is an instant; which day it falls on depends on the
 * timezone. `toISOString().slice(0, 10)` answers for UTC, which is
 * yesterday in India until 5:30 am. These helpers answer for a named
 * timezone (the user's, from their profile) or, with none, the device's.
 */

interface Wall {
  year: number;
  month: number;
  day: number;
  hour: number;
  minute: number;
}

/** What a clock on the wall shows at an instant, in a timezone. */
function wall(when: Date, timeZone?: string): Wall {
  const parts = new Intl.DateTimeFormat("en-US", {
    timeZone,
    hourCycle: "h23",
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
  }).formatToParts(when);
  const read = (type: string) => Number(parts.find((p) => p.type === type)?.value);
  return {
    year: read("year"),
    month: read("month"),
    day: read("day"),
    hour: read("hour"),
    minute: read("minute"),
  };
}

function zoned(when: Date, timeZone?: string): Wall {
  try {
    return wall(when, timeZone);
  } catch {
    // A timezone name this browser doesn't know: the device's is the
    // closest thing to the user's.
    return wall(when);
  }
}

const pad = (n: number) => String(n).padStart(2, "0");

/** The calendar date ("YYYY-MM-DD") an instant falls on. */
export function dateInZone(when: Date | string, timeZone?: string): string {
  const { year, month, day } = zoned(new Date(when), timeZone);
  return `${year}-${pad(month)}-${pad(day)}`;
}

/** Minutes since midnight on the wall clock at an instant (0–1439). */
export function minutesInZone(when: Date | string, timeZone?: string): number {
  const { hour, minute } = zoned(new Date(when), timeZone);
  return hour * 60 + minute;
}

/** Today's date ("YYYY-MM-DD"). */
export function todayInZone(timeZone?: string): string {
  return dateInZone(new Date(), timeZone);
}

/** Midday on a calendar date ("YYYY-MM-DD"), as an ISO instant. Midday
 * keeps a date-only choice on its day in every timezone's reports. */
export function middayInZone(date: string, timeZone?: string): string {
  const [year, month, day] = date.split("-").map(Number);
  const guess = Date.UTC(year, month - 1, day, 12);
  const shown = zoned(new Date(guess), timeZone);
  const offset =
    Date.UTC(shown.year, shown.month - 1, shown.day, shown.hour, shown.minute) - guess;
  return new Date(guess - offset).toISOString();
}

/** A date moved by whole days, months or years ("YYYY-MM-DD" in and out).
 * A day past the end of the month lands on its last day (31 Jan + 1
 * month is 28 or 29 Feb). */
export function shiftDate(
  date: string,
  by: { days?: number; months?: number; years?: number },
): string {
  const [year, month, day] = date.split("-").map(Number);
  const months = (by.months ?? 0) + 12 * (by.years ?? 0);
  const first = new Date(Date.UTC(year, month - 1 + months, 1));
  const lastDay = new Date(
    Date.UTC(first.getUTCFullYear(), first.getUTCMonth() + 1, 0),
  ).getUTCDate();
  const moved = new Date(
    Date.UTC(
      first.getUTCFullYear(),
      first.getUTCMonth(),
      Math.min(day, lastDay) + (by.days ?? 0),
    ),
  );
  return moved.toISOString().slice(0, 10);
}

/** The first and last day of the month a date is in. */
export function monthRange(date: string): { start: string; end: string } {
  const [year, month] = date.split("-").map(Number);
  const lastDay = new Date(Date.UTC(year, month, 0)).getUTCDate();
  return {
    start: `${year}-${pad(month)}-01`,
    end: `${year}-${pad(month)}-${pad(lastDay)}`,
  };
}
