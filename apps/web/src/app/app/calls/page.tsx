"use client";

import {
  getVoiceCall,
  listVoiceCalls,
  type VoiceCallDetailResponse,
  type VoiceCallResponse,
} from "@fivo/api";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense } from "react";

import { CallStatsCard } from "@/components/call-stats-card";
import { PageHeader } from "@/components/page-header";
import { useUser } from "@/components/user-provider";
import { useApi } from "@/hooks/use-api";
import { callHref, callLabel, callStatusLabel, formatDuration } from "@/lib/calls";
import { formatCurrency } from "@/lib/format";

function callWhen(iso: string): string {
  return new Date(iso).toLocaleString(undefined, {
    weekday: "short",
    day: "numeric",
    month: "short",
    hour: "numeric",
    minute: "2-digit",
  });
}

const LANGUAGE_LABEL: Record<string, string> = {
  en: "English",
  hi: "Hindi",
  mr: "Marathi",
  ta: "Tamil",
  bn: "Bengali",
  te: "Telugu",
};

export default function CallsPage() {
  // useSearchParams needs a Suspense boundary under static export.
  return (
    <Suspense fallback={<p className="ui-meta">Loading…</p>}>
      <CallsView />
    </Suspense>
  );
}

function CallsView() {
  const params = useSearchParams();
  const router = useRouter();
  const { user } = useUser();
  const currency = user?.preferred_currency ?? "INR";

  const calls = useApi(() => listVoiceCalls(), []);
  const selectedId = params.get("id") ?? calls.data?.[0]?.id ?? null;
  const detail = useApi(
    () =>
      selectedId
        ? getVoiceCall(selectedId)
        : Promise.resolve<VoiceCallDetailResponse | null>(null),
    [selectedId],
  );

  return (
    <div className="mx-auto max-w-6xl">
      <PageHeader
        title="Calls"
        description="Every check-in call: what you said and what got saved."
        actions={
          <>
            <Link href="/app/settings/" className="ui-btn ui-btn-secondary">
              <span className="material-symbols-outlined" aria-hidden>settings</span>
              Call settings
            </Link>
            <Link href="/talk" className="ui-btn ui-btn-primary">
              <span className="material-symbols-outlined" aria-hidden>call</span>
              Talk to Fivo
            </Link>
          </>
        }
      />

      <CallStatsCard />

      {calls.error ? (
        <p className="text-[13px] text-error">{calls.error}</p>
      ) : calls.loading ? (
        <p className="ui-meta">Loading…</p>
      ) : !calls.data?.length ? (
        <EmptyState />
      ) : (
        <div className="grid grid-cols-1 items-start gap-6 lg:grid-cols-[minmax(0,20rem)_minmax(0,1fr)]">
          <section className="ui-panel min-w-0 overflow-hidden">
            <ul data-testid="calls-list" className="ui-list">
              {calls.data.map((c) => (
                <li key={c.id}>
                  <CallRow
                    call={c}
                    currency={currency}
                    selected={c.id === selectedId}
                    onSelect={() => router.replace(callHref(c.id))}
                  />
                </li>
              ))}
            </ul>
          </section>

          <section data-testid="call-detail" className="ui-panel min-w-0 overflow-hidden">
            {detail.error ? (
              <p className="px-4 py-4 text-[13px] text-error">{detail.error}</p>
            ) : detail.loading || !detail.data ? (
              <p className="ui-meta px-4 py-4">Loading…</p>
            ) : (
              <CallDetail call={detail.data} currency={currency} />
            )}
          </section>
        </div>
      )}
    </div>
  );
}

function EmptyState() {
  return (
    <section className="ui-panel px-4 py-10 text-center">
      <p className="text-[14px] font-medium text-on-surface">No calls yet</p>
      <p className="ui-meta mt-1">
        Talk to Fivo right here in the browser, or add your phone number and
        Fivo will call you to log the day&apos;s spends.
      </p>
      <div className="mt-4 flex justify-center gap-2">
        <Link href="/app/settings/" className="ui-btn ui-btn-secondary">
          Set up daily call
        </Link>
        <Link href="/talk" className="ui-btn ui-btn-primary">
          Talk to Fivo
        </Link>
      </div>
    </section>
  );
}

function isFailed(status: string): boolean {
  return status === "error" || status === "failed";
}

