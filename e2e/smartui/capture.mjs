// Takes the snapshots. Run through the SmartUI CLI (see README):
//   npx smartui --config .smartui.json exec -- node capture.mjs
//
//   --dry         open every state but send nothing to SmartUI
//   --list        print the snapshot names and exit
//   --shots DIR   also save a local PNG of each capture
//   --dom DIR     also save the captured HTML (compare two runs with diff -r)
//
//   LOOKS=ember,noir  MODES=dark  TIERS=1,2  ONLY='home|login'  PARALLEL=4
//   BASE_URL=http://localhost:3000
import fs from "node:fs";

import { loadMeta } from "./lib/api.mjs";
import { run } from "./lib/run.mjs";
import { LOOKS, MODES, plan } from "./states.mjs";

const args = process.argv.slice(2);
const flag = (name) => args.includes(name);
const value = (name) => (args.includes(name) ? args[args.indexOf(name) + 1] : null);
const list = (text, all) => (text ? text.split(",").map((s) => s.trim()) : all);

const jobs = plan({
  looks: list(process.env.LOOKS, LOOKS),
  modes: list(process.env.MODES, MODES),
  tiers: list(process.env.TIERS, ["1", "2", "3"]).map(Number),
  only: process.env.ONLY ? new RegExp(process.env.ONLY) : null,
});

if (flag("--list")) {
  for (const job of jobs) console.log(job.name);
  console.log(`${jobs.length} snapshots`);
  process.exit(0);
}

let snapshot = null;
if (!flag("--dry")) {
  const smartui = await import("./lib/snapshot.mjs");
  try {
    await smartui.requireSmartUI();
  } catch (error) {
    console.error(error.message);
    process.exit(1);
  }
  snapshot = smartui.snapshot;
}

// Where the README's commands put results and local captures. The CLI writes
// its --fetch-results file after this script ends, and won't make the folder.
fs.mkdirSync(new URL("./out/", import.meta.url), { recursive: true });

const meta = loadMeta();
console.log(`${jobs.length} snapshots, clock frozen at ${meta.now} (${meta.timezone})${snapshot ? "" : ", dry run"}`);
const { failed } = await run(jobs, {
  base: (process.env.BASE_URL || "http://localhost:3000").replace(/\/$/, ""),
  meta,
  // Any value signs the app in; the API that would check it is not used.
  tokens: { demo: { access: "fixture", refresh: "fixture" }, lender: { access: "fixture", refresh: "fixture" } },
  snapshot,
  shots: value("--shots"),
  dom: value("--dom"),
  parallel: Number(process.env.PARALLEL || 4),
});

for (const { name, error } of failed) console.error(`FAILED ${name}: ${error}`);
console.log(`${jobs.length - failed.length} captured, ${failed.length} failed`);
process.exit(failed.length ? 1 : 0);
