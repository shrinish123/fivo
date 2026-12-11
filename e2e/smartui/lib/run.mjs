// Runs a list of snapshots: open each state, hold it still, hand it over.
import fs from "node:fs";
import path from "node:path";

import { Store, answerApi } from "./api.mjs";
import { DESKTOP, PHONE, hold, launch, openContext, settle } from "./page.mjs";

/** The date a clock on the wall shows at `instant` in `timezone`, as YYYY-MM-DD. */
export const dateIn = (instant, timezone) => new Intl.DateTimeFormat("en-CA", { timeZone: timezone }).format(instant);

/**
 * jobs      from plan() in states.mjs
 * meta      { now, timezone } the clock is frozen at
 * tokens    { demo, lender }: what goes in localStorage for each session
 * record    null, or { api }: ask the real API there and keep its answers in
 *           the returned stores (the caller scrubs and saves them)
 * snapshot  async (page, name, options) => void, or null to take none
 * shots     a folder for local PNGs of what was captured, or null
 * dom       a folder for the captured HTML, or null (two runs should match)
 */
export async function run(jobs, { base, meta, tokens, record = null, snapshot = null, shots = null, dom = null, parallel = 4 }) {
  const now = new Date(meta.now);
  const env = { now, timezone: meta.timezone, today: dateIn(now, meta.timezone) };
  const fresh = Boolean(record);
  const stores = { demo: new Store("demo", { fresh }), lender: new Store("lender", { fresh }) };
  const browser = await launch();
  const queue = [...jobs];
  const failed = [];
  let done = 0;

  async function one({ name, look, mode, state }) {
    const session = state.session ?? "demo";
    const problems = [];
    const context = await openContext(browser, {
      phone: state.phone,
      look,
      mode,
      tokens: session === "none" ? null : tokens[session],
      now,
      timezone: meta.timezone,
    });
    try {
      // Nothing but the app itself is loaded: no third-party scripts or fonts.
      await context.route(
        (url) => url.origin !== new URL(base).origin && !url.pathname.startsWith("/api/v1/"),
        (route) => {
          problems.push(`blocked ${route.request().url()}`);
          return route.abort();
        },
      );
      await answerApi(context, { store: session === "none" ? null : stores[session], mocks: state.mocks, record, liveErrors: state.liveErrors, problems, env });
      const page = await context.newPage();
      page.on("pageerror", (error) => problems.push(`page error: ${String(error).slice(0, 200)}`));

      await page.goto(base + state.path, { waitUntil: "domcontentloaded", timeout: 60_000 });
      if (state.act) {
        await settle(page);
        await state.act(page);
      }
      await settle(page, { ready: state.ready });
      await hold(page, { year: env.today.slice(0, 4) });
      if (problems.length) throw new Error(problems.join("; "));

      const size = state.phone ? PHONE : DESKTOP;
      if (dom) fs.writeFileSync(path.join(dom, `${name}.html`), await page.content());
      if (shots) await page.screenshot({ path: path.join(shots, `${name}.png`), fullPage: !state.window });
      // A width alone asks SmartUI for the whole page; with a height, that window.
      if (snapshot) {
        await snapshot(page, name, {
          web: { browsers: ["chrome"], viewports: [state.window ? [size.width, size.height] : [size.width]] },
        });
      }
    } catch (error) {
      failed.push({ name, error: String(error.message ?? error).split("\n")[0].slice(0, 400) });
      // A recording is all or nothing: the first failure ends it.
      if (record) queue.length = 0;
      if (shots) await context.pages()[0]?.screenshot({ path: path.join(shots, `FAILED-${name}.png`) }).catch(() => {});
    } finally {
      await context.close();
      done += 1;
      if (done % 25 === 0 || done === jobs.length) console.log(`  ${done}/${jobs.length}`);
    }
  }

  for (const dir of [shots, dom]) if (dir) fs.mkdirSync(dir, { recursive: true });
  await Promise.all(
    Array.from({ length: parallel }, async () => {
      while (queue.length) await one(queue.shift());
    }),
  );
  await browser.close();
  return { failed, stores };
}
