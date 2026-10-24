import { z } from "zod";

import {
  accountResponse,
  accountSummaryResponse,
  type AccountCreate,
  type AccountResponse,
  type AccountSummaryResponse,
} from "./schemas/account";
import {
  budgetOverviewResponse,
  type BudgetOverviewResponse,
} from "./schemas/budget";
import {
  chatMessageListResponse,
  chatSessionResponse,
  type ChatMessageListResponse,
  type ChatSessionResponse,
} from "./schemas/chat";
import {
  agentEvent,
  agentMessageListResponse,
  agentProposalCommitResponse,
  agentProposalResponse,
  agentRecentAction,
  agentSessionResponse,
  type AgentEvent,
  type AgentMessageListResponse,
  type AgentProposalCommitResponse,
  type AgentProposalResponse,
  type AgentRecentAction,
  type AgentSessionResponse,
  type AgentTurnRequest,
} from "./schemas/agent";
import {
  voiceCommitResponse,
  voiceParseResponse,
  voiceRecordListResponse,
  voiceTranscriptionResponse,
  type VoiceCommandDraft,
  type VoiceCommitResponse,
  type VoiceParseResponse,
  type VoiceRecordListResponse,
  type VoiceTranscriptionResponse,
} from "./schemas/voice";
import {
  budgetContributionsResponse,
  budgetVsActualResponse,
  categoryBreakdownResponse,
  monthlySummaryResponse,
  trendResponse,
  type BudgetContributionsResponse,
  type BudgetVsActualResponse,
  type CategoryBreakdownResponse,
  type MonthlySummaryResponse,
  type TrendResponse,
} from "./schemas/analytics";
import {
  insightFeedResponse,
  insightGenerationResponse,
  insightListResponse,
  insightResponse,
  type InsightFeedResponse,
  type InsightGenerationResponse,
  type InsightListResponse,
  type InsightResponse,
  type InsightStatus,
} from "./schemas/insight";
import {
  budgetOverallProgressResponse,
  type BudgetOverallProgressResponse,
  type OnboardingCompletePayload,
} from "./schemas/onboarding";
import {
  categoryResponse,
  type CategoryCreate,
  type CategoryResponse,
} from "./schemas/category";
import {
  recurringResponse,
  type RecurringCreate,
  type RecurringResponse,
  type RecurringUpdate,
} from "./schemas/recurring";
import {
  borrowerDetailResponse,
  lenderLink,
  portfolioResponse,
  type BorrowerDetailResponse,
  type LenderLink,
  type PortfolioResponse,
} from "./schemas/lender";
import {
  loanResponse,
  type LoanCreate,
  type LoanResponse,
  type LoanUpdate,
} from "./schemas/loan";
import {
  transactionListResponse,
  transactionResponse,
  type TransactionCreate,
  type TransactionListResponse,
  type TransactionResponse,
  type TransactionUpdate,
} from "./schemas/transaction";
import {
  tokenResponse,
  userResponse,
  type LoginRequest,
  type TokenResponse,
  type UserCreate,
  type UserResponse,
  type UserUpdate,
} from "./schemas/user";
import {
  voiceCallDetailResponse,
  voiceCallResponse,
  webCallResponse,
  weeklyGoalResponse,
  streakResponse,
  callStatsResponse,
  type CallKind,
  type VoiceCallDetailResponse,
  type VoiceCallResponse,
  type WebCallResponse,
  type WeeklyGoalResponse,
  type StreakResponse,
  type CallStatsResponse,
} from "./schemas/voice-call";
import { clearTokens, getAccessToken, setTokens } from "./tokens";

// All auth + refresh-on-expiry lives in http.ts — one axios instance with
// request + response interceptors. Every endpoint wrapper below routes
// through `httpJson` / `http`; nothing here calls fetch directly.
import {
  ApiError,
  authedSSEFetch,
  BASE_URL,
  http,
  httpJson,
} from "./http";

export { ApiError };

