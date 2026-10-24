import type { Metadata } from "next";
import { Manrope } from "next/font/google";
import "./globals.css";

import { ThemeProvider } from "@/components/theme-provider";

/* Inlined as a blocking <script> below — picks the right theme class on
 * <html> BEFORE React mounts to avoid a dark→light flash on first paint
 * (and vice versa). Kept tiny on purpose.
 *
 * It also drops the comment (and the line breaks around it) that Netlify's
 * edge injects into <head> on the production domain: React can't hydrate
 * past that stray node, throws #418 and re-renders every page on the
 * client. Deploy permalinks don't get the comment, so only prod showed it. */
const themeBootstrap = `
(function(){try{
  var n=document.head.firstChild,next;
  while(n){next=n.nextSibling;
    if(n.nodeType===8||(n.nodeType===3&&!n.nodeValue.trim()))n.parentNode.removeChild(n);
    n=next;}
}catch(e){}})();
(function(){try{
  var k="fivo:theme";
  var pick=localStorage.getItem(k)||"dark";
  var resolved=pick;
  if(pick==="system"){
    resolved=window.matchMedia("(prefers-color-scheme: light)").matches?"light":"dark";
  }
  var r=document.documentElement;
  r.classList.remove("dark","light");
  r.classList.add(resolved);
}catch(e){}})();
`;

// One family for the whole product (landing + app). globals.css maps
// --font-headline / --font-body / --font-label onto --font-manrope.
const manrope = Manrope({
  variable: "--font-manrope",
  subsets: ["latin"],
  weight: ["300", "400", "500", "600", "700", "800"],
});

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
      className={`${manrope.variable} dark h-full antialiased`}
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
        <ThemeProvider>{children}</ThemeProvider>
      </body>
    </html>
  );
}
