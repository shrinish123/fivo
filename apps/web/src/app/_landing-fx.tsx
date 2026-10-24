"use client";

import { useEffect } from "react";

/**
 * Landing-page scroll reveals. Walks every `.fl-reveal` element with
 * IntersectionObserver and adds `.is-revealed` as it enters the
 * viewport; landing.css does the fade-up. Siblings get a staggered
 * delay so neighbouring cards cascade instead of popping in lockstep.
 *
 * Mounted once at the bottom of the landing page. Renders nothing.
 */
export function LandingFx() {
  useEffect(() => {
    const targets = Array.from(
      document.querySelectorAll<HTMLElement>(".fl-reveal"),
    );
    targets.forEach((el, i) => {
      el.style.transitionDelay = `${(i % 3) * 90}ms`;
    });

    if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) {
      targets.forEach((el) => el.classList.add("is-revealed"));
      return;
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

    // Headless full-page captures (SmartUI, search renderers) snapshot
    // without scrolling; without this they'd record an empty page.
    const fallback = window.setTimeout(() => {
      targets.forEach((el) => el.classList.add("is-revealed"));
    }, 2500);

    return () => {
      io.disconnect();
      window.clearTimeout(fallback);
    };
  }, []);

  return null;
}
