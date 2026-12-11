// Records the fixtures: signs in to a fresh demo account and a demo lender on
// a local API, opens every state once, and writes down what the API answered.
//
//   node record.mjs            (web app on :3000, API on :8000 with
//                               LENDER_DEMO_ENABLED=true)
//
// New fixtures mean new data on every screen, so the next SmartUI build will
// differ from the baseline everywhere: record, then make that build the
// baseline. Never point this at production.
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

// The clock: 7:30 in the evening of the day the demo is seeded for, an hour
// before the evening call, so the Today card has a day behind it and a call
// ahead. (Later than that already? Then now, to the minute.)
const today = dateIn(new Date(), TIMEZONE);
const evening = new Date(`${today}T19:30:00+05:30`);
const now = new Date(Math.max(evening.getTime(), Math.floor(Date.now() / 60_000) * 60_000));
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
for (let i = 0; i < 60; i += 1) {
  const answers = await Promise.all(
    ["/insights", "/insights/feed"].map((p) => fetch(`${API}${p}`, { headers: { Authorization: `Bearer ${tokens.demo.access}` } })),
  );
  const bodies = await Promise.all(answers.map((res) => (res.ok ? res.json() : null)));
  if (bodies.every((body) => body && !body.refreshing)) break;
  await new Promise((r) => setTimeout(r, 2000));
}

for (const file of ["demo.json", "lender.json"]) fs.rmSync(path.join(FIXTURES, file), { force: true });
fs.mkdirSync(FIXTURES, { recursive: true });
fs.writeFileSync(path.join(FIXTURES, "meta.json"), JSON.stringify(meta, null, 1) + "\n");

// One theme is enough: the API's answers don't depend on it.
const jobs = plan({ looks: ["ember"], modes: ["light"] });
console.log(`recording ${jobs.length} states, clock frozen at ${meta.now}`);
const { failed, stores } = await run(jobs, { base: BASE, meta, tokens, record: true, parallel: 1 });
for (const store of Object.values(stores)) {
  store.data = spreadToday(scrub(store.data), { today });
  store.save();
  console.log(`${store.session}: ${Object.keys(store.data).length} answers`);
}
for (const { name, error } of failed) console.error(`FAILED ${name}: ${error}`);
process.exit(failed.length ? 1 : 0);
