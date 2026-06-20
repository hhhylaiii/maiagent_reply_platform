"use client";

import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";

import { ChatPanel } from "@/components/ChatPanel";
import { clearToken, isAuthenticated } from "@/lib/auth/token";
import { onUnauthorized } from "@/lib/auth/events";

export default function ChatPage() {
  const router = useRouter();
  // Auth lives in localStorage, so the guard runs after mount. `ready` avoids
  // flashing the panel before the check completes.
  const [ready, setReady] = useState(false);

  useEffect(() => {
    if (!isAuthenticated()) {
      router.replace("/login");
      return;
    }
    setReady(true);
  }, [router]);

  // A 401 mid-session (expired/revoked token) clears the token from the API
  // client; route back to login instead of leaving a broken authed screen.
  useEffect(() => onUnauthorized(() => router.replace("/login")), [router]);

  function handleLogout() {
    clearToken();
    router.replace("/login");
  }

  if (!ready) {
    return (
      <main className="flex min-h-screen items-center justify-center">
        <p className="text-neutral-500">Loading…</p>
      </main>
    );
  }

  return <ChatPanel onLogout={handleLogout} />;
}
