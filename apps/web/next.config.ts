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

export default nextConfig;
