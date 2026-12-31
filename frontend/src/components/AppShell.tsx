"use client";
import React, { useEffect, useState } from "react";
import dynamic from "next/dynamic";
import { Sidebar } from "./Sidebar";
import { Topbar } from "./Topbar";
import { WelcomeGate } from "./WelcomeGate";
import { api, clearStoredSession, getStoredSession, OrbitSession } from "@/lib/api";

const VoiceAssistant = dynamic(() => import("./VoiceAssistant").then((m) => m.VoiceAssistant), {
  ssr: false,
});

export function AppShell({ children }: { children: React.ReactNode }) {
  const [mobileOpen, setMobileOpen] = useState(false);
  const [session, setSession] = useState<OrbitSession | null>(null);
  const [ready, setReady] = useState(false);

  useEffect(() => {
    let active = true;
    const sync = async () => {
      const local = getStoredSession();
      if (!local) {
        if (active) {
          setSession(null);
          setReady(true);
        }
        return;
      }
      if (active) {
        setSession(local);
        setReady(true);
      }
      try {
        const me = await api.authMe();
        if (!active) return;
        if (!me?.authenticated) {
          clearStoredSession();
          setSession(null);
          return;
        }
        const verifiedRole = (me.role as "admin" | "user" | "guest") || local.role;
        const verifiedAi = Boolean(me.ai_access);
        const verifiedSub = me.subscription_status || (verifiedRole === "admin" ? "active" : "inactive");
        if (
          verifiedRole !== local.role ||
          verifiedAi !== Boolean(local.ai_access) ||
          verifiedSub !== local.subscription_status
        ) {
          localStorage.setItem("orbit_role", verifiedRole);
          localStorage.setItem("orbit_ai_access", String(verifiedAi));
          localStorage.setItem("orbit_sub_status", verifiedSub);
          setSession({
            ...local,
            role: verifiedRole,
            display_name: me.display_name || local.display_name,
            ai_access: verifiedAi,
            subscription_status: verifiedSub,
          });
        }
      } catch {
        /* keep local session if backend is temporarily unreachable */
      }
    };
    void sync();
    const onAuthChanged = () => {
      void sync();
    };
    window.addEventListener("orbit:auth-changed", onAuthChanged);
    return () => {
      active = false;
      window.removeEventListener("orbit:auth-changed", onAuthChanged);
    };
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

  const hasOrbitAccess =
    session.role === "admin" ||
    (session.role === "user" && Boolean(session.ai_access) && (session.subscription_status === "active" || session.subscription_status === "cancelled"));

  return (
    <div className="min-h-screen flex text-slate-100">
      <div className="hidden md:block">
        <Sidebar role={session.role} displayName={session.display_name} hasOrbitAccess={hasOrbitAccess} />
      </div>
      {mobileOpen && (
        <div className="fixed inset-0 z-40 md:hidden flex">
          <Sidebar
            role={session.role}
            displayName={session.display_name}
            hasOrbitAccess={hasOrbitAccess}
            onNavigate={() => setMobileOpen(false)}
          />
          <div className="flex-1 bg-black/70" onClick={() => setMobileOpen(false)} />
        </div>
      )}
      <div className="flex-1 min-w-0 flex flex-col">
        <Topbar onToggleMobileNav={() => setMobileOpen((v) => !v)} hasOrbitAccess={hasOrbitAccess} displayName={session.display_name} />
        <main className="flex-1 p-4 md:p-5 max-w-[1440px] w-full mx-auto">{children}</main>
      </div>
      {hasOrbitAccess && <VoiceAssistant />}
    </div>
  );
}
