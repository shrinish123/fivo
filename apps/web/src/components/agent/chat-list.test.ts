import { describe, expect, it } from "vitest";

import { groupByDay, timeLabel } from "./chat-list";

const row = (id: string, updated_at: string) => ({
  id,
  title: id,
  created_at: updated_at,
  updated_at,
});

describe("chat list dates", () => {
  const now = new Date(2026, 11, 25, 18, 0);

  it("groups chats by how long ago they were used", () => {
    const groups = groupByDay(
      [
        row("a", new Date(2026, 11, 25, 9, 0).toISOString()),
        row("b", new Date(2026, 11, 24, 22, 0).toISOString()),
        row("c", new Date(2026, 11, 20, 12, 0).toISOString()),
        row("d", new Date(2026, 11, 2, 12, 0).toISOString()),
        row("e", new Date(2026, 9, 3, 12, 0).toISOString()),
      ],
      now,
    );
    expect(groups.map(([label, rows]) => [label, rows.map((r) => r.id)])).toEqual([
      ["Today", ["a"]],
      ["Yesterday", ["b"]],
      ["Previous 7 days", ["c"]],
      ["Previous 30 days", ["d"]],
      [new Date(2026, 9, 3).toLocaleDateString(undefined, { month: "long", year: "numeric" }), ["e"]],
    ]);
  });

  it("labels a time by day", () => {
    expect(timeLabel(new Date(2026, 11, 24, 9, 0).toISOString(), now)).toBe("Yesterday");
    expect(timeLabel(new Date(2026, 11, 22, 9, 0).toISOString(), now)).toBe(
      new Date(2026, 11, 22).toLocaleDateString(undefined, { weekday: "long" }),
    );
  });
});
