"use client";
import React, { useEffect, useState } from "react";
import { CheckCircle2, Lock, RefreshCw, Sparkles, XCircle } from "lucide-react";
import { api } from "@/lib/api";

export default function SubscriptionPage() {
  const [sub, setSub] = useState<any>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const load = async () => {
    try {
      const data = await api.getSubscription();
      setSub(data);
      if (typeof window !== "undefined") {
        localStorage.setItem("orbit_ai_access", String(Boolean(data?.ai_access)));
        localStorage.setItem("orbit_sub_status", data?.status || "inactive");
        window.dispatchEvent(new Event("orbit:auth-changed"));
      }
    } catch (e: any) {
      setError(e?.message || "Could not load subscription status.");
    }
  };

  useEffect(() => {
    if (typeof window !== "undefined") {
      const sid = new URLSearchParams(window.location.search).get("session_id");
      if (sid) {
        setBusy(true);
        api
          .verifySubscriptionCheckout(sid)
          .then((data) => {
            setSub(data);
            localStorage.setItem("orbit_ai_access", String(Boolean(data?.ai_access)));
            localStorage.setItem("orbit_sub_status", data?.status || "active");
            window.dispatchEvent(new Event("orbit:auth-changed"));
          })
          .catch((e: any) => setError(e?.message || "Could not verify payment session."))
          .finally(() => setBusy(false));
        return;
      }
    }
    void load();
  }, []);

  const act = async (fn: () => Promise<any>) => {
    setBusy(true);
    setError("");
    try {
      const data = await fn();
      setSub(data);
      if (typeof window !== "undefined") {
        localStorage.setItem("orbit_ai_access", String(Boolean(data?.ai_access)));
        localStorage.setItem("orbit_sub_status", data?.status || "inactive");
        window.dispatchEvent(new Event("orbit:auth-changed"));
      }
    } catch (e: any) {
      setError(e?.message || "Subscription action failed.");
    } finally {
      setBusy(false);
    }
  };

  const startCheckout = async () => {
    setBusy(true);
    setError("");
    try {
      const origin = typeof window !== "undefined" ? window.location.origin : "http://localhost:3000";
      const res = await api.createSubscriptionCheckout(
        `${origin}/subscription?session_id={CHECKOUT_SESSION_ID}`,
        `${origin}/subscription`
      );
      if (res?.checkout_url) {
        window.location.href = res.checkout_url;
      } else {
        setError("Checkout URL was not returned by payment provider.");
      }
    } catch (e: any) {
      setError(e?.message || "Could not start payment checkout.");
    } finally {
      setBusy(false);
    }
  };

  if (!sub && !error) return <div className="text-xs text-slate-400">Loading subscription details...</div>;

  return (
    <div className="max-w-2xl space-y-5">
      <div className="flex items-center gap-2.5">
        <Sparkles className="w-5 h-5 text-cyan-400" />
        <h1 className="text-lg font-semibold text-white">Unlock Orbit AI &amp; My Subscription</h1>
      </div>

      {error && <div className="rounded bg-rose-950/60 border border-rose-500/40 px-3 py-2 text-xs text-rose-200">{error}</div>}

      {sub && (
        <div className="rounded-xl bg-[#1a1e24] border border-cyan-500/25 p-5 space-y-4">
          <div className="flex items-center justify-between flex-wrap gap-2">
            <div>
              <div className="text-sm font-semibold text-white">
                {sub.is_admin ? "Administrator Unlimited Access" : "ORBIT AI Monthly Plan"}
              </div>
              <div className="text-xs text-slate-400 mt-0.5">
                {sub.is_admin
                  ? "Administrators have unrestricted free access to all ORBIT AI features."
                  : `Monthly billing only — $${Number(sub.monthly_price_usd || 4.99).toFixed(2)}/month. No free trial.`}
              </div>
            </div>
            <span
              className={`px-2.5 py-1 rounded-full text-xs font-medium flex items-center gap-1 ${
                sub.ai_access ? "bg-emerald-500/20 text-emerald-300" : "bg-amber-500/20 text-amber-300"
              }`}
            >
              {sub.ai_access ? <CheckCircle2 className="w-3.5 h-3.5" /> : <Lock className="w-3.5 h-3.5" />}
              {sub.ai_access ? `AI Unlocked (${sub.status})` : `Locked (${sub.status})`}
            </span>
          </div>

          {!sub.is_admin && sub.expires_at && (
            <div className="text-xs text-slate-300">
              {sub.status === "cancelled" ? "Access active until: " : "Next billing / expiration: "}
              <span className="text-cyan-300 font-medium">{new Date(sub.expires_at).toLocaleString()}</span>
            </div>
          )}

          <div className="border-t border-slate-800 pt-3 space-y-1.5 text-xs text-slate-300">
            <div className="font-medium text-white">Included with ORBIT AI:</div>
            <ul className="list-disc list-inside space-y-1 text-slate-400">
              <li>ORBIT Hands-Free Voice Assistant &amp; Conversational AI</li>
              <li>Automatic Franchise Detection &amp; Bulk Movie Additions</li>
              <li>Personalized Internet-Grounded AI Recommendations</li>
              <li>Online Fact Verification &amp; Cast/Season Q&amp;A</li>
            </ul>
            <p className="text-[11px] text-slate-400 pt-2">
              Manual library management (adding, editing, deleting, episode tracking, rewatches, and PDF/Excel exports) is always free without a subscription.
            </p>
          </div>

          {!sub.is_admin && (
            <div className="flex flex-wrap gap-2 pt-2">
              {(!sub.ai_access || sub.status !== "active") && (
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => void (sub.payment_configured ? startCheckout() : act(api.subscribeMonthly))}
                  className="px-4 py-2 rounded-lg bg-cyan-600 hover:bg-cyan-500 text-xs font-semibold text-white disabled:opacity-50"
                >
                  Subscribe Monthly (${Number(sub.monthly_price_usd || 4.99).toFixed(2)}/mo)
                </button>
              )}
              {sub.status === "active" && (
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => act(api.cancelSubscription)}
                  className="px-4 py-2 rounded-lg bg-slate-800 hover:bg-slate-700 text-xs text-slate-200 flex items-center gap-1.5 disabled:opacity-50"
                >
                  <XCircle className="w-3.5 h-3.5" />
                  Cancel Renewal
                </button>
              )}
              <button
                type="button"
                disabled={busy}
                onClick={() => act(api.restoreSubscription)}
                className="px-4 py-2 rounded-lg border border-slate-700 hover:border-cyan-500/40 text-xs text-slate-300 flex items-center gap-1.5 disabled:opacity-50"
              >
                <RefreshCw className="w-3.5 h-3.5" />
                Restore Purchases
              </button>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
