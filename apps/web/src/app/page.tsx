import Link from "next/link";

/**
 * Marketing landing page. Lives at /, the dashboard moved to /app.
 *
 * Constraints:
 * - Pure static (output: "export") — no client hooks beyond what Tailwind needs.
 * - Same dark theme as the app for visual continuity. No third-party scripts.
 * - Above-the-fold focuses on the one-line value prop + a single CTA. Below
 *   the fold backs that up with three concrete features + a privacy stance,
 *   because India users especially want to see "where does my data go" before
 *   they sign up.
 */
export const metadata = {
  title: "Fivo — Track expenses without typing",
  description:
    "Voice-first personal finance for India. Speak your expenses, set budgets, see insights — without ever opening a spreadsheet.",
};

export default function LandingPage() {
  return (
    <main className="min-h-screen overflow-x-hidden bg-background text-on-surface">
      <Header />
      <Hero />
      <FeatureGrid />
      <PrivacyStance />
      <CallToAction />
      <Footer />
    </main>
  );
}

function Header() {
  return (
    <header className="mx-auto flex max-w-6xl items-center justify-between px-6 py-6">
      <Link href="/" className="text-2xl font-headline font-extrabold text-primary tracking-tight">
        Fivo
      </Link>
      <nav className="flex items-center gap-6 text-sm font-medium text-on-surface-variant">
        <Link href="/login" className="hover:text-on-surface transition-colors">
          Sign in
        </Link>
        <Link
          href="/signup"
          className="rounded-full bg-primary px-5 py-2 text-on-primary font-bold hover:opacity-90 transition-opacity"
        >
          Get started
        </Link>
      </nav>
    </header>
  );
}

function Hero() {
  return (
    <section className="mx-auto max-w-6xl px-6 pt-12 pb-24 md:pt-20 md:pb-32">
      {/* Pre-headline pill — sets context before the big tagline lands. */}
      <p className="inline-flex items-center gap-2 rounded-full border border-outline-variant/40 bg-surface-container px-4 py-1.5 text-xs font-bold uppercase tracking-widest text-on-surface-variant">
        <span className="size-1.5 rounded-full bg-primary" />
        Voice-first personal finance
      </p>

      <h1 className="mt-8 font-headline text-5xl font-extrabold leading-[1.05] tracking-tight md:text-7xl">
        Track expenses
        <br />
        <span className="text-primary">without typing.</span>
      </h1>

      <p className="mt-6 max-w-2xl text-lg text-on-surface-variant md:text-xl">
        Hold the mic, say{" "}
        <span className="font-semibold text-on-surface">"200 on coffee"</span>,
        and Fivo logs it. Budgets, analytics, and an AI assistant come built-in.
        No spreadsheets, no apps where you tap fifteen times to add one
        transaction.
      </p>

      <div className="mt-10 flex flex-wrap items-center gap-4">
        <Link
          href="/signup"
          className="rounded-full bg-primary px-8 py-3.5 text-base font-bold text-on-primary hover:opacity-90 transition-opacity"
        >
          Get on the closed beta
        </Link>
        <Link
          href="#features"
          className="px-4 py-3.5 text-sm font-bold uppercase tracking-widest text-on-surface-variant hover:text-on-surface transition-colors"
        >
          How it works ↓
        </Link>
      </div>

      {/* Voice bar mockup — drawn in pure CSS, no images. Doubles as a
          visual proof of the "voice-first" claim above. */}
      <div className="mt-20 rounded-3xl border border-outline-variant/30 bg-surface-container p-6 md:p-8">
        <p className="text-xs font-bold uppercase tracking-widest text-on-surface-variant">
          Voice command preview
        </p>
        <div className="mt-4 flex items-center gap-4">
          <div className="flex size-14 items-center justify-center rounded-full bg-primary/15">
            <span className="material-symbols-outlined text-primary text-3xl">
              mic
            </span>
          </div>
          <div className="flex-1">
            <p className="font-headline text-xl font-bold md:text-2xl">
              "Two hundred on coffee at Blue Tokai"
            </p>
            <div className="mt-3 flex items-center gap-2">
              <Bar />
              <Bar h={6} />
              <Bar h={10} />
              <Bar h={4} />
              <Bar h={8} />
              <Bar />
              <Bar h={5} />
            </div>
          </div>
        </div>
        <div className="mt-6 rounded-2xl bg-surface-container-low p-5">
          <div className="flex items-center justify-between">
            <p className="text-sm font-semibold text-on-surface-variant">
              Saved transaction
            </p>
            <p className="text-xs text-on-surface-variant">just now</p>
          </div>
          <div className="mt-3 flex items-center justify-between gap-4">
            <div>
              <p className="font-bold">Blue Tokai</p>
              <p className="text-xs text-on-surface-variant mt-0.5">
                Food & Drinks · Card
              </p>
            </div>
            <p className="font-headline text-2xl font-extrabold tabular-nums">
              −₹200
            </p>
          </div>
        </div>
      </div>
    </section>
  );
}

