import { AppShell } from "@/components/app-shell";
import { AuthGuard } from "@/components/auth-guard";
import { UserProvider } from "@/components/user-provider";
import { VoiceProvider } from "@/components/voice-provider";

export default function DashboardLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  return (
    <AuthGuard>
      <UserProvider>
        <VoiceProvider>
          <AppShell>{children}</AppShell>
        </VoiceProvider>
      </UserProvider>
    </AuthGuard>
  );
}
