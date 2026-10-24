/**
 * Fivo logo: ink tile with five bars (the centre one emerald) plus the
 * lowercase wordmark. Shared by the app shell, auth screens and legal
 * pages so the brand reads the same everywhere; the landing page has
 * its own copy styled with its scoped tokens.
 */
export function BrandMark({
  size = 28,
  wordmark = true,
  className = "",
}: {
  size?: number;
  wordmark?: boolean;
  className?: string;
}) {
  return (
    <span className={`inline-flex items-center gap-2.5 ${className}`}>
      <svg viewBox="0 0 32 32" width={size} height={size} aria-hidden>
        <rect
          x="0.5"
          y="0.5"
          width="31"
          height="31"
          rx="7"
          fill="#121212"
          className="stroke-outline-variant"
        />
        <rect x="5.75" y="11.3" width="3" height="9.4" rx="1.5" fill="#E4F4EC" />
        <rect x="10.13" y="8.8" width="3" height="14.4" rx="1.5" fill="#E4F4EC" />
        <rect x="14.5" y="6" width="3" height="20" rx="1.5" fill="#0E9F6E" />
        <rect x="18.88" y="8.2" width="3" height="15.6" rx="1.5" fill="#E4F4EC" />
        <rect x="23.25" y="10.4" width="3" height="11.25" rx="1.5" fill="#E4F4EC" />
      </svg>
      {wordmark && (
        <span
          className="font-headline font-semibold tracking-[-0.04em] text-on-surface"
          style={{ fontSize: Math.round(size * 0.8) }}
        >
          fivo
        </span>
      )}
    </span>
  );
}