function Bar({ h = 3 }: { h?: number }) {
  return (
    <span
      className="w-1 rounded-full bg-primary/60"
      style={{ height: `${h * 4}px` }}
    />
  );
}

function FeatureGrid() {
  return (
    <section id="features" className="mx-auto max-w-6xl px-6 py-20 md:py-28">
      <h2 className="font-headline text-3xl font-extrabold tracking-tight md:text-5xl">
        Less friction, more clarity.
      </h2>
      <p className="mt-4 max-w-2xl text-on-surface-variant text-lg">
        Designed for the moment after you spend, not three days later when
        you're trying to remember what the receipt was for.
      </p>

      <div className="mt-12 grid gap-6 md:grid-cols-3">
        <Feature
          icon="mic"
          title="Voice, text, or photo"
          body="Speak the transaction. Type it. Snap a receipt. Fivo parses all three and pre-fills the merchant, amount, and date — review and save in two taps."
        />
        <Feature
          icon="trending_up"
          title="Budgets that warn you"
          body="Set a monthly cap per category. See real-time progress on every screen. Get pinged before you overshoot, not after."
        />
        <Feature
          icon="bubble_chart"
          title="Assistant on tap"
          body="Ask 'How much did I spend on coffee this month?' or 'Show last week's transport'. The AI hits your data, returns the answer inline — no menu diving."
        />
      </div>
    </section>
  );
}

function Feature({
  icon,
  title,
  body,
}: {
  icon: string;
  title: string;
  body: string;
}) {
  return (
    <div className="rounded-3xl border border-outline-variant/30 bg-surface-container p-7">
      <div className="flex size-12 items-center justify-center rounded-2xl bg-primary/15">
        <span className="material-symbols-outlined text-primary text-2xl">
          {icon}
        </span>
      </div>
      <h3 className="mt-5 font-headline text-xl font-bold">{title}</h3>
      <p className="mt-3 text-sm leading-relaxed text-on-surface-variant">
        {body}
      </p>
    </div>
  );
}

function PrivacyStance() {
  return (
    <section className="mx-auto max-w-6xl px-6 py-20 md:py-28">
      <div className="rounded-3xl bg-surface-container-low p-8 md:p-12">
        <p className="text-xs font-bold uppercase tracking-widest text-primary">
          Your money, your data
        </p>
        <h2 className="mt-4 font-headline text-3xl font-extrabold tracking-tight md:text-4xl">
          Built to respect the DPDPA.
        </h2>
        <div className="mt-8 grid gap-6 md:grid-cols-3">
          <Stat
            heading="Encrypted"
            body="Voice clips, receipt photos, and transactions are encrypted in transit (TLS) and at rest. Voice audio expires from object storage after 30 days."
          />
          <Stat
            heading="No third-party sharing"
            body="We don't sell, share, or syndicate your financial data. Aggregated, anonymous analytics only — and only for product improvement."
          />
          <Stat
            heading="Delete on request"
            body="One-click data deletion from Settings. We honor it within 7 days, including derived analytics and embedded vectors."
          />
        </div>
      </div>
    </section>
  );
}

function Stat({ heading, body }: { heading: string; body: string }) {
  return (
    <div>
      <h3 className="font-headline text-lg font-bold">{heading}</h3>
      <p className="mt-2 text-sm leading-relaxed text-on-surface-variant">
        {body}
      </p>
    </div>
  );
}

function CallToAction() {
  return (
    <section className="mx-auto max-w-3xl px-6 py-20 text-center md:py-32">
      <h2 className="font-headline text-4xl font-extrabold tracking-tight md:text-6xl">
        Stop typing your finances.
      </h2>
      <p className="mt-6 text-lg text-on-surface-variant">
        Closed beta is live on Android. iOS coming soon.
      </p>
      <Link
        href="/signup"
        className="mt-10 inline-block rounded-full bg-primary px-10 py-4 text-base font-bold text-on-primary hover:opacity-90 transition-opacity"
      >
        Join the beta
      </Link>
    </section>
  );
}

function Footer() {
  return (
    <footer className="mx-auto max-w-6xl border-t border-outline-variant/20 px-6 py-10">
      <div className="flex flex-wrap items-center justify-between gap-4 text-sm text-on-surface-variant">
        <p>© {new Date().getFullYear()} Fivo. All rights reserved.</p>
        <div className="flex items-center gap-6">
          <Link href="/privacy" className="hover:text-on-surface transition-colors">
            Privacy
          </Link>
          <Link href="/login" className="hover:text-on-surface transition-colors">
            Sign in
          </Link>
        </div>
      </div>
    </footer>
  );
}
