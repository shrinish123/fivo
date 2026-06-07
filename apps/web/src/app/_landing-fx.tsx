"use client";

import { useEffect } from "react";

/**
 * Landing-page motion behaviour. Two responsibilities:
 *
 *  1. Toggle `.scrolled` on the sticky header (data-landing-nav) once
 *     the user has scrolled past a few pixels — gives the nav a hairline
 *     bottom border so it visually separates from the content below it.
 *
 *  2. Walk every `[data-reveal]` element with IntersectionObserver and
 *     add `.is-revealed` as it enters the viewport. Pair with the CSS
 *     in globals.css that fades + translates from translateY(20px) to
 *     none. Siblings get a staggered transition-delay so neighbouring
 *     reveals cascade instead of popping in lockstep.
 *
 * Mounted once at the bottom of the landing page. Renders nothing.
 * Server Components can host this without going client themselves.
 */
export function LandingFx() {
  useEffect(() => {
    const nav = document.querySelector<HTMLElement>("[data-landing-nav]");
    const onScroll = () => {
      if (!nav) return;
      nav.classList.toggle("scrolled", window.scrollY > 12);
    };
    onScroll();
    window.addEventListener("scroll", onScroll, { passive: true });

    const reduce = window.matchMedia(
      "(prefers-reduced-motion: reduce)",
    ).matches;

    const targets = Array.from(
      document.querySelectorAll<HTMLElement>("[data-reveal]"),
    );

    // Set the stagger before observing so the first element is delay-0,
    // second is delay-60ms, third is delay-120ms, then it wraps. Three
    // is the sweet spot — bigger windows feel laggy on slow connections.
    targets.forEach((el, i) => {
      el.style.transitionDelay = `${(i % 3) * 80}ms`;
    });

    if (reduce) {
      // Reduced motion: reveal immediately, skip the observer entirely.
      targets.forEach((el) => el.classList.add("is-revealed"));
      return () => window.removeEventListener("scroll", onScroll);
    }

    const io = new IntersectionObserver(
      (entries) => {
        entries.forEach((entry) => {
          if (entry.isIntersecting) {
            entry.target.classList.add("is-revealed");
            io.unobserve(entry.target);
          }
        });
      },
      { threshold: 0.12 },
    );
    targets.forEach((el) => io.observe(el));

    // Fallback: after the typical "read the hero + start scrolling" window
    // has passed, force-reveal anything IO hasn't picked up. Real users
    // who scroll within this window still get the per-section reveal as
    // IO fires earlier. The fallback exists for headless full-page capture
    // tools (SmartUI, search-engine renderers) that snapshot without
    // scrolling — without this they record an empty middle-of-page since
    // below-fold reveals stay at opacity:0.
    const fallback = window.setTimeout(() => {
      targets.forEach((el) => {
        if (!el.classList.contains("is-revealed")) {
          el.classList.add("is-revealed");
        }
      });
    }, 2500);

    return () => {
      window.removeEventListener("scroll", onScroll);
      io.disconnect();
      window.clearTimeout(fallback);
    };
  }, []);

  return null;
}
