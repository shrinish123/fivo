// Records the fixtures: signs in to a fresh demo account and a demo lender on
// a local API, opens every state once, and writes down what the API answered.
//
//   node record.mjs            (web app on :3000, API on :8000 with
//                               LENDER_DEMO_ENABLED=true; before 7:30 pm IST)
//
// New fixtures mean new data on every screen, so the next SmartUI build will
// differ from the baseline everywhere: record, then make that build the
// baseline. Never point this at production. Nothing is written to fixtures/
// unless the whole recording worked.
import fs from "node:fs";
import path from "node:path";

import { FIXTURES } from "./lib/api.mjs";
import { dateIn, run } from "./lib/run.mjs";
import { scrub, spreadToday } from "./lib/scrub.mjs";
import { plan } from "./states.mjs";

const BASE = (process.env.BASE_URL || "http://localhost:3000").replace(/\/$/, "");
const API = (process.env.API_URL || "http://localhost:8000/api/v1").replace(/\/$/, "");
const TIMEZONE = "Asia/Kolkata"; // the demo account's
if (!/^http:\/\/(localhost|127\.0\.0\.1)[:/]/.test(API)) throw new Error("record.mjs only talks to a local API");

// The clock: always 7:30 in the evening of the day the demo is seeded for, an
// hour before the evening call, so the Today card has a day behind it and a
// call ahead. The call states in states.mjs are written around that time.
// The demo account's data ends at the moment it is made, so a recording made
// after 7:30 pm would hold entries from the frozen clock's future: refuse.
const today = dateIn(new Date(), TIMEZONE);
const now = new Date(`${today}T19:30:00+05:30`);
if (Date.now() > now.getTime()) {
  throw new Error("It is past 7:30 pm in Asia/Kolkata. The suite's clock is frozen at 7:30 pm on the recording day, so record earlier in the day (after midnight IST is fine).");
}
const meta = { now: now.toISOString(), timezone: TIMEZONE };

async function signIn(endpoint) {
  const res = await fetch(`${API}${endpoint}`, { method: "POST" });
  if (!res.ok) throw new Error(`${endpoint} answered ${res.status}: is the API up${endpoint.includes("lender") ? " with LENDER_DEMO_ENABLED=true" : ""}?`);
  const body = await res.json();
  return { access: body.access_token, refresh: body.refresh_token };
}
const tokens = { demo: await signIn("/auth/demo"), lender: await signIn("/auth/demo-lender") };

// Insights are written by a model after the account is made: wait for them,
// or the fixture would hold a half-finished Home.
let settled = false;
for (let i = 0; i < 60 && !settled; i += 1) {
  const answers = await Promise.all(
    ["/insights", "/insights/feed"].map((p) => fetch(`${API}${p}`, { headers: { Authorization: `Bearer ${tokens.demo.access}` } })),
  );
  const bodies = await Promise.all(answers.map((res) => (res.ok ? res.json() : null)));
  settled = bodies.every((body) => body && !body.refreshing);
  if (!settled) await new Promise((r) => setTimeout(r, 2000));
}
if (!settled) throw new Error("The demo account's insights were not ready after 2 minutes (the request failed, or they are still being written). Nothing was recorded.");

// One theme is enough: the API's answers don't depend on it.
const jobs = plan({ looks: ["ember"], modes: ["light"] });
console.log(`recording ${jobs.length} states, clock frozen at ${meta.now}`);
const { failed, stores } = await run(jobs, { base: BASE, meta, tokens, record: { api: API }, parallel: 1 });
for (const { name, error } of failed) console.error(`FAILED ${name}: ${error}`);
if (failed.length) {
  console.error("Nothing was written: fixtures/ is as it was.");
  process.exit(1);
}

// Only now, and only scrubbed, does anything reach the tracked files.
fs.mkdirSync(FIXTURES, { recursive: true });
for (const store of Object.values(stores)) {
  store.data = spreadToday(scrub(store.data), { today });
  store.save();
  console.log(`${store.session}: ${Object.keys(store.data).length} answers`);
}
fs.writeFileSync(path.join(FIXTURES, "meta.json"), JSON.stringify(meta, null, 1) + "\n");
