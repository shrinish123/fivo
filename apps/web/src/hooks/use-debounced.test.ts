import { act, renderHook } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { useDebounced } from "./use-debounced";

beforeEach(() => vi.useFakeTimers());
afterEach(() => vi.useRealTimers());

describe("useDebounced", () => {
  it("hands over a value only once it has stopped changing", () => {
    const { result, rerender } = renderHook(({ value }) => useDebounced(value, 300), {
      initialProps: { value: "2" },
    });
    expect(result.current).toBe("2");

    // A date typed one segment at a time.
    for (const value of ["20", "202", "2026"]) {
      rerender({ value });
      act(() => void vi.advanceTimersByTime(100));
      expect(result.current).toBe("2");
    }

    act(() => void vi.advanceTimersByTime(300));
    expect(result.current).toBe("2026");
  });
});
