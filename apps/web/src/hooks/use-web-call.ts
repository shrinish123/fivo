"use client";

import { ApiError, cancelWebCall, startWebCall, type CallKind } from "@fivo/api";
import {
  BolnaWebCall,
  type CallError,
  type CallState,
  type Session,
} from "@bolna/web-call";
import { useCallback, useEffect, useRef, useState } from "react";

/**
 * One in-browser call with the Fivo voice agent (Bolna Web Call SDK).
 *
 * The session comes from our backend (`startWebCall`), which also creates
 * the call row — so tools, webhooks and the Calls page see a web call
 * exactly like a phone call. `callId` is that row's id, set as soon as
 * the session is minted. `connected` turns true once the agent answers;
 * a call that ends before that is cancelled on the backend straight away.
 */
export function useWebCall() {
  const callRef = useRef<BolnaWebCall | null>(null);
  // Our backend's error for a failed mint; the SDK only reports a
  // generic mint_failed, so this carries the real message through.
  const mintError = useRef<string | null>(null);
  const [state, setState] = useState<CallState>("idle");
  const [callId, setCallId] = useState<string | null>(null);
  const [connected, setConnected] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [muted, setMutedState] = useState(false);
  const [level, setLevel] = useState(0);

  // Must run from a click handler: the SDK needs the user gesture for
  // mic permission and audio playback.
  const start = useCallback((kind: CallKind = "daily") => {
    callRef.current?.stop();
    mintError.current = null;
    setError(null);
    setCallId(null);
    setConnected(false);
    setMutedState(false);
    setLevel(0);

    let id: string | null = null;
    let answered = false;
    const call = new BolnaWebCall({
      getSession: async () => {
        try {
          const res = await startWebCall(kind);
          id = res.call.id;
          setCallId(id);
          return res.session as unknown as Session;
        } catch (e) {
          mintError.current = e instanceof ApiError ? e.message : null;
          throw e;
        }
      },
    });
    call.on("state-change", (next) => {
      setState(next);
      if (next === "ended" && !answered && id) void cancelWebCall(id).catch(() => {});
    });
    call.on("call-start", () => {
      answered = true;
      setConnected(true);
    });
    call.on("volume-level", setLevel);
    call.on("call-end", () => setLevel(0));
    call.on("error", (e) => setError(describeError(e, mintError.current)));
    callRef.current = call;
    // Failures also arrive on the "error" event above.
    call.start().catch(() => {});
  }, []);

  const stop = useCallback(() => {
    void callRef.current?.stop();
  }, []);

  const setMuted = useCallback((next: boolean) => {
    callRef.current?.setMuted(next);
    setMutedState(next);
  }, []);

  // Hang up if the component goes away mid-call.
  useEffect(() => () => void callRef.current?.stop(), []);

  return { state, callId, connected, error, muted, level, start, stop, setMuted };
}

function describeError(e: CallError, mintMessage: string | null): string {
  switch (e.code) {
    case "mint_failed":
      return mintMessage ?? "Couldn't start the call. Try again.";
    case "at_capacity":
      return e.scope === "not_enabled"
        ? "Web calls aren't enabled for this Fivo account yet."
        : "All lines are busy. Try again in a minute.";
    case "microphone_denied":
      return "Fivo needs your microphone. Allow it in your browser's site settings, then try again.";
    case "connect_failed":
      return "Couldn't connect. Check your internet and try again.";
    case "autoplay_blocked":
      return "Your browser blocked the audio. Tap to start again.";
    case "call_rejected":
      return "The call didn't go through. Try again.";
    default:
      return e.message;
  }
}
