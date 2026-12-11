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
  /** `fresh`: start with nothing (a recording), instead of what is on disk. */
  constructor(session, { fresh = false } = {}) {
    this.session = session;
    this.file = path.join(FIXTURES, `${session}.json`);
    this.data = !fresh && fs.existsSync(this.file) ? JSON.parse(fs.readFileSync(this.file, "utf8")) : {};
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
 * store      the session's Store, or null for a signed-out page
 * mocks      the state's mocks, applied in order to the fixture's answer
 * record     null, or { api } to ask the real API at that base URL and keep
 *            its answers (GET only). Nothing is asked of any other address.
 * liveErrors while recording, the answers a state expects to be an error:
 *            { "/path": [403] }. Any other error fails the recording.
 * problems   an array; whatever could not be answered properly is pushed on
 * env        { now, today, timezone } handed to each mock
 */
export async function answerApi(context, { store, mocks = [], record = null, liveErrors = {}, problems, env }) {
  await context.route(`**${PREFIX}/**`, async (route) => {
    const request = route.request();
    const method = request.method();
    const key = keyOf(method, request.url());
    const call = { method, key, path: key.split(" ")[1].split("?")[0], query: new URL(request.url()).searchParams };

    let base = null;
    if (method === "GET" && store) {
      if (record) {
        // The web app decides where its requests go. Only the API that
        // record.mjs checked is ever asked; anything else is refused.
        if (!request.url().startsWith(`${record.api}/`)) {
          problems.push(`refused ${request.url().split("?")[0]}: not the API being recorded (${record.api})`);
          return route.abort();
        }
        const live = await route.fetch();
        const status = live.status();
        let body;
        try {
          body = await live.json();
        } catch {
          problems.push(`${key} answered ${status} with a body that is not JSON`);
          return route.abort();
        }
        if (status >= 400 && !(liveErrors[call.path] ?? []).includes(status)) {
          problems.push(`${key} answered ${status}; a fixture must not hold a failed answer`);
          return route.abort();
        }
        base = { status, body };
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
    if (answer?.problem) problems.push(answer.problem);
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

// What a brand-new account's API answers, endpoint by endpoint (read off a
// real one). Each rule turns the fixture's answer into that. `keep` leaves an
// answer as it is; an endpoint with no rule fails the state, so a new request
// can't slip through `empty` still full.
const keep = (body) => body;
const none = () => [];
const zeroBalance = (account) => ({ ...account, balance: "0.00" });
const EMPTY = {
  "/users/me": keep,
  "/categories": keep,
  // A new account still has its one wallet, holding nothing.
  "/accounts": (body) => body.map(zeroBalance),
  "/accounts/summary": (body) => ({ ...body, total_balance: "0.00", change_percentage: null, accounts: body.accounts.map(zeroBalance) }),
  "/agent/actions/recent": none,
  "/agent/sessions": none,
  "/analytics/budgets": (body) => ({ ...body, items: [] }),
  "/analytics/budgets/contributions": (body) => ({ ...body, total: 0, items: [] }),
  "/analytics/categories": (body) => ({ ...body, total: 0, items: [] }),
  "/analytics/daily": (body) => ({
    ...body,
    spend: body.spend.map(() => 0),
    previous_spend: body.previous_spend.map(() => 0),
    logged: body.logged.map(() => false),
    budget: null,
    budget_starts_on: null,
  }),
  "/analytics/summary": (body) => ({ ...body, income: 0, expense: 0, net: 0, transaction_count: 0 }),
  "/analytics/trend": (body) => ({ ...body, months: body.months.map((m) => ({ ...m, income: 0, expense: 0, net: 0 })) }),
  // (A real new account says `refreshing: true` for its first minute; the
  // state is the settled one.)
  "/insights": (body) => ({ ...body, items: [] }),
  "/insights/feed": (body) => ({ ...body, items: [], age_seconds: null, refreshing: false }),
  "/loans": none,
  "/recurring": none,
  "/transactions": (body) => ({ ...body, groups: [], pagination: { ...body.pagination, total_items: 0, total_pages: 1 } }),
  "/transactions/recent": none,
  "/voice-agent/calls": none,
  "/voice-agent/goal": () => null,
  "/voice-agent/stats": (body) => ({
    ...body,
    calls: 0,
    answered: 0,
    answer_rate: null,
    avg_seconds: null,
    items_logged: 0,
    items_per_call: null,
    days_logged: 0,
    by_kind: Object.fromEntries(Object.keys(body.by_kind).map((kind) => [kind, 0])),
  }),
  "/voice-agent/streak": (body, env) => ({
    ...body,
    current: 0,
    best: 0,
    today_done: false,
    days: body.days.map((day) => ({ ...day, status: day.date === env.today ? "today" : "before" })),
  }),
};

/** An account with nothing in it: no spends, balances, budgets, goal, calls or streak. */
export const empty = (call, answer, env) => {
  if (call.method !== "GET" || !answer) return undefined;
  const rule = EMPTY[call.path];
  if (!rule) {
    const problem = `the empty mock has no rule for ${call.path} (add one to EMPTY in lib/api.mjs)`;
    return { status: 501, body: { detail: problem }, problem };
  }
  return { ...answer, body: rule(answer.body, env) };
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
