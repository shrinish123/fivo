import type { Metadata } from "next";
import {
  Archivo,
  DM_Sans,
  DM_Serif_Display,
  Fraunces,
  IBM_Plex_Mono,
  Inter,
  Inter_Tight,
  Manrope,
  Outfit,
  Plus_Jakarta_Sans,
} from "next/font/google";
import "./globals.css";
import "./themes.css";

import { ThemeProvider } from "@/components/theme-provider";
import { DEFAULT_LOOK } from "@/lib/looks";
import { themeBootstrap } from "@/lib/theme-bootstrap";

// Manrope is the landing page's face and Classic's. Inter Tight is the
// default theme's (Ember). Both are preloaded; every other theme's faces
// are declared but fetched only when that theme is on, so picking a theme
// costs nobody else a download.
const manrope = Manrope({
  variable: "--font-manrope",
  subsets: ["latin"],
  weight: ["300", "400", "500", "600", "700", "800"],
});
const interTight = Inter_Tight({ variable: "--font-intertight", subsets: ["latin"] });

// next/font needs literal options on every call, so they repeat.
const jakarta = Plus_Jakarta_Sans({ variable: "--font-jakarta", subsets: ["latin"], preload: false });
const fraunces = Fraunces({ variable: "--font-fraunces", subsets: ["latin"], axes: ["opsz"], preload: false });
const plexMono = IBM_Plex_Mono({ variable: "--font-plexmono", subsets: ["latin"], weight: ["400", "500"], preload: false });
const dmSans = DM_Sans({ variable: "--font-dmsans", subsets: ["latin"], preload: false });
const archivo = Archivo({ variable: "--font-archivo", subsets: ["latin"], axes: ["wdth"], preload: false });
const inter = Inter({ variable: "--font-inter", subsets: ["latin"], preload: false });
const dmSerif = DM_Serif_Display({ variable: "--font-dmserif", subsets: ["latin"], weight: "400", preload: false });
const outfit = Outfit({ variable: "--font-outfit", subsets: ["latin"], preload: false });
const themeFonts = [interTight, jakarta, fraunces, plexMono, dmSans, archivo, inter, dmSerif, outfit]
  .map((f) => f.variable)
  .join(" ");

export const metadata: Metadata = {
  title: "Fivo — Voice-First Finance",
  description: "Your AI-powered financial command center",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html
      lang="en"
      // The theme bootstrap swaps the class before React hydrates;
      // without this React reports the <html> class as a mismatch.
      suppressHydrationWarning
      // `dark` is the SSR-rendered default so first paint is consistent.
      // The bootstrap script below flips to `.light` immediately if the
      // user has previously chosen it (or "system" prefers light).
      className={`${manrope.variable} ${themeFonts} dark h-full antialiased`}
      // The default theme, so first paint has it; the bootstrap script
      // swaps in the saved one.
      data-look={DEFAULT_LOOK}
    >
      <head>
        {/* Sets the theme class before paint to dodge a flash of wrong colors. */}
        <script dangerouslySetInnerHTML={{ __html: themeBootstrap }} />
        {/* Material Symbols is imported in globals.css (base layer). */}
      </head>
      <body
        // Browser extensions (e.g. ColorZilla) add attributes to <body>
        // before hydration; don't report those as app mismatches.
        suppressHydrationWarning
        className="min-h-full bg-background text-on-surface font-body"
      >
        <ThemeProvider>
          {children}
        </ThemeProvider>
      </body>
    </html>
  );
}