// Thin shim preserving the legacy `request(path, { method, body, query,
// schema, skipAuth })` signature so existing endpoint wrappers don't have
// to change. Internally it just calls `httpJson` on the shared axios
// instance — all auth, refresh, retry, and error parsing happen there.
interface RequestOptions<S extends z.ZodTypeAny | undefined> {
  method?: "GET" | "POST" | "PUT" | "PATCH" | "DELETE";
  body?: unknown;
  query?: Record<string, string | number | boolean | undefined>;
  schema?: S;
  skipAuth?: boolean;
}

function request<S extends z.ZodTypeAny | undefined = undefined>(
  path: string,
  opts: RequestOptions<S> = {},
): Promise<S extends z.ZodTypeAny ? z.infer<S> : unknown> {
  const params: Record<string, string | number | boolean> = {};
  if (opts.query) {
    for (const [k, v] of Object.entries(opts.query)) {
      if (v !== undefined) params[k] = v;
    }
  }
  return httpJson({
    url: path,
    method: opts.method ?? "GET",
    data: opts.body,
    params,
    schema: opts.schema,
    skipAuth: opts.skipAuth,
  }) as Promise<S extends z.ZodTypeAny ? z.infer<S> : unknown>;
}

// === Auth ===

export async function signup(input: UserCreate): Promise<TokenResponse> {
  const data = await request("/auth/signup", {
    method: "POST",
    body: input,
    schema: tokenResponse,
    skipAuth: true,
  });
  setTokens(data.access_token, data.refresh_token);
  return data;
}

export async function login(input: LoginRequest): Promise<TokenResponse> {
  const data = await request("/auth/login", {
    method: "POST",
    body: input,
    schema: tokenResponse,
    skipAuth: true,
  });
  setTokens(data.access_token, data.refresh_token);
  return data;
}

/** A seeded sandbox account, no signup ("Try Fivo"). Signs the browser in. */
export async function startDemo(): Promise<TokenResponse> {
  const data = await request("/auth/demo", {
    method: "POST",
    schema: tokenResponse,
    skipAuth: true,
  });
  setTokens(data.access_token, data.refresh_token);
  return data;
}

/** "Try the lender view": a loan officer on the demo branch, no signup. */
export async function startLenderDemo(): Promise<TokenResponse> {
  const data = await request("/auth/demo-lender", {
    method: "POST",
    schema: tokenResponse,
    skipAuth: true,
  });
  setTokens(data.access_token, data.refresh_token);
  return data;
}

/** Lender board: borrowers sharing with this lender, riskiest first. */
export function getPortfolio(): Promise<PortfolioResponse> {
  return request("/lender/portfolio", { schema: portfolioResponse });
}

export function getBorrowerDetail(id: string): Promise<BorrowerDetailResponse> {
  return request(`/lender/borrowers/${id}`, { schema: borrowerDetailResponse });
}

export function inviteBorrower(phone: string): Promise<{ status: string }> {
  return request("/lender/invite", {
    method: "POST",
    body: { phone },
    schema: z.object({ status: z.string() }),
  });
}

/** Borrower: lenders that asked to see, or see, my weekly totals. */
export function listSharing(): Promise<LenderLink[]> {
  return request("/sharing", { schema: z.array(lenderLink) });
}

export function setSharing(linkId: string, share: boolean): Promise<LenderLink[]> {
  return request(`/sharing/${linkId}`, {
    method: "POST",
    body: { share },
    schema: z.array(lenderLink),
  });
}

export async function googleSignin(idToken: string): Promise<TokenResponse> {
  const data = await request("/auth/google", {
    method: "POST",
    body: { id_token: idToken },
    schema: tokenResponse,
    skipAuth: true,
  });
  setTokens(data.access_token, data.refresh_token);
  return data;
}

export function logout(): void {
  clearTokens();
}

export function isAuthenticated(): boolean {
  return !!getAccessToken();
}

// === Users ===

export function getMe(): Promise<UserResponse> {
  return request("/users/me", { schema: userResponse });
}

export function updateMe(input: UserUpdate): Promise<UserResponse> {
  return request("/users/me", { method: "PATCH", body: input, schema: userResponse });
}

// === Voice calls (Bolna daily check-in) ===

