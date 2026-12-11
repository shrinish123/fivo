// Opening a page in one exact, repeatable condition, and holding it still.
import { chromium } from "playwright";

export const DESKTOP = { width: 1440, height: 900 };
export const PHONE = { width: 390, height: 844 };

export function launch() {
  return chromium.launch({
    headless: true,
    // The voice pop-up asks for a microphone; these give it a silent fake one.
    args: ["--use-fake-device-for-media-stream", "--use-fake-ui-for-media-stream"],
  });
}

/**
 * A browser context for one capture: the viewport, the frozen clock, the
 * theme and mode, and the signed-in session, all set before the app loads.
 */
export async function openContext(browser, { phone, look, mode, tokens, storage = {}, now, timezone }) {
  const context = await browser.newContext({
    viewport: phone ? PHONE : DESKTOP,
    deviceScaleFactor: 1,
    reducedMotion: "reduce",
    colorScheme: "light",
    locale: "en-IN",
    timezoneId: timezone,
    permissions: ["microphone"],
  });
  // Date.now() and new Date() answer `now` for good; timers still run, so
  // the app's own waits and debounces behave.
  await context.clock.setFixedTime(now);
  const items = { "fivo:theme": mode, "fivo:look": look, ...storage };
  if (tokens) {
    items["fivo:access_token"] = tokens.access;
    items["fivo:refresh_token"] = tokens.refresh;
    items["fivo:demo"] = "1";
  }
  await context.addInitScript((entries) => {
    for (const [k, v] of Object.entries(entries)) {
      if (v === null) localStorage.removeItem(k);
      else localStorage.setItem(k, v);
    }
  }, items);
  return context;
}

/** Wait until the page has stopped changing: requests done, no skeletons,
 *  fonts in, and the DOM quiet for a moment. */
export async function settle(page, { ready, timeout = 20_000 } = {}) {
  await page.waitForLoadState("networkidle", { timeout }).catch(() => {});
  // One selector or several; every one has to be on screen.
  for (const selector of [ready ?? []].flat()) await page.locator(selector).first().waitFor({ state: "visible", timeout });
  await page.waitForFunction(() => !document.querySelector(".animate-pulse, .animate-spin"), null, { timeout });
  await page.evaluate(async () => {
    await document.fonts.ready;
    // Quiet: no DOM change for 300 ms (give up after 8 s and take what's there).
    await new Promise((resolve) => {
      let timer = setTimeout(done, 300);
      const giveUp = setTimeout(done, 8000);
      const seen = new MutationObserver(() => {
        clearTimeout(timer);
        timer = setTimeout(done, 300);
      });
      seen.observe(document.documentElement, { subtree: true, childList: true, attributes: true, characterData: true });
      function done() {
        clearTimeout(timer);
        clearTimeout(giveUp);
        seen.disconnect();
        resolve();
      }
    });
    await document.fonts.ready;
  });
}

// What SmartUI renders is this DOM, in its own browser, with no JavaScript
// and no reduced-motion setting. So anything that moves is stopped in the
// DOM itself: animations jump to their end, transitions and carets go.
const STILL = `
*, *::before, *::after {
  animation-delay: 0s !important;
  animation-duration: 0s !important;
  animation-iteration-count: 1 !important;
  transition: none !important;
  caret-color: transparent !important;
  scroll-behavior: auto !important;
}`;

/**
 * Take out everything that differs from run to run without being the app.
 * `year` is the frozen clock's: the landing and privacy footers print the
 * year on the server, where the browser's frozen clock doesn't reach, so
 * "(c) 2026" would become "(c) 2027" on 1 January.
 */
export async function hold(page, { year }) {
  await page.mouse.move(0, 0);
  await page.evaluate(
    ({ css, year }) => {
      // Next's dev overlay, and scripts (they don't run where SmartUI renders).
      document.querySelectorAll("nextjs-portal, script, link[rel=preload][as=script], link[rel=modulepreload]").forEach((n) => n.remove());
      // A click leaves focus (a ring, a caret) on what was clicked.
      if (document.activeElement instanceof HTMLElement) document.activeElement.blur();
      document.querySelectorAll("[autofocus]").forEach((n) => n.removeAttribute("autofocus"));
      // SmartUI renders from the top whatever was scrolled to here.
      window.scrollTo(0, 0);
      // The copyright year: the first four digits after a (c) sign, wherever
      // React split the text.
      const texts = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
      let afterSign = false;
      for (let node = texts.nextNode(); node; node = texts.nextNode()) {
        const at = node.data.indexOf("\u00a9");
        if (at >= 0) afterSign = true;
        if (!afterSign) continue;
        const from = at >= 0 ? at : 0;
        const found = /\d{4}/.exec(node.data.slice(from));
        if (found) {
          node.data = node.data.slice(0, from + found.index) + year + node.data.slice(from + found.index + 4);
          afterSign = false;
        } else if (node.data.slice(from).replace("\u00a9", "").trim()) {
          afterSign = false; // other words came first: not a year line
        }
      }
      if (!document.getElementById("visual-still")) {
        const style = document.createElement("style");
        style.id = "visual-still";
        style.textContent = css;
        document.head.appendChild(style);
      }
    },
    { css: STILL, year },
  );
  await page.evaluate(() => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r))));
}
