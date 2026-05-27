import type { Metadata } from "next";
import { Plus_Jakarta_Sans, Inter } from "next/font/google";
import "./globals.css";

import { ThemeProvider } from "@/components/theme-provider";

/* Inlined as a blocking <script> below — picks the right theme class on
 * <html> BEFORE React mounts to avoid a dark→light flash on first paint
 * (and vice versa). Kept tiny on purpose. */
const themeBootstrap = `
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

const plusJakarta = Plus_Jakarta_Sans({
  variable: "--font-headline",
  subsets: ["latin"],
  weight: ["400", "500", "600", "700", "800"],
});

const inter = Inter({
  variable: "--font-body",
  subsets: ["latin"],
  weight: ["400", "500", "600"],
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
      // `dark` is the SSR-rendered default so first paint is consistent.
      // The bootstrap script below flips to `.light` immediately if the
      // user has previously chosen it (or "system" prefers light).
      className={`${plusJakarta.variable} ${inter.variable} dark h-full antialiased`}
    >
      <head>
        {/* Sets the theme class before paint to dodge a flash of wrong colors. */}
        <script dangerouslySetInnerHTML={{ __html: themeBootstrap }} />
        <link
          href="https://fonts.googleapis.com/css2?family=Material+Symbols+Outlined:wght,FILL@100..700,0..1&display=swap"
          rel="stylesheet"
        />
      </head>
      <body className="min-h-full bg-background text-on-surface font-body">
        <ThemeProvider>{children}</ThemeProvider>
      </body>
    </html>
  );
}
