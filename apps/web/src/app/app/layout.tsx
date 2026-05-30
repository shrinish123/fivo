import { AuthGuard } from "@/components/auth-guard";
import { SideNav } from "@/components/side-nav";
import { TopNav } from "@/components/top-nav";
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
          <div className="min-h-screen bg-surface-container-lowest">
            <SideNav />
            <TopNav />
            <main className="ml-64 mt-20 p-10 min-h-screen">{children}</main>
          </div>
        </VoiceProvider>
      </UserProvider>
    </AuthGuard>
  );
}
