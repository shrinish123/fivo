"use client";

import {
  useEffect,
  useId,
  useRef,
  useState,
  useSyncExternalStore,
} from "react";
import { createPortal } from "react-dom";

// "Are we on the client?" as an external store. The portal target
// (document.body) doesn't exist during SSR, so the server snapshot is
// false and the client snapshot is true. This replaces the classic
// `useState(false)` + `useEffect(() => setMounted(true))` pair, which
// costs an extra render pass on every tooltip on the page.
const subscribeToNothing = () => () => {};
const onClient = () => true;
const onServer = () => false;

interface TooltipProps {
  /** Text shown in the tooltip. */
  label: string;
  /** The element that triggers the tooltip on hover/focus. */
  children: React.ReactNode;
  /** ms to wait after hover before showing. Default 300 to feel snappy
   *  without firing on every flyover. */
  delay?: number;
  /** Optional className on the wrapper span so callers can adjust cursor /
   *  inline display behavior. */
  className?: string;
}

/**
 * GitHub-style hover tooltip. Renders into a portal on document.body so it's
 * never clipped by `overflow:hidden` or `transform` ancestors. Positions
 * itself above the trigger by default and flips below when there's no room.
 * Horizontal placement nudges in from viewport edges so the tooltip never
 * gets cut off on the left or right.
 */
export function Tooltip({
  label,
  children,
  delay = 300,
  className,
}: TooltipProps) {
  const id = useId();
  const triggerRef = useRef<HTMLSpanElement | null>(null);
  const tooltipRef = useRef<HTMLDivElement | null>(null);
  const showTimer = useRef<number | null>(null);
  const [open, setOpen] = useState(false);
  const [pos, setPos] = useState<{
    left: number;
    top: number;
    placement: "top" | "bottom";
  } | null>(null);
  // Avoid SSR mismatch (portal must wait for document).
  const mounted = useSyncExternalStore(
    subscribeToNothing,
    onClient,
    onServer,
  );

  function clearTimer() {
    if (showTimer.current != null) {
      window.clearTimeout(showTimer.current);
      showTimer.current = null;
    }
  }

  function place() {
    const trig = triggerRef.current;
    const tip = tooltipRef.current;
    if (!trig || !tip) return;
    const r = trig.getBoundingClientRect();
    const tw = tip.offsetWidth;
    const th = tip.offsetHeight;
    const margin = 8;
    const vw = window.innerWidth;
    const vh = window.innerHeight;

    // Prefer above; flip below if the trigger is too close to the top.
    const placement: "top" | "bottom" =
      r.top - th - margin < 8 && r.bottom + th + margin < vh ? "bottom" : "top";
    const top =
      placement === "top" ? r.top - th - margin : r.bottom + margin;

    // Center horizontally on the trigger, clamped to viewport.
    let left = r.left + r.width / 2 - tw / 2;
    left = Math.max(8, Math.min(left, vw - tw - 8));
    setPos({ left, top, placement });
  }

  function onEnter() {
    clearTimer();
    showTimer.current = window.setTimeout(() => {
      setOpen(true);
    }, delay);
  }
  function onLeave() {
    clearTimer();
    setOpen(false);
  }
  function onFocus() {
    // Keyboard users get the tooltip without the delay (their focus is
    // already deliberate).
    clearTimer();
    setOpen(true);
  }

  useEffect(() => {
    if (!open) return;
    // Place once on open, then refresh on scroll/resize for as long as the
    // tooltip is visible.
    requestAnimationFrame(place);
    const onScroll = () => place();
    window.addEventListener("scroll", onScroll, true);
    window.addEventListener("resize", onScroll);
    return () => {
      window.removeEventListener("scroll", onScroll, true);
      window.removeEventListener("resize", onScroll);
    };
  }, [open]);

  // Cleanup pending timer on unmount.
  useEffect(() => () => clearTimer(), []);

  return (
    <>
      <span
        ref={triggerRef}
        tabIndex={0}
        aria-describedby={open ? id : undefined}
        onMouseEnter={onEnter}
        onMouseLeave={onLeave}
        onFocus={onFocus}
        onBlur={onLeave}
        className={className}
      >
        {children}
      </span>
      {open &&
        mounted &&
        createPortal(
          <div
            ref={tooltipRef}
            id={id}
            role="tooltip"
            style={{
              position: "fixed",
              left: pos?.left ?? -9999,
              top: pos?.top ?? -9999,
              // Hide until the first place() finishes so we don't see a
              // 1-frame flash at (-9999, -9999) → final.
              visibility: pos ? "visible" : "hidden",
              zIndex: 200,
              pointerEvents: "none",
            }}
            className="max-w-xs px-3 py-2 rounded-lg bg-surface-container-highest text-on-surface text-xs font-medium shadow-lg border border-outline-variant/40 whitespace-nowrap"
          >
            {label}
          </div>,
          document.body,
        )}
    </>
  );
}