/** Ring the signed-in user now. 422 if they have no phone number. */
export function startVoiceCall(kind: CallKind = "daily"): Promise<VoiceCallResponse> {
  return request("/voice-agent/calls", {
    method: "POST",
    query: { kind },
    schema: voiceCallResponse,
  });
}

export function listVoiceCalls(): Promise<VoiceCallResponse[]> {
  return request("/voice-agent/calls", { schema: z.array(voiceCallResponse) });
}

/** Start an in-browser call: creates the call and mints its SDK session. */
export function startWebCall(kind: CallKind = "daily"): Promise<WebCallResponse> {
  return request("/voice-agent/web-call", {
    method: "POST",
    query: { kind },
    schema: webCallResponse,
  });
}

/** Logging streak: current, best, last 14 days. */
export function getStreak(): Promise<StreakResponse> {
  return request("/voice-agent/streak", { schema: streakResponse });
}

/** The last 30 days of calls: answer rate, length, items per call. */
export function getCallStats(): Promise<CallStatsResponse> {
  return request("/voice-agent/stats", { schema: callStatsResponse });
}

/** The goal from the latest weekly review, with progress; null if none. */
export function getWeeklyGoal(): Promise<WeeklyGoalResponse | null> {
  return request("/voice-agent/goal", { schema: weeklyGoalResponse.nullable() });
}

/** Close a web call that ended before the agent answered. */
export function cancelWebCall(id: string): Promise<VoiceCallResponse> {
  return request(`/voice-agent/web-call/${id}/cancel`, {
    method: "POST",
    schema: voiceCallResponse,
  });
}

/** One call with its transcript and the expenses it saved. */
export function getVoiceCall(id: string): Promise<VoiceCallDetailResponse> {
  return request(`/voice-agent/calls/${id}`, { schema: voiceCallDetailResponse });
}

// === Accounts ===

export function listAccounts(): Promise<AccountResponse[]> {
  return request("/accounts", { schema: z.array(accountResponse) });
}

export function getAccountsSummary(): Promise<AccountSummaryResponse> {
  return request("/accounts/summary", { schema: accountSummaryResponse });
}

export function createAccount(input: AccountCreate): Promise<AccountResponse> {
  return request("/accounts", { method: "POST", body: input, schema: accountResponse });
}

// === Categories ===

export function listCategories(): Promise<CategoryResponse[]> {
  return request("/categories", { schema: z.array(categoryResponse) });
}

export function createCategory(input: CategoryCreate): Promise<CategoryResponse> {
  return request("/categories", { method: "POST", body: input, schema: categoryResponse });
}

// === Transactions ===

export type ListTransactionsParams = {
  page?: number;
  per_page?: number;
  category_id?: string;
  transaction_type?: "expense" | "income";
  payment_method?: "upi" | "card" | "bank_transfer" | "cash" | "wallet";
  status?: "completed" | "pending" | "failed" | "cancelled";
  /** ISO YYYY-MM-DD. Matches the backend `date_from` param (used to be
   *  misnamed `start_date` here, which silently no-op'd). */
  date_from?: string;
  /** ISO YYYY-MM-DD. Matches the backend `date_to` param. */
  date_to?: string;
  amount_min?: number;
  amount_max?: number;
  merchant?: string;
  /** Free-text search; backend exposes this as `q`. */
  q?: string;
  sort_by?: "occurred_at" | "amount" | "merchant_name";
  sort_order?: "asc" | "desc";
  group_by?: "date";
};

export function listTransactions(
  params: ListTransactionsParams = {},
): Promise<TransactionListResponse> {
  return request("/transactions", {
    query: params as Record<string, string | number | boolean | undefined>,
    schema: transactionListResponse,
  });
}

export function getRecentTransactions(limit = 5): Promise<TransactionResponse[]> {
  return request("/transactions/recent", {
    query: { limit },
    schema: z.array(transactionResponse),
  });
}

export function createTransaction(input: TransactionCreate): Promise<TransactionResponse> {
  return request("/transactions", { method: "POST", body: input, schema: transactionResponse });
}

export function getTransaction(transactionId: string): Promise<TransactionResponse> {
  return request(`/transactions/${transactionId}`, { schema: transactionResponse });
}

