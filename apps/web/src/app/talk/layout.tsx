import type { Metadata } from "next";

// Standalone so it can be saved to a phone's home screen as a one-tap
// "call Fivo" shortcut — no app chrome, no phone number needed.
export const metadata: Metadata = {
  title: "Talk to Fivo",
  description: "Log today's spends by talking to Fivo.",
  appleWebApp: { capable: true, title: "Fivo", statusBarStyle: "default" },
};

export default function TalkLayout({ children }: { children: React.ReactNode }) {
  return children;
}
