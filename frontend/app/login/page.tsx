"use client";

import { useRouter } from "next/navigation";

import { LoginForm } from "@/components/LoginForm";

export default function LoginPage() {
  const router = useRouter();

  return (
    <main className="flex min-h-screen items-center justify-center p-4">
      <LoginForm onAuthenticated={() => router.replace("/chat")} />
    </main>
  );
}