export function updateTransaction(
  transactionId: string,
  patch: TransactionUpdate,
): Promise<TransactionResponse> {
  return request(`/transactions/${transactionId}`, {
    method: "PATCH",
    body: patch,
    schema: transactionResponse,
  });
}

export function deleteTransaction(transactionId: string): Promise<void> {
  return request(`/transactions/${transactionId}`, { method: "DELETE" }) as Promise<void>;
}

// --- Distribution: spread a transaction across N months for budget views ---

export interface DistributionPayload {
  /** First-of-month (or any date in the start month — server normalizes). */
  start_month: string;
  /** Number of consecutive months to spread across (1..120). */
  months: number;
}

export function setTransactionDistribution(
  transactionId: string,
  payload: DistributionPayload,
): Promise<TransactionResponse> {
  return request(`/transactions/${transactionId}/distribution`, {
    method: "PUT",
    body: payload,
    schema: transactionResponse,
  });
}

export function clearTransactionDistribution(
  transactionId: string,
): Promise<TransactionResponse> {
  return request(`/transactions/${transactionId}/distribution`, {
    method: "DELETE",
    schema: transactionResponse,
  });
}

// === Budgets ===

export function getBudgetsOverview(): Promise<BudgetOverviewResponse> {
  return request("/budgets/overview", { schema: budgetOverviewResponse });
}

// === Chat ===

export function createChatSession(
  title?: string | null,
): Promise<ChatSessionResponse> {
  return request("/chat/sessions", {
    method: "POST",
    body: { title: title ?? null },
    schema: chatSessionResponse,
  });
}

export function listChatSessions(): Promise<ChatSessionResponse[]> {
  return request("/chat/sessions", { schema: z.array(chatSessionResponse) });
}

export function listChatMessages(
  sessionId: string,
): Promise<ChatMessageListResponse> {
  return request(`/chat/sessions/${sessionId}/messages`, {
    schema: chatMessageListResponse,
  });
}

export interface PostedMessage {
  id: string;
  session_id: string;
  role: "user";
  content: string;
}

export async function postChatMessage(
  sessionId: string,
  content: string,
): Promise<PostedMessage> {
  const data = await request(`/chat/sessions/${sessionId}/messages`, {
    method: "POST",
    body: { content },
  });
  return data as PostedMessage;
}

export interface ChatStreamHandlers {
  onDelta: (text: string) => void;
  onDone: (messageId: string) => void;
  onError?: (message: string) => void;
  signal?: AbortSignal;
}

/**
 * Streams the assistant reply for a session via SSE.
 * Caller must have already POSTed the user message via `postChatMessage`.
 */
export async function streamAssistantReply(
  sessionId: string,
  handlers: ChatStreamHandlers,
): Promise<void> {
  // SSE doesn't go through axios — axios+browser streaming is awkward — but
  // it still uses the shared 401-refresh-retry logic via authedSSEFetch.
  const res = await authedSSEFetch(
    `${BASE_URL}/chat/sessions/${sessionId}/stream`,
    {
      method: "POST",
      headers: { Accept: "text/event-stream" },
      signal: handlers.signal,
    },
  );

  if (!res.ok || !res.body) {
    const detail = await res.text().catch(() => res.statusText);
    throw new ApiError(res.status, "STREAM_FAILED", detail || "Stream failed");
  }

  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buf = "";
  let eventName = "message";

  while (true) {
    const { value, done } = await reader.read();
    if (done) break;
    buf += decoder.decode(value, { stream: true });

    let idx: number;
    while ((idx = buf.indexOf("\n\n")) !== -1) {
      const raw = buf.slice(0, idx);
      buf = buf.slice(idx + 2);
      eventName = "message";
      let data = "";
      for (const line of raw.split("\n")) {
        if (line.startsWith("event:")) eventName = line.slice(6).trim();
        else if (line.startsWith("data:")) data += line.slice(5).trim();
      }
      if (!data) continue;
      try {
        const parsed: unknown = JSON.parse(data);
        if (eventName === "delta") {
          const text = (parsed as { text?: string }).text;
          if (typeof text === "string") handlers.onDelta(text);
        } else if (eventName === "done") {
          const id = (parsed as { message_id?: string }).message_id;
          if (typeof id === "string") handlers.onDone(id);
        } else if (eventName === "error") {
          const msg = (parsed as { message?: string }).message ?? "stream error";
          handlers.onError?.(msg);
        }
      } catch {
        // ignore malformed frame
      }
    }
  }
}