function CallRow({
  call,
  currency,
  selected,
  onSelect,
}: {
  call: VoiceCallResponse;
  currency: string;
  selected: boolean;
  onSelect: () => void;
}) {
  const failed = isFailed(call.status);
  return (
    <button
      type="button"
      onClick={onSelect}
      data-testid="call-row"
      aria-current={selected ? "true" : undefined}
      className={`ui-row w-full items-start text-left transition-colors ${
        selected
          ? "bg-surface-container-high shadow-[inset_2px_0_0_var(--color-on-surface)]"
          : "ui-row-hover"
      }`}
    >
      <div className="min-w-0 flex-1">
        <p className="truncate text-[14px] font-medium text-on-surface">
          {callWhen(call.created_at)}
        </p>
        <p className="ui-meta ui-num mt-0.5">
          {callLabel(call)}
          {call.duration_seconds ? ` · ${formatDuration(call.duration_seconds)}` : ""}
          {call.expense_count > 0 &&
            ` · ${call.expense_count} saved · ${formatCurrency(call.expense_total, currency)}`}
        </p>
      </div>
      <span className={`ui-chip mt-0.5 ${failed ? "!border-error/40 !text-error" : ""}`}>
        {callStatusLabel(call.status)}
      </span>
    </button>
  );
}

function CallDetail({
  call,
  currency,
}: {
  call: VoiceCallDetailResponse;
  currency: string;
}) {
  const failed = isFailed(call.status);
  return (
    <>
      <div className="ui-panel-header">
        <div className="min-w-0">
          <h2 className="ui-panel-title">{callWhen(call.created_at)}</h2>
          <p className="ui-meta ui-num mt-0.5">
            <span className={failed ? "text-error" : undefined}>
              {callStatusLabel(call.status)}
            </span>
            {` · ${callLabel(call)}`}
            {call.duration_seconds ? ` · ${formatDuration(call.duration_seconds)}` : ""}
            {` · ${LANGUAGE_LABEL[call.language] ?? call.language}`}
          </p>
        </div>
      </div>

      <div className="flex flex-col gap-6 px-4 py-4">
        {call.error && (
          <p className="rounded-md border border-error/40 px-3 py-2 text-[13px] text-error">
            {call.error}
          </p>
        )}

        {call.recording_url && (
          <audio
            controls
            preload="none"
            src={call.recording_url}
            data-testid="call-recording"
            className="block h-9 w-full"
          />
        )}

        <section>
          <h3 className="ui-label mb-2">Saved on this call</h3>
          {call.transactions.length === 0 ? (
            <p className="ui-meta">Nothing was saved on this call.</p>
          ) : (
            <ul
              className="ui-list overflow-hidden rounded-md border border-outline-variant"
              data-testid="call-transactions"
            >
              {call.transactions.map((t) => (
                <li key={t.id} className="ui-row py-2.5">
                  <div className="min-w-0 flex-1">
                    <p className="truncate text-[14px] font-medium text-on-surface">
                      {t.merchant_name}
                    </p>
                    {t.category && <p className="ui-meta mt-0.5">{t.category}</p>}
                  </div>
                  <span
                    className={`ui-num text-[14px] font-medium ${t.transaction_type === "income" ? "text-primary" : "text-on-surface"}`}
                  >
                    {t.transaction_type === "income" ? "+" : "−"}
                    {formatCurrency(t.amount, currency)}
                  </span>
                </li>
              ))}
            </ul>
          )}
        </section>

        <section>
          <h3 className="ui-label mb-2">Transcript</h3>
          {call.transcript.length === 0 ? (
            <p className="ui-meta">No transcript for this call yet.</p>
          ) : (
            <ol className="flex flex-col gap-1.5" data-testid="call-transcript">
              {call.transcript.map((turn, i) => (
                <li
                  key={i}
                  className={`flex ${turn.role === "user" ? "justify-end" : "justify-start"}`}
                >
                  <p
                    className={`max-w-[85%] rounded-lg px-3 py-1.5 text-[13.5px] leading-snug ${
                      turn.role === "user"
                        ? "bg-on-surface text-surface"
                        : "bg-surface-container-high text-on-surface"
                    }`}
                  >
                    {turn.text}
                  </p>
                </li>
              ))}
            </ol>
          )}
        </section>
      </div>
    </>
  );
}
