/**
 * Hairline icon set for the landing page — 1.25px strokes on a 24px grid.
 */

const PATHS = {
  arrow: <path d="M7 17L17 7M9 7h8v8" />,
  arrowRight: <path d="M5 12h14M13 6l6 6-6 6" />,
  history: <path d="M4.5 12a7.5 7.5 0 102.2-5.3L4.5 9M4.5 4.5V9H9M12 8v4l3 2" />,
  bell: (
    <path d="M6 16.5V11a6 6 0 0112 0v5.5l1.5 1.5h-15L6 16.5zM10 20.5a2 2 0 004 0" />
  ),
  phone: (
    <path d="M5 4h3.2l1.6 4-2 1.3a11 11 0 006 6l1.3-2 4 1.6V18a2 2 0 01-2 2A15 15 0 013 6a2 2 0 012-2z" />
  ),
  check: <path d="M5 12.5l4.5 4.5L19 7.5" />,
  clock: (
    <>
      <circle cx="12" cy="12" r="8.5" />
      <path d="M12 7.5V12l3 2" />
    </>
  ),
  wave: <path d="M4 12h1.5M8 8v8M11.5 5v14M15 9v6M18.5 7v10M21 12h-.5" />,
  receipt: (
    <path d="M6 3h12v18l-2.5-1.5L13 21l-2.5-1.5L8 21l-2-1.5V3zM9 8h6M9 11.5h6M9 15h3.5" />
  ),
  chart: <path d="M4 19h16M7 15l3.5-4 3 2.5L18 8M15 8h3v3" />,
  sparkle: (
    <path d="M12 3.5l1.9 5.1 5.1 1.9-5.1 1.9L12 17.5l-1.9-5.1L5 10.5l5.1-1.9L12 3.5zM18.5 16l.7 1.8 1.8.7-1.8.7-.7 1.8-.7-1.8-1.8-.7 1.8-.7.7-1.8z" />
  ),
  mic: (
    <path d="M12 3a3 3 0 00-3 3v6a3 3 0 006 0V6a3 3 0 00-3-3zM18.5 11.5a6.5 6.5 0 01-13 0M12 18v3" />
  ),
  lock: <path d="M6 11h12v9H6v-9zM8.5 11V8a3.5 3.5 0 017 0v3" />,
  shield: <path d="M12 21s7.5-3.5 7.5-9.5V5.5L12 3 4.5 5.5v6C4.5 17.5 12 21 12 21z" />,
  erase: (
    <path d="M4 7h16M9.5 7V4.5h5V7M18 7l-.8 12.2a1.5 1.5 0 01-1.5 1.3H8.3a1.5 1.5 0 01-1.5-1.3L6 7" />
  ),
  bank: <path d="M3.5 9.5L12 4l8.5 5.5M5.5 10v7M9.5 10v7M14.5 10v7M18.5 10v7M3.5 20h17" />,
  flame: (
    <path d="M12 21c3.6 0 6-2.4 6-5.6 0-3.6-3-5.9-4.2-9.4-2.4 1.7-3.1 4-2.8 5.9-1.2-.6-2-1.8-2.2-3.1C7.2 10.4 6 12.6 6 15.4 6 18.6 8.4 21 12 21z" />
  ),
  target: (
    <>
      <circle cx="12" cy="12" r="8.5" />
      <circle cx="12" cy="12" r="4.5" />
      <circle cx="12" cy="12" r="0.8" />
    </>
  ),
  alert: <path d="M12 4l9 15.5H3L12 4zM12 10v4.5M12 17.2v.3" />,
  users: (
    <path d="M9 11a3.5 3.5 0 100-7 3.5 3.5 0 000 7zM2.5 20c.5-3.4 3.2-5.5 6.5-5.5s6 2.1 6.5 5.5M16 4.3a3.5 3.5 0 010 6.4M18 14.8c1.9.8 3.2 2.6 3.5 5.2" />
  ),
  sun: (
    <>
      <circle cx="12" cy="12" r="4" />
      <path d="M12 2.5v2M12 19.5v2M2.5 12h2M19.5 12h2M5.3 5.3l1.4 1.4M17.3 17.3l1.4 1.4M5.3 18.7l1.4-1.4M17.3 6.7l1.4-1.4" />
    </>
  ),
  moon: <path d="M19.5 14.5A8 8 0 019.5 4.5a8 8 0 1010 10z" />,
  translate: (
    <path d="M4 5.5h9M8.5 4v1.5c0 4-2 7-4.5 8.5M6 9.5c1 2 3 3.5 5.5 4.5M13 20l3.75-9L20.5 20M14.3 17h4.9" />
  ),
} as const;

export type IconName = keyof typeof PATHS;

export function Icon({
  name,
  size = 20,
  className = "",
}: {
  name: IconName;
  size?: number;
  className?: string;
}) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth={1.25}
      strokeLinecap="round"
      strokeLinejoin="round"
      className={className}
      aria-hidden
    >
      {PATHS[name]}
    </svg>
  );
}