// === Agent ===
//
// Tool-calling agent. SSE wire format mirrors the backend's
// agent_service.run_turn emitter — events carry discriminated payloads
// shaped by agentEvent.

export async function listAgentSessions(): Promise<AgentSessionResponse[]> {
  const res = await http.get("/agent/sessions");
  return z.array(agentSessionResponse).parse(res.data);
}

export async function listAgentMessages(
  sessionId: string,
): Promise<AgentMessageListResponse> {
  const res = await http.get(`/agent/sessions/${sessionId}/messages`);
  return agentMessageListResponse.parse(res.data);
}

export interface AgentStreamHandlers {
  onEvent: (event: AgentEvent) => void;
  onError?: (message: string) => void;
  signal?: AbortSignal;
}

/**
 * Stream an agent turn. The caller doesn't pre-create a session: the
 * first turn's `message.created` event carries the freshly-minted
 * session_id, which subsequent calls in this session echo back via
 * `request.session_id`.
 */
export async function streamAgentTurn(
  request: AgentTurnRequest,
  handlers: AgentStreamHandlers,
): Promise<void> {
  const res = await authedSSEFetch(`${BASE_URL}/agent/messages`, {
    method: "POST",
    headers: {
      Accept: "text/event-stream",
      "Content-Type": "application/json",
    },
    body: JSON.stringify(request),
    signal: handlers.signal,
  });

  if (!res.ok || !res.body) {
    const detail = await res.text().catch(() => res.statusText);
    throw new ApiError(res.status, "STREAM_FAILED", detail || "Stream failed");
  }

  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buf = "";

  while (true) {
    const { value, done } = await reader.read();
    if (done) break;
    buf += decoder.decode(value, { stream: true });

    let idx: number;
    while ((idx = buf.indexOf("\n\n")) !== -1) {
      const raw = buf.slice(0, idx);
      buf = buf.slice(idx + 2);
      let eventName = "message";
      let data = "";
      for (const line of raw.split("\n")) {
        if (line.startsWith("event:")) eventName = line.slice(6).trim();
        else if (line.startsWith("data:")) data += line.slice(5).trim();
      }
      if (!data) continue;
      try {
        const json = JSON.parse(data);
        // Wire format puts event name in `event:` and payload in `data:`,
        // but zod's discriminated union expects them merged on `type` —
        // shim before parsing.
        const event = agentEvent.parse({ type: eventName, ...json });
        handlers.onEvent(event);
      } catch (err) {
        handlers.onError?.(
          err instanceof Error ? err.message : "malformed agent event",
        );
      }
    }
  }
}

export async function commitAgentProposal(
  proposalId: string,
  edits?: Record<string, unknown>,
): Promise<AgentProposalCommitResponse> {
  const res = await http.post(`/agent/proposals/${proposalId}/commit`, {
    edits: edits ?? null,
  });
  return agentProposalCommitResponse.parse(res.data);
}

export async function cancelAgentProposal(
  proposalId: string,
): Promise<{ proposal: AgentProposalResponse }> {
  const res = await http.post(`/agent/proposals/${proposalId}/cancel`);
  return z.object({ proposal: agentProposalResponse }).parse(res.data);
}

export async function listRecentAgentActions(): Promise<AgentRecentAction[]> {
  const res = await http.get("/agent/actions/recent");
  return z.array(agentRecentAction).parse(res.data);
}

