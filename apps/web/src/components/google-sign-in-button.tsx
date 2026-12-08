"use client";

import { ApiError, googleSignin } from "@fivo/api";
import Script from "next/script";
import { useEffect, useRef, useState } from "react";

import { clearAccountState } from "@/lib/account-state";

declare global {
  interface Window {
    google?: {
      accounts: {
        id: {
          initialize: (config: {
            client_id: string;
            callback: (response: { credential: string }) => void;
          }) => void;
          renderButton: (
            el: HTMLElement,
            options: {
              theme?: "outline" | "filled_blue" | "filled_black";
              size?: "large" | "medium" | "small";
              type?: "standard" | "icon";
              text?: "signin_with" | "signup_with" | "continue_with";
              shape?: "rectangular" | "pill";
              width?: number;
              logo_alignment?: "left" | "center";
            },
          ) => void;
        };
      };
    };
  }
}

interface Props {
  onSuccess?: () => void;
  /** Visible label on the custom button. */
  label?: string;
}

/**
 * Google-branded sign-in that visually matches our auth shell.
 *
 * Implementation: Google's identity SDK only allows OAuth from buttons it
 * controls (theirs gets the secure popup permission), so we render their
 * official button INVISIBLE but full-size in the container, and draw our
 * custom visual on top with `pointer-events: none`. The user's click
 * passes through to Google's hidden button. This is the standard pattern
 * for skinning GIS buttons without losing the secure auth flow.
 */
export function GoogleSignInButton({
  onSuccess,
  label = "Continue with Google",
}: Props) {
  const hiddenRef = useRef<HTMLDivElement | null>(null);
  const wrapperRef = useRef<HTMLDivElement | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loaded, setLoaded] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const clientId =
    typeof process !== "undefined"
      ? process.env.NEXT_PUBLIC_GOOGLE_CLIENT_ID
      : undefined;

  useEffect(() => {
    if (!loaded || !clientId || !hiddenRef.current || !window.google) return;
    window.google.accounts.id.initialize({
      client_id: clientId,
      callback: async ({ credential }) => {
        setError(null);
        setSubmitting(true);
        try {
          await googleSignin(credential);
          clearAccountState();
          onSuccess?.();
        } catch (err) {
          setError(
            err instanceof ApiError ? err.message : "Google sign-in failed",
          );
        } finally {
          setSubmitting(false);
        }
      },
    });
    // Render Google's button at the size of our wrapper so its hit area
    // matches our visual exactly.
    const width = wrapperRef.current?.offsetWidth ?? 320;
    window.google.accounts.id.renderButton(hiddenRef.current, {
      theme: "outline",
      size: "large",
      type: "standard",
      text: "continue_with",
      shape: "rectangular",
      width,
      logo_alignment: "left",
    });
  }, [loaded, clientId, onSuccess]);

  if (!clientId) return null;

  return (
    <div data-testid="google-signin" className="w-full">
      <Script
        src="https://accounts.google.com/gsi/client"
        strategy="afterInteractive"
        onLoad={() => setLoaded(true)}
      />

      <div ref={wrapperRef} className="relative w-full">
        {/* Custom visual — `pointer-events-none` so clicks pass through to
            the hidden Google button positioned below. */}
        <div
          aria-hidden
          className="pointer-events-none absolute inset-0 z-10 flex items-center justify-center gap-3 bg-surface-container-low border border-outline-variant rounded-2xl text-on-surface font-headline font-semibold transition-all"
        >
          <GoogleLogo />
          <span className="text-sm">
            {submitting ? "Just a moment…" : label}
          </span>
        </div>

        {/* Google's real button — invisible but interactive. We force the
            iframe to stretch the full wrapper so the entire visual area
            captures the click. */}
        <div
          ref={hiddenRef}
          data-testid="google-signin-hidden"
          className="opacity-0 [&>div]:!w-full [&_iframe]:!w-full"
          style={{ minHeight: 48 }}
        />
      </div>

      {error && (
        <p
          data-testid="google-signin-error"
          className="mt-2 text-xs text-error text-center"
        >
          {error}
        </p>
      )}
    </div>
  );
}

function GoogleLogo() {
  // Official multi-color "G" mark.
  return (
    <svg
      width="18"
      height="18"
      viewBox="0 0 18 18"
      xmlns="http://www.w3.org/2000/svg"
      aria-hidden="true"
    >
      <path
        d="M17.64 9.2045c0-.6381-.0573-1.2518-.1636-1.8409H9v3.4814h4.8436c-.2086 1.125-.8427 2.0782-1.7964 2.7164v2.2581h2.9087c1.7018-1.5668 2.6841-3.874 2.6841-6.615z"
        fill="#4285F4"
      />
      <path
        d="M9 18c2.43 0 4.4673-.806 5.9564-2.1805l-2.9087-2.2581c-.806.54-1.8368.8595-3.0477.8595-2.344 0-4.3282-1.5832-5.0364-3.7104H.957v2.3318C2.4382 15.9831 5.4818 18 9 18z"
        fill="#34A853"
      />
      <path
        d="M3.9636 10.71c-.18-.54-.2823-1.1168-.2823-1.71s.1023-1.17.2823-1.71V4.9582H.957C.3477 6.1732 0 7.5477 0 9c0 1.4523.3477 2.8268.957 4.0418L3.9636 10.71z"
        fill="#FBBC05"
      />
      <path
        d="M9 3.5795c1.3214 0 2.5077.4541 3.4405 1.346l2.5813-2.5814C13.4632.8918 11.4259 0 9 0 5.4818 0 2.4382 2.0168.957 4.9582L3.9636 7.29C4.6718 5.1627 6.656 3.5795 9 3.5795z"
        fill="#EA4335"
      />
    </svg>
  );
}
