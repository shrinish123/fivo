// The app's API, answered from fixture files.
//
// Every request the web app sends to /api/v1 is caught here. In replay (the
// default) the answer comes from fixtures/<session>.json, so a run needs only
// the web app, not the API. In record mode (record.mjs) the request goes to
// the real API and the answer is written down.
//
// A state changes what the app sees with "mocks": functions that take the
// request and the fixture's answer and return another answer. That is how one
// recorded account becomes an empty one, a failing one, or a real (non-demo)
// one with a phone number.
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

export const FIXTURES = path.join(path.dirname(fileURLToPath(import.meta.url)), "..", "fixtures");
const PREFIX = "/api/v1";

/** "GET /transactions?page=1&per_page=20": the query sorted, so order doesn't matter. */
export function keyOf(method, url) {
  const u = new URL(url);
  const query = [...u.searchParams.entries()]
    .sort(([a, x], [b, y]) => a.localeCompare(b) || x.localeCompare(y))
    .map(([k, v]) => `${k}=${v}`)
    .join("&");
  return `${method} ${u.pathname.slice(u.pathname.indexOf(PREFIX) + PREFIX.length)}${query ? `?${query}` : ""}`;
}

export function loadMeta() {
  return JSON.parse(fs.readFileSync(path.join(FIXTURES, "meta.json"), "utf8"));
}

/** One session's recorded answers: { "GET /users/me": { status, body }, ... }. */
export class Store {
  constructor(session) {
    this.session = session;
    this.file = path.join(FIXTURES, `${session}.json`);
    this.data = fs.existsSync(this.file) ? JSON.parse(fs.readFileSync(this.file, "utf8")) : {};
  }
  get(key) {
    return this.data[key];
  }
  set(key, value) {
    this.data[key] = value;
  }
  save() {
    const sorted = Object.fromEntries(Object.keys(this.data).sort().map((k) => [k, this.data[k]]));
    fs.writeFileSync(this.file, JSON.stringify(sorted, null, 1) + "\n");
  }
}

/**
 * Answer a context's API requests.
 *
 * store    the session's Store, or null for a signed-out page
 * mocks    the state's mocks, applied in order to the fixture's answer
 * record   true: ask the real API and keep the answer (GET only)
 * problems an array; requests nothing could answer are pushed onto it
 * env      { now, today, timezone } handed to each mock
 */
export async function answerApi(context, { store, mocks = [], record = false, problems, env }) {
  await context.route(`**${PREFIX}/**`, async (route) => {
    const request = route.request();
    const method = request.method();
    const key = keyOf(method, request.url());
    const call = { method, key, path: key.split(" ")[1].split("?")[0], query: new URL(request.url()).searchParams };

    let base = null;
    if (method === "GET" && store) {
      if (record) {
        const live = await route.fetch();
        let body = null;
        try {
          body = await live.json();
        } catch {
          body = null;
        }
        base = { status: live.status(), body };
        store.set(key, base);
      } else {
        base = store.get(key) ?? null;
      }
    }

    let answer = base ? structuredClone(base) : null;
    for (const mock of mocks) {
      const next = await mock(call, answer, env);
      if (next !== undefined) answer = next;
    }
    if (answer === "hang") return; // never answered: the page stays loading
    if (!answer) {
      problems.push(`no fixture for ${key}`);
      answer = { status: 501, body: { detail: `No fixture for ${key}` } };
    }
    await route.fulfill({
      status: answer.status,
      contentType: "application/json",
      body: JSON.stringify(answer.body),
    });
  });
}

// --- mocks ------------------------------------------------------------------
// A mock is (call, answer, env) => a new answer, or undefined to leave it.

/** GET /users/me with some fields replaced. */
export const me = (fields) => (call, answer) =>
  call.method === "GET" && call.path === "/users/me" && answer
    ? { ...answer, body: { ...answer.body, ...fields } }
    : undefined;

/** A real (not demo) account that takes the evening call on a phone. */
export const REAL_ACCOUNT = {
  is_demo: false,
  daily_call_enabled: true,
  daily_call_time: "20:30:00",
  daily_call_days: 127,
  phone_number: "+910000000000",
  streaks_enabled: true,
};

/** An account with nothing in it: every list empty, every total zero. */
export const empty = (call, answer) => {
  if (call.method !== "GET" || !answer) return undefined;
  if (call.path === "/users/me" || call.path === "/categories") return undefined;
  const j = answer.body;
  if (call.path === "/analytics/daily") {
    return {
      ...answer,
      body: {
        ...j,
        spend: j.spend.map(() => 0),
        previous_spend: j.previous_spend.map(() => 0),
        logged: j.logged.map(() => false),
        budget: null,
        budget_starts_on: null,
      },
    };
  }
  if (call.path === "/voice-agent/streak") return { ...answer, body: { ...j, current: 0, today_done: false } };
  if (Array.isArray(j)) return { ...answer, body: [] };
  if (j && typeof j === "object") {
    const body = { ...j };
    for (const k of Object.keys(body)) if (Array.isArray(body[k])) body[k] = [];
    if ("total" in body && typeof body.total !== "object") body.total = 0;
    if ("refreshing" in body) body.refreshing = false;
    return { ...answer, body };
  }
  return undefined;
};

/** Every request but the account itself fails. */
export const failing = (call) =>
  call.method === "GET" && call.path !== "/users/me" ? { status: 500, body: { detail: "Server error" } } : undefined;

/**
 * Today's evening call, as the Today card reads it from GET /voice-agent/calls.
 * `status` null: no call today. Otherwise the newest recorded call is re-dated
 * to today, placed `minutesAgo` before the frozen time, and given the status.
 */
export const eveningCall = (status, { minutesAgo = 28 } = {}) => (call, answer, env) => {
  if (call.method !== "GET" || call.path !== "/voice-agent/calls" || !answer) return undefined;
  const earlier = answer.body.filter((c) => c.call_date !== env.today);
  if (!status || !answer.body.length) return { ...answer, body: earlier };
  const tonight = {
    ...answer.body[0],
    kind: "daily",
    trigger: "scheduled",
    call_date: env.today,
    status,
    created_at: new Date(env.now.getTime() - minutesAgo * 60_000).toISOString(),
    duration_seconds: status === "completed" ? 140 : null,
  };
  return { ...answer, body: [tonight, ...earlier] };
};

/** POST /auth/login refuses the password. */
export const loginRefused = (call) =>
  call.method === "POST" && call.path === "/auth/login"
    ? { status: 401, body: { detail: "Invalid email or password" } }
    : undefined;
