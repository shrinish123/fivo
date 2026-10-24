"use client";

import { ApiError, listSharing, setSharing, type LenderLink } from "@fivo/api";
import { useEffect, useState } from "react";

/**
 * Lenders that asked to see — or see — this borrower's weekly totals.
 * Sharing is the borrower's choice: accept, decline, or stop any time.
 * Renders nothing when no lender has asked.
 */
export function SharingSection() {
  const [links, setLinks] = useState<LenderLink[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);

  useEffect(() => {
    listSharing()
      .then(setLinks)
      .catch(() => setLinks([]));
  }, []);

  if (!links || links.length === 0) return null;

  async function choose(link: LenderLink, share: boolean) {
    setBusy(link.id);
    setError(null);
    try {
      setLinks(await setSharing(link.id, share));
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Couldn't update sharing");
    } finally {
      setBusy(null);
    }
  }

  return (
    <section data-testid="settings-sharing" className="ui-panel">
      <div className="ui-panel-header">
        <div className="min-w-0">
          <h2 className="ui-panel-title">Sharing with lenders</h2>
          <p className="ui-meta mt-0.5">
            Your lender sees weekly money in and out, check-in days, your EMIs and what you said
            about them on calls — never what you bought. Stop any time.
          </p>
        </div>
      </div>
      <ul className="ui-list">
        {links.map((link) => (
          <li key={link.id} data-testid="sharing-row" className="ui-row flex-wrap">
            <div className="min-w-0 flex-1">
              <p className="text-[14px] font-medium text-on-surface">{link.lender}</p>
              <p className="ui-meta">
                {link.branch ? `${link.branch} · ` : ""}
                {link.status === "invited"
                  ? "Asked to see your weekly totals"
                  : link.status === "active"
                    ? "Sharing weekly totals"
                    : "Not sharing"}
              </p>
            </div>
            <div className="flex gap-1.5">
              {link.status !== "active" ? (
                <button
                  type="button"
                  disabled={busy === link.id}
                  onClick={() => choose(link, true)}
                  data-testid="sharing-accept"
                  className="ui-btn ui-btn-primary ui-btn-sm"
                >
                  {link.status === "invited" ? "Share" : "Share again"}
                </button>
              ) : (
                <button
                  type="button"
                  disabled={busy === link.id}
                  onClick={() => choose(link, false)}
                  data-testid="sharing-stop"
                  className="ui-btn ui-btn-secondary ui-btn-sm"
                >
                  Stop sharing
                </button>
              )}
              {link.status === "invited" && (
                <button
                  type="button"
                  disabled={busy === link.id}
                  onClick={() => choose(link, false)}
                  className="ui-btn ui-btn-ghost ui-btn-sm"
                >
                  No thanks
                </button>
              )}
            </div>
          </li>
        ))}
      </ul>
      {error && <p className="px-4 pb-3 text-[13px] text-error">{error}</p>}
    </section>
  );
}