// === Voice ===
//
// React Native on Android drops a FormData request without an explicit
// multipart Content-Type (axios reports "Network Error" and nothing is
// sent); RN fills in the boundary itself. Browsers are unaffected: axios
// strips this header for FormData there and the browser sets its own.
const MULTIPART = { headers: { "Content-Type": "multipart/form-data" } };
//
// Parse-then-commit flow. The single /voice/command/parse endpoint
// handles text, audio, and file inputs uniformly and returns a Draft
// (no DB writes). /voice/commit then persists the final edited draft.
// /voice/transcribe stays as a chat-only speech-to-text helper.

export async function parseVoiceCommand(
  input:
    | { transcript: string }
    | { audio: Blob; language?: string; filename?: string }
    | { file: Blob; filename?: string },
): Promise<VoiceParseResponse> {
  const form = new FormData();
  if ("transcript" in input) {
    form.append("transcript", input.transcript);
  } else if ("audio" in input) {
    const filename = input.filename ?? guessFilename(input.audio.type);
    form.append("audio", input.audio, filename);
    if (input.language) form.append("language", input.language);
  } else {
    const filename = input.filename ?? guessFilename(input.file.type);
    form.append("file", input.file, filename);
  }
  const res = await http.post("/voice/command/parse", form, MULTIPART);
  return voiceParseResponse.parse(res.data);
}

export async function commitVoiceCommand(
  draft: VoiceCommandDraft,
): Promise<VoiceCommitResponse> {
  const res = await http.post("/voice/commit", { draft });
  return voiceCommitResponse.parse(res.data);
}

export async function transcribeAudio(
  blob: Blob,
  options?: { language?: string; filename?: string },
): Promise<VoiceTranscriptionResponse> {
  const form = new FormData();
  const filename = options?.filename ?? guessFilename(blob.type);
  form.append("audio", blob, filename);
  if (options?.language) form.append("language", options.language);

  const res = await http.post("/voice/transcribe", form, MULTIPART);
  return voiceTranscriptionResponse.parse(res.data);
}

export function listVoiceRecords(): Promise<VoiceRecordListResponse> {
  return request("/voice/records", { schema: voiceRecordListResponse });
}

// === Analytics ===

export function getMonthlySummary(month?: string): Promise<MonthlySummaryResponse> {
  return request("/analytics/summary", {
    query: month ? { month } : undefined,
    schema: monthlySummaryResponse,
  });
}

export function getCategoryBreakdown(params: {
  date_from: string;
  date_to: string;
  transaction_type?: "expense" | "income";
  limit?: number;
}): Promise<CategoryBreakdownResponse> {
  return request("/analytics/categories", {
    query: params as Record<string, string | number | boolean | undefined>,
    schema: categoryBreakdownResponse,
  });
}

export function getSpendingTrend(months = 6): Promise<TrendResponse> {
  return request("/analytics/trend", {
    query: { months },
    schema: trendResponse,
  });
}

export function getBudgetVsActual(month?: string): Promise<BudgetVsActualResponse> {
  return request("/analytics/budgets", {
    query: month ? { month } : undefined,
    schema: budgetVsActualResponse,
  });
}

export function getBudgetContributions(params: {
  month?: string;
  /** Pass null/undefined for the Overall (cross-category) budget. */
  categoryId?: string | null;
}): Promise<BudgetContributionsResponse> {
  const query: Record<string, string> = {};
  if (params.month) query.month = params.month;
  if (params.categoryId) query.category_id = params.categoryId;
  return request("/analytics/budgets/contributions", {
    query,
    schema: budgetContributionsResponse,
  });
}

// === Exports ===

async function downloadAuthed(path: string, filename: string): Promise<void> {
  // axios with responseType: 'blob' — interceptors still handle auth + 401.
  const res = await http.get(path, { responseType: "blob" });
  const blob = res.data as Blob;
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
}

export interface ExportTransactionsParams {
  date_from?: string;
  date_to?: string;
}

export async function downloadTransactionsCsv(
  params: ExportTransactionsParams = {},
): Promise<void> {
  const qp = new URLSearchParams();
  if (params.date_from) qp.set("date_from", params.date_from);
  if (params.date_to) qp.set("date_to", params.date_to);
  const qs = qp.toString();
  const path = `/exports/transactions.csv${qs ? `?${qs}` : ""}`;
  const today = new Date().toISOString().slice(0, 10);
  await downloadAuthed(path, `fivo-transactions-${today}.csv`);
}

