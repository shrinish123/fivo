import { withSentryConfig } from "@sentry/nextjs";
import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  // Pure client-side SPA — no server components do data fetching, no API
  // routes, no middleware. Static export gives us HTML/JS/CSS in `out/`
  // which any CDN (Netlify) can host. Avoids the Netlify Next.js plugin
  // and its associated complexity.
  output: "export",
  // `next/image` would need a custom loader under static export. We don't
  // use it anywhere, but flipping this on is harmless and future-proofs.
  images: { unoptimized: true },
  // Trailing slashes keep URLs consistent with static-hosted setups.
  trailingSlash: true,
};

// Wrap with Sentry. The plugin reads SENTRY_AUTH_TOKEN at build time,
// uploads source maps for the deployed assets, and creates / finalizes
// a release. When the token is missing (local dev) it logs a warning
// and skips upload — the build still succeeds. CI (deploy-web.yml) is
// the only place that sets the token.
//
// `silent` keeps the wrapper from logging on every build; we'd rather
// see real errors than "Created release v1.2.3" each time.
// `widenClientFileUpload` lets the plugin handle our static-export
// asset layout (out/_next/static/chunks/**) which differs from the
// SSR default.
export default withSentryConfig(nextConfig, {
  org: "fivo",
  project: "javascript-nextjs",
  authToken: process.env.SENTRY_AUTH_TOKEN,
  silent: true,
  widenClientFileUpload: true,
  // We don't ship source maps to clients (Sentry symbolicates server-
  // side via the uploaded ones), so leave them deleted after upload.
  sourcemaps: {
    deleteSourcemapsAfterUpload: true,
  },
  // Static export has no Next runtime — no server tunnels to monitor.
  disableLogger: true,
});
