"use client";
import React, { useEffect, useState } from "react";
import { Sidebar } from "./Sidebar";
import { Topbar } from "./Topbar";
import { VoiceAssistant } from "./VoiceAssistant";
import { WelcomeGate } from "./WelcomeGate";
import { getStoredSession, OrbitSession } from "@/lib/api";

export function AppShell({ children }: { children: React.ReactNode }) {
  const [mobileOpen, setMobileOpen] = useState(false);
  const [session, setSession] = useState<OrbitSession | null>(null);
  const [ready, setReady] = useState(false);

  useEffect(() => {
    const sync = () => {
      setSession(getStoredSession());
      setReady(true);
    };
    sync();
    window.addEventListener("orbit:auth-changed", sync);
    return () => window.removeEventListener("orbit:auth-changed", sync);
  }, []);

  if (!ready) {
    return (
      <div className="min-h-screen flex items-center justify-center text-xs text-cyan-300">
        Initializing ORBIT systems...
      </div>
    );
  }

  if (!session) {
    return <WelcomeGate onAuthenticated={() => setSession(getStoredSession())} />;
  }

  return (
    <div className="min-h-screen flex text-slate-100">
      <div className="hidden md:block">
        <Sidebar role={session.role} displayName={session.display_name} />
      </div>
      {mobileOpen && (
        <div className="fixed inset-0 z-40 md:hidden flex">
          <Sidebar
            role={session.role}
            displayName={session.display_name}
            onNavigate={() => setMobileOpen(false)}
          />
          <div className="flex-1 bg-black/70" onClick={() => setMobileOpen(false)} />
        </div>
      )}
      <div className="flex-1 min-w-0 flex flex-col">
        <Topbar onToggleMobileNav={() => setMobileOpen((v) => !v)} />
        <main className="flex-1 p-4 md:p-5 max-w-[1440px] w-full mx-auto">{children}</main>
      </div>
      {(session.role === "admin" || session.role === "user") && <VoiceAssistant />}
    </div>
  );
}