export async function downloadMonthlySummaryPdf(month?: string): Promise<void> {
  const qs = month ? `?month=${encodeURIComponent(month)}` : "";
  const label = month ?? new Date().toISOString().slice(0, 7);
  await downloadAuthed(`/exports/summary.pdf${qs}`, `fivo-summary-${label}.pdf`);
}

// === Insights ===

export function listInsights(
  status?: InsightStatus,
  limit?: number,
): Promise<InsightListResponse> {
  return request("/insights", {
    query: { status, limit },
    schema: insightListResponse,
  });
}

export function generateInsights(
  month?: string,
): Promise<InsightGenerationResponse> {
  return request("/insights/generate", {
    method: "POST",
    body: { month: month ?? null },
    schema: insightGenerationResponse,
  });
}

export function getInsightsFeed(limit = 3): Promise<InsightFeedResponse> {
  return request("/insights/feed", {
    query: { limit },
    schema: insightFeedResponse,
  });
}

export function updateInsightStatus(
  insightId: string,
  status: InsightStatus,
): Promise<InsightResponse> {
  return request(`/insights/${insightId}`, {
    method: "PATCH",
    body: { status },
    schema: insightResponse,
  });
}

// === Onboarding + overall budget ===

export function completeOnboarding(
  payload: OnboardingCompletePayload,
): Promise<UserResponse> {
  return request("/onboarding/complete", {
    method: "POST",
    body: payload,
    schema: userResponse,
  });
}

export function getOverallBudgetProgress(): Promise<BudgetOverallProgressResponse> {
  return request("/budgets/overall-progress", {
    schema: budgetOverallProgressResponse,
  });
}

// === Recurring transactions ===

export function listRecurring(): Promise<RecurringResponse[]> {
  return request("/recurring", { schema: z.array(recurringResponse) });
}

export function createRecurring(
  payload: RecurringCreate,
): Promise<RecurringResponse> {
  return request("/recurring", {
    method: "POST",
    body: payload,
    schema: recurringResponse,
  });
}

export function updateRecurring(
  id: string,
  payload: RecurringUpdate,
): Promise<RecurringResponse> {
  return request(`/recurring/${id}`, {
    method: "PATCH",
    body: payload,
    schema: recurringResponse,
  });
}

export async function deleteRecurring(id: string): Promise<void> {
  await request(`/recurring/${id}`, {
    method: "DELETE",
    schema: z.object({ message: z.string() }),
  });
}

/** Loans and credit cards, active first by next due date. */
export function listLoans(): Promise<LoanResponse[]> {
  return request("/loans", { schema: z.array(loanResponse) });
}

export function createLoan(payload: LoanCreate): Promise<LoanResponse> {
  return request("/loans", { method: "POST", body: payload, schema: loanResponse });
}

export function updateLoan(id: string, payload: LoanUpdate): Promise<LoanResponse> {
  return request(`/loans/${id}`, { method: "PATCH", body: payload, schema: loanResponse });
}

export async function deleteLoan(id: string): Promise<void> {
  await request(`/loans/${id}`, {
    method: "DELETE",
    schema: z.object({ message: z.string() }),
  });
}

/** Pay the next installment (default: the full amount, today). */
export function payLoan(
  id: string,
  payload: { amount?: number; paid_on?: string } = {},
): Promise<LoanResponse> {
  return request(`/loans/${id}/pay`, { method: "POST", body: payload, schema: loanResponse });
}

export async function runDueRecurring(): Promise<{ message: string }> {
  return request("/recurring/run-due", {
    method: "POST",
    schema: z.object({ message: z.string() }),
  });
}

function guessFilename(mime: string): string {
  if (mime.includes("webm")) return "audio.webm";
  if (mime.includes("ogg")) return "audio.ogg";
  if (mime.includes("wav")) return "audio.wav";
  if (mime.includes("mpeg") || mime.includes("mp3")) return "audio.mp3";
  if (mime.includes("mp4") || mime.includes("m4a")) return "audio.m4a";
  return "audio.bin";
}
