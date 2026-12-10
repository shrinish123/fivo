"use client";

import Link from "next/link";

import { useUser } from "./user-provider";

const STEPS: Array<{ icon: string; label: string; title: string; href: string; primary?: boolean }> = [
  {
    icon: "call",
    label: "Start a call",
    title: "The call Fivo makes every evening, in your browser. Say “auto 80, chai 20”.",
    href: "/talk",
    primary: true,
  },
  {
    icon: "event_repeat",
    label: "Weekly review",
    title: "Fivo recaps your week, asks one question, and helps you set next week's goal.",
    href: "/talk?kind=review",
  },
  {
    icon: "history",
    label: "Past calls",
    title: "Three evening check-ins and last Sunday's review, with transcripts.",
    href: "/app/calls/",
  },
  {
    icon: "auto_awesome",
    label: "Ask the agent",
    title: "“How much did I spend on food this week?” or “set a 5k food budget”.",
    href: "/app/agent/",
  },
];

/** Start-here bar on Home for a "Try Fivo" demo account: one line, so the
 *  account's numbers stay the first thing on the page. */
export function DemoGuide() {
  const { user } = useUser();
  if (!user?.is_demo) return null;

  return (
    <section
      data-testid="demo-guide"
      aria-label="Fivo demo"
      className="ui-panel mb-6 flex flex-wrap items-center gap-x-4 gap-y-2 px-4 py-2.5"
    >
      <p className="min-w-0 text-[13px] text-on-surface-variant">
        <span className="font-medium text-on-surface">You&apos;re in the demo.</span> Wiped after 24
        hours.{" "}
        <Link
          href="/signup"
          data-testid="demo-guide-signup"
          className="font-medium text-on-surface underline underline-offset-2"
        >
          Create your account
        </Link>
      </p>
      <ul className="flex flex-wrap items-center gap-2 sm:ml-auto">
        {STEPS.map((step) => (
          <li key={step.href}>
            <Link
              href={step.href}
              title={step.title}
              className={`ui-btn ui-btn-sm ${step.primary ? "ui-btn-voice" : "ui-btn-secondary"}`}
            >
              <span className="material-symbols-outlined" aria-hidden>
                {step.icon}
              </span>
              {step.label}
            </Link>
          </li>
        ))}
      </ul>
    </section>
  );
}
