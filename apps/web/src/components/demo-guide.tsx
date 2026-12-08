"use client";

import Link from "next/link";

import { useUser } from "./user-provider";

const STEPS: Array<{ icon: string; title: string; body: string; href: string; cta: string }> = [
  {
    icon: "call",
    title: "Talk to Fivo",
    body: "The call Fivo makes every evening, in your browser. Say “auto 80, chai 20”, or “make my food budget 3,000”.",
    href: "/talk",
    cta: "Start a call",
  },
  {
    icon: "event_repeat",
    title: "Try the weekly review",
    body: "Fivo recaps your week, asks one question, and helps you set next week's goal.",
    href: "/talk?kind=review",
    cta: "Start a review",
  },
  {
    icon: "history",
    title: "Read a past call",
    body: "Three evening check-ins and last Sunday's review, with transcripts and what each logged.",
    href: "/app/calls/",
    cta: "Open Calls",
  },
  {
    icon: "auto_awesome",
    title: "Ask the agent",
    body: "“How much did I spend on food this week?” or “set a 5k food budget”.",
    href: "/app/agent/",
    cta: "Open Agent",
  },
];

/** Start-here card on Home for a "Try Fivo" demo account. */
export function DemoGuide() {
  const { user } = useUser();
  if (!user?.is_demo) return null;

  return (
    <section data-testid="demo-guide" className="ui-panel mb-6 overflow-hidden">
      <div className="ui-panel-header">
        <div className="min-w-0">
          <h2 className="ui-panel-title">You&apos;re in the Fivo demo</h2>
          <p className="ui-meta mt-0.5">
            A sample week of spending and daily calls. It&apos;s yours for 24 hours, then it&apos;s
            wiped.
          </p>
        </div>
        <Link
          href="/signup?from=demo"
          data-testid="demo-guide-signup"
          className="ui-btn ui-btn-ghost ui-btn-sm shrink-0"
        >
          Create your account
        </Link>
      </div>
      <ol className="grid grid-cols-1 divide-y divide-outline-variant sm:grid-cols-2 sm:divide-y-0 xl:grid-cols-4 [&>li]:border-outline-variant sm:[&>li:nth-child(n+3)]:border-t xl:[&>li:nth-child(n+3)]:border-t-0 sm:[&>li:nth-child(even)]:border-l xl:[&>li:not(:first-child)]:border-l">
        {STEPS.map((step, i) => (
          <li key={step.href} className="flex flex-col gap-2 px-4 py-4">
            <p className="flex items-center gap-2 text-[14px] font-medium text-on-surface">
              <span className="material-symbols-outlined text-[18px] text-primary" aria-hidden>
                {step.icon}
              </span>
              {i + 1}. {step.title}
            </p>
            <p className="ui-meta flex-1">{step.body}</p>
            <Link
              href={step.href}
              className={`ui-btn ui-btn-sm w-fit ${i === 0 ? "ui-btn-primary" : "ui-btn-secondary"}`}
            >
              {step.cta}
            </Link>
          </li>
        ))}
      </ol>
    </section>
  );
}
