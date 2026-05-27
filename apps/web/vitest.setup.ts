import "@testing-library/jest-dom/vitest";
import { cleanup } from "@testing-library/react";
import { afterEach } from "vitest";

// Auto-unmount components after each test so leftover DOM from a prior
// test doesn't contaminate the next assertion.
afterEach(() => {
  cleanup();
});
