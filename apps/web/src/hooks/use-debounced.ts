"use client";

import { useEffect, useState } from "react";

/**
 * `value`, once it has stopped changing for `ms`. For a filter someone is
 * still typing into: every keystroke changes the value, and only the last
 * one is worth a request.
 */
export function useDebounced<T>(value: T, ms: number): T {
  const [settled, setSettled] = useState(value);
  useEffect(() => {
    const timer = setTimeout(() => setSettled(value), ms);
    return () => clearTimeout(timer);
  }, [value, ms]);
  return settled;
}
