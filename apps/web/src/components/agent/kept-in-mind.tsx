"use client";

/**
 * What the agent keeps in mind in this chat (D4): corrections, amounts set
 * aside, rules for its answers. Shown under the chat header once there is
 * one; the user can open the list and remove any note. Hidden when empty.
 */
import { useState } from "react";

import type { AgentFact } from "@fivo/api";
import { useAgentStore } from "@fivo/store";

const KIND_LABEL: Record<AgentFact["kind"], string> = {
  correction: "Correction",
  plan: "Plan",
  rule: "Rule",
};

export function KeptInMind() {
  const facts = useAgentStore((s) => s.facts);
  const forgetFact = useAgentStore((s) => s.forgetFact);
  const [open, setOpen] = useState(false);

  if (facts.length === 0) return null;

  return (
    <div className="shrink-0 border-b border-outline-variant bg-surface-container-low">
      <div className="mx-auto w-full max-w-3xl px-6">
        <button
          type="button"
          onClick={() => setOpen((v) => !v)}
          aria-expanded={open}
          aria-controls="kept-in-mind-list"
          className="flex w-full items-center gap-2 py-2 text-left text-[13px] text-on-surface-variant hover:text-on-surface"
        >
          <span className="material-symbols-outlined text-[16px]" aria-hidden>
            fact_check
          </span>
          <span className="font-medium text-on-surface">Kept in mind</span>
          <span className="ui-num">{facts.length}</span>
          <span className="material-symbols-outlined ml-auto text-[18px]" aria-hidden>
            {open ? "expand_less" : "expand_more"}
          </span>
        </button>

        {open && (
          <ul id="kept-in-mind-list" className="flex flex-col gap-1 pb-3">
            {facts.map((f) => (
              <li
                key={f.id}
                className="flex items-start gap-3 rounded-lg bg-surface-container px-3 py-2"
              >
                <div className="min-w-0 flex-1">
                  <p className="text-[13.5px] text-on-surface">{f.text}</p>
                  <p className="ui-meta text-[12px]">
                    {KIND_LABEL[f.kind]}, {f.every_chat ? "every chat" : "this chat"}
                  </p>
                </div>
                <button
                  type="button"
                  onClick={() => void forgetFact(f.id)}
                  className="ui-btn ui-btn-ghost w-8 shrink-0 px-0"
                  aria-label={`Remove note: ${f.text}`}
                  title="Remove note"
                >
                  <span className="material-symbols-outlined text-[18px]" aria-hidden>
                    close
                  </span>
                </button>
              </li>
            ))}
            <li className="ui-meta px-1 pt-1 text-[12px]">
              Fivo uses these in every reply in this chat. Remove one to stop it.
            </li>
          </ul>
        )}
      </div>
    </div>
  );
}
