"use client";
import React, { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { KeyRound, Lock, MailCheck, Shield, Sparkles, UserCheck, UserPlus } from "lucide-react";
import { api, setStoredSession } from "@/lib/api";

function parseApiError(err: unknown, fallback: string): string {
  const raw = err instanceof Error ? err.message : String(err || fallback);
  const jsonStart = raw.indexOf("{");
  if (jsonStart !== -1) {
    try {
      const parsed = JSON.parse(raw.slice(jsonStart));
      if (parsed?.detail) return String(parsed.detail);
    } catch {
      /* ignore */
    }
  }
  return raw || fallback;
}

export function WelcomeGate({ onAuthenticated }: { onAuthenticated: () => void }) {
  const router = useRouter();
  const [mode, setMode] = useState<"login" | "register" | "otp" | "email_otp" | "email_otp_verify" | "forgot" | "guest">("login");
  const [adminConfigured, setAdminConfigured] = useState<boolean | null>(null);
  const [username, setUsername] = useState("");
  const [displayName, setDisplayName] = useState("Boss");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [otp, setOtp] = useState("");
  const [resendCooldown, setResendCooldown] = useState(0);
  const [resetToken, setResetToken] = useState("");
  const [guestName, setGuestName] = useState("");
  const [error, setError] = useState("");
  const [info, setInfo] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    api
      .authStatus()
      .then((s) => setAdminConfigured(Boolean(s.admin_configured)))
      .catch(() => setAdminConfigured(true));
    if (typeof window !== "undefined") {
      const rt = new URLSearchParams(window.location.search).get("reset_token");
      if (rt) {
        setResetToken(rt);
        setMode("forgot");
      }
    }
  }, []);

  useEffect(() => {
    if (resendCooldown <= 0) return;
    const t = window.setInterval(() => {
      setResendCooldown((prev) => (prev <= 1 ? 0 : prev - 1));
    }, 1000);
    return () => window.clearInterval(t);
  }, [resendCooldown]);

  const handleLoginSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    console.info("[ORBIT:AUTH] LOGIN_BUTTON_CLICKED");
    setError("");
    setInfo("");
    if (!username.trim()) {
      setError("Please enter your username or email.");
      return;
    }
    if (password.length < 6) {
      setError("Password must be at least 6 characters.");
      return;
    }
    setBusy(true);
    try {
      console.info("[ORBIT:AUTH] Request started: login/setup", { baseUrl: api.baseUrl, adminConfigured });
      const res = adminConfigured !== false
        ? await api.loginAdmin(username.trim(), password)
        : await api.setupAdmin(username.trim() || "admin", password, displayName.trim() || "Boss");
      console.info("[ORBIT:AUTH] Response received", { role: res.role, hasToken: Boolean(res.access_token) });
      if (!res?.access_token) {
        throw new Error("Invalid authentication response from server.");
      }
      setStoredSession({
        token: res.access_token,
        role: (res.role as "admin" | "user") || "user",
        display_name: res.display_name || username.trim() || "User",
        ai_access: Boolean(res.ai_access),
        subscription_status: res.subscription_status || (res.role === "admin" ? "active" : "inactive"),
      });
      console.info("[ORBIT:AUTH] Authentication succeeded");
      console.info("[ORBIT:AUTH] Navigation started -> /");
      onAuthenticated();
      router.push("/");
    } catch (err: any) {
      const msg = parseApiError(err, "Authentication failed.");
      console.warn("[ORBIT:AUTH] Authentication failed:", msg);
      setError(msg);
    } finally {
      setBusy(false);
    }
  };

  const handleSendOtp = async (e?: React.FormEvent) => {
    e?.preventDefault();
    console.info("[ORBIT:AUTH] REGISTER_BUTTON_CLICKED");
    setError("");
    setInfo("");
    if (username.trim().length < 3) {
      setError("Username must be at least 3 characters.");
      return;
    }
    if (!email.trim() || !email.includes("@")) {
      setError("Please enter a valid email address.");
      return;
    }
    if (password.length < 8) {
      setError("Password must be at least 8 characters.");
      return;
    }
    if (password !== confirmPassword) {
      setError("Passwords do not match.");
      return;
    }
    setBusy(true);
    try {
      console.info("[ORBIT:AUTH] Request started: register/send-otp", { baseUrl: api.baseUrl });
      const res = await api.sendRegistrationOtp({
        username: username.trim(),
        email: email.trim(),
        password,
        confirm_password: confirmPassword,
        display_name: displayName.trim() || username.trim(),
      });
      console.info("[ORBIT:AUTH] Response received: register/send-otp");
      setResendCooldown(res.resend_cooldown_seconds ?? 60);
      setInfo(res.message || `A 6-digit verification code has been sent to ${email}.`);
      setMode("otp");
    } catch (err: any) {
      const msg = parseApiError(err, "Failed to send verification code.");
      console.warn("[ORBIT:AUTH] Authentication failed (send-otp):", msg);
      setError(msg);
    } finally {
      setBusy(false);
    }
  };

  const handleVerifyOtp = async (e: React.FormEvent) => {
    e.preventDefault();
    console.info("[ORBIT:AUTH] REGISTER_BUTTON_CLICKED (verify OTP)");
    setError("");
    setInfo("");
    if (otp.trim().length !== 6) {
      setError("Please enter the 6-digit verification code.");
      return;
    }
    setBusy(true);
    try {
      console.info("[ORBIT:AUTH] Request started: register/verify-otp");
      const res = await api.verifyRegistrationOtp({ email: email.trim(), otp: otp.trim() });
      console.info("[ORBIT:AUTH] Response received: register/verify-otp", { hasToken: Boolean(res.access_token) });
      if (!res?.access_token) {
        throw new Error("Verification did not return a valid session token.");
      }
      setInfo(res.message || "Email verified successfully. Your Orbit account is ready.");
      setStoredSession({
        token: res.access_token,
        role: "user",
        display_name: res.display_name || username.trim(),
        ai_access: false,
        subscription_status: "inactive",
      });
      console.info("[ORBIT:AUTH] Authentication succeeded (register)");
      console.info("[ORBIT:AUTH] Navigation started -> /");
      onAuthenticated();
      router.push("/");
    } catch (err: any) {
      const msg = parseApiError(err, "Verification failed.");
      console.warn("[ORBIT:AUTH] Authentication failed (verify-otp):", msg);
      setError(msg);
    } finally {
      setBusy(false);
    }
  };

  const handleSendLoginOtp = async (e?: React.FormEvent) => {
    e?.preventDefault();
    setError("");
    setInfo("");
    if (!email.trim() || !email.includes("@")) {
      setError("Please enter a valid email address.");
      return;
    }
    setBusy(true);
    try {
      const res = await api.sendLoginOtp(email.trim());
      setResendCooldown(res.resend_cooldown_seconds ?? 60);
      setInfo(res.message || `A 6-digit verification code has been sent to ${email}.`);
      setMode("email_otp_verify");
    } catch (err: any) {
      setError(parseApiError(err, "Failed to send verification code."));
    } finally {
      setBusy(false);
    }
  };

  const handleVerifyLoginOtp = async (e: React.FormEvent) => {
    e.preventDefault();
    setError("");
    setInfo("");
    if (otp.trim().length !== 6) {
      setError("Please enter the 6-digit verification code.");
      return;
    }
    setBusy(true);
    try {
      const res = await api.verifyLoginOtp(email.trim(), otp.trim());
      if (!res?.access_token) {
        throw new Error("Verification did not return a valid session token.");
      }
      setStoredSession({
        token: res.access_token,
        role: (res.role as "admin" | "user") || "user",
        display_name: res.display_name || email.trim(),
        ai_access: Boolean(res.ai_access),
        subscription_status: res.subscription_status || (res.role === "admin" ? "active" : "inactive"),
      });
      onAuthenticated();
      router.push("/");
    } catch (err: any) {
      setError(parseApiError(err, "Verification failed."));
    } finally {
      setBusy(false);
    }
  };

  const handleForgotSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError("");
    setInfo("");
    setBusy(true);
    try {
      if (resetToken.trim()) {
        const res = await api.resetPassword({
          token: resetToken.trim(),
          new_password: password,
          confirm_password: confirmPassword,
        });
        setInfo(res.message || "Password reset successful. Please log in.");
        setMode("login");
        setPassword("");
        setConfirmPassword("");
        setResetToken("");
      } else {
        const res = await api.forgotPassword(email);
        setInfo(res.message);
        if (res.dev_reset_token) {
          setResetToken(res.dev_reset_token);
        }
      }
    } catch (err: any) {
      setError(err.message || "Password reset request failed.");
    } finally {
      setBusy(false);
    }
  };

  const handleGuestSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    console.info("[ORBIT:AUTH] GUEST_BUTTON_CLICKED");
    if (!guestName.trim()) {
      setError("Please enter your name to continue as Guest.");
      return;
    }
    setError("");
    setBusy(true);
    try {
      console.info("[ORBIT:AUTH] Request started: guest login", { baseUrl: api.baseUrl });
      const res = await api.loginGuest(guestName.trim());
      console.info("[ORBIT:AUTH] Response received: guest login", { hasToken: Boolean(res.access_token) });
      if (!res?.access_token) {
        throw new Error("Guest login did not return a valid session token.");
      }
      setStoredSession({
        token: res.access_token,
        role: "guest",
        display_name: res.display_name,
      });
      console.info("[ORBIT:AUTH] Authentication succeeded (guest)");
      console.info("[ORBIT:AUTH] Navigation started -> /");
      onAuthenticated();
      router.push("/");
    } catch (err: any) {
      const msg = parseApiError(err, "Guest entry failed.");
      console.warn("[ORBIT:AUTH] Authentication failed (guest):", msg);
      setError(msg);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="min-h-screen flex items-center justify-center p-4 relative overflow-hidden">
      <div className="orbit-glass orbit-glow w-full max-w-md rounded-2xl p-6 space-y-5 relative z-10">
        <div className="flex flex-col items-center text-center space-y-2">
          <div className="relative w-16 h-16 flex items-center justify-center">
            <div className="absolute inset-0 rounded-full border-2 border-cyan-400/50 animate-orbit-pulse" />
            <div className="absolute inset-2 rounded-full border border-blue-400/60" />
            <Sparkles className="w-6 h-6 text-cyan-300" />
          </div>
          <h1 className="text-xl font-bold tracking-wider text-white">ORBIT</h1>
          <p className="text-xs text-cyan-300/80 uppercase tracking-widest">Personal Entertainment AI OS</p>
        </div>

        <div className="grid grid-cols-3 gap-1.5 p-1 rounded-lg bg-slate-950/70 border border-cyan-500/15">
          <button
            type="button"
            onClick={() => { setMode("login"); setError(""); setInfo(""); }}
            className={`py-2 rounded-md text-xs font-medium flex items-center justify-center gap-1 transition-colors ${
              mode === "login" ? "bg-cyan-500/20 text-cyan-200 border border-cyan-400/40" : "text-slate-400 hover:text-white"
            }`}
          >
            <Shield className="w-3.5 h-3.5" />
            {adminConfigured === false ? "Setup" : "Login"}
          </button>
          <button
            type="button"
            onClick={() => { setMode("register"); setError(""); setInfo(""); }}
            className={`py-2 rounded-md text-xs font-medium flex items-center justify-center gap-1 transition-colors ${
              mode === "register" || mode === "otp"
                ? "bg-emerald-500/20 text-emerald-200 border border-emerald-400/40"
                : "text-slate-400 hover:text-white"
            }`}
          >
            <UserPlus className="w-3.5 h-3.5" />
            Register
          </button>
          <button
            type="button"
            onClick={() => { setMode("guest"); setError(""); setInfo(""); }}
            className={`py-2 rounded-md text-xs font-medium flex items-center justify-center gap-1 transition-colors ${
              mode === "guest" ? "bg-blue-500/20 text-blue-200 border border-blue-400/40" : "text-slate-400 hover:text-white"
            }`}
          >
            <UserCheck className="w-3.5 h-3.5" />
            Guest
          </button>
        </div>

        {error && (
          <div className="rounded-lg bg-rose-950/60 border border-rose-500/40 px-3 py-2 text-xs text-rose-200">{error}</div>
        )}
        {info && (
          <div className="rounded-lg bg-emerald-950/60 border border-emerald-500/40 px-3 py-2 text-xs text-emerald-200">{info}</div>
        )}

        {mode === "login" && (
          <form onSubmit={handleLoginSubmit} noValidate className="space-y-3">
            {adminConfigured === false && (
              <div className="text-[11px] text-cyan-200/90 bg-cyan-950/40 border border-cyan-500/25 rounded p-2.5">
                First-time setup: Create your Administrator credentials to activate ORBIT.
              </div>
            )}
            <div>
              <label className="block text-[11px] text-slate-400 mb-1">
                {adminConfigured === false ? "Username" : "Username or Registered Email"}
              </label>
              <input
                value={username}
                onChange={(e) => setUsername(e.target.value)}
                required
                className="w-full rounded-lg bg-slate-950/80 border border-slate-700 px-3 py-2 text-xs text-white focus:border-cyan-400 focus:outline-none"
              />
            </div>
            {adminConfigured === false && (
              <div>
                <label className="block text-[11px] text-slate-400 mb-1">Display Name</label>
                <input
                  value={displayName}
                  onChange={(e) => setDisplayName(e.target.value)}
                  className="w-full rounded-lg bg-slate-950/80 border border-slate-700 px-3 py-2 text-xs text-white focus:border-cyan-400 focus:outline-none"
                />
              </div>
            )}
            <div>
              <label className="block text-[11px] text-slate-400 mb-1">Password</label>
              <input
                type="password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                required
                minLength={6}
                placeholder="••••••••"
                className="w-full rounded-lg bg-slate-950/80 border border-slate-700 px-3 py-2 text-xs text-white focus:border-cyan-400 focus:outline-none"
              />
            </div>
            <div className="flex justify-between">
              <button
                type="button"
                onClick={() => { setMode("email_otp"); setOtp(""); setError(""); setInfo(""); }}
                className="text-[11px] text-emerald-300 hover:underline"
              >
                Login with Email Code
              </button>
              <button
                type="button"
                onClick={() => { setMode("forgot"); setError(""); setInfo(""); }}
                className="text-[11px] text-cyan-300 hover:underline"
              >
                Forgot Password?
              </button>
            </div>
            <button
              type="submit"
              disabled={busy}
              className="w-full py-2.5 rounded-lg bg-gradient-to-r from-cyan-600 to-blue-600 hover:from-cyan-500 hover:to-blue-500 text-white text-xs font-semibold flex items-center justify-center gap-2 transition-all disabled:opacity-50"
            >
              <Lock className="w-3.5 h-3.5" />
              {busy ? "Authenticating..." : adminConfigured === false ? "Initialize ORBIT Admin" : "Login"}
            </button>
          </form>
        )}

        {mode === "register" && (
          <form onSubmit={handleSendOtp} noValidate className="space-y-2.5">
            <div>
              <label className="block text-[11px] text-slate-400 mb-1">Username</label>
              <input
                value={username}
                onChange={(e) => setUsername(e.target.value)}
                required
                minLength={3}
                className="w-full rounded-lg bg-slate-950/80 border border-slate-700 px-3 py-1.5 text-xs text-white focus:border-cyan-400 focus:outline-none"
              />
            </div>
            <div>
              <label className="block text-[11px] text-slate-400 mb-1">Email Address</label>
              <input
                type="email"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                required
                className="w-full rounded-lg bg-slate-950/80 border border-slate-700 px-3 py-1.5 text-xs text-white focus:border-cyan-400 focus:outline-none"
              />
            </div>
            <div className="grid grid-cols-2 gap-2">
              <div>
                <label className="block text-[11px] text-slate-400 mb-1">Password (8+ chars)</label>
                <input
                  type="password"
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  required
                  minLength={8}
                  className="w-full rounded-lg bg-slate-950/80 border border-slate-700 px-3 py-1.5 text-xs text-white focus:border-cyan-400 focus:outline-none"
                />
              </div>
              <div>
                <label className="block text-[11px] text-slate-400 mb-1">Confirm Password</label>
                <input
                  type="password"
                  value={confirmPassword}
                  onChange={(e) => setConfirmPassword(e.target.value)}
                  required
                  minLength={8}
                  className="w-full rounded-lg bg-slate-950/80 border border-slate-700 px-3 py-1.5 text-xs text-white focus:border-cyan-400 focus:outline-none"
                />
              </div>
            </div>
            <button
              type="submit"
              disabled={busy}
              className="w-full py-2.5 rounded-lg bg-emerald-600 hover:bg-emerald-500 text-white text-xs font-semibold flex items-center justify-center gap-2 transition-all disabled:opacity-50"
            >
              <MailCheck className="w-3.5 h-3.5" />
              {busy ? "Sending Code..." : "Send Verification Code"}
            </button>
          </form>
        )}

        {mode === "otp" && (
          <form onSubmit={handleVerifyOtp} className="space-y-3">
            <div className="text-[11px] text-slate-300 bg-slate-900/70 border border-slate-700 rounded p-2.5">
              Enter the 6-digit verification code sent to <strong className="text-cyan-300">{email}</strong>. Code expires in 5 minutes.
            </div>
            <div>
              <label className="block text-[11px] text-slate-400 mb-1">6-Digit Verification Code</label>
              <input
                value={otp}
                onChange={(e) => setOtp(e.target.value.replace(/\D/g, "").slice(0, 6))}
                required
                maxLength={6}
                placeholder="123456"
                className="w-full text-center tracking-[0.4em] font-mono text-base rounded-lg bg-slate-950/80 border border-emerald-500/40 px-3 py-2 text-white focus:border-emerald-400 focus:outline-none"
              />
            </div>
            <button
              type="submit"
              disabled={busy || otp.length !== 6}
              className="w-full py-2.5 rounded-lg bg-emerald-600 hover:bg-emerald-500 text-white text-xs font-semibold flex items-center justify-center gap-2 disabled:opacity-50"
            >
              <MailCheck className="w-3.5 h-3.5" />
              {busy ? "Verifying..." : "Verify & Create Account"}
            </button>
            <div className="flex items-center justify-between text-[11px]">
              <button
                type="button"
                disabled={busy || resendCooldown > 0}
                onClick={() => void handleSendOtp()}
                className="text-cyan-300 hover:underline disabled:text-slate-500 disabled:no-underline"
              >
                {resendCooldown > 0 ? `Resend code in ${resendCooldown}s` : "Resend Verification Code"}
              </button>
              <button
                type="button"
                onClick={() => { setMode("register"); setOtp(""); setError(""); setInfo(""); }}
                className="text-slate-400 hover:text-white"
              >
                Change Email
              </button>
            </div>
          </form>
        )}

        {mode === "forgot" && (
          <form onSubmit={handleForgotSubmit} className="space-y-3">
            <div className="text-[11px] text-slate-300 bg-slate-900/70 border border-slate-700 rounded p-2.5">
              Enter your registered email to request a password reset token, or paste your reset token below.
            </div>
            <div>
              <label className="block text-[11px] text-slate-400 mb-1">Registered Email</label>
              <input
                type="email"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                required={!resetToken}
                className="w-full rounded-lg bg-slate-950/80 border border-slate-700 px-3 py-1.5 text-xs text-white focus:border-cyan-400 focus:outline-none"
              />
            </div>
            <div>
              <label className="block text-[11px] text-slate-400 mb-1">Reset Token (if received)</label>
              <input
                value={resetToken}
                onChange={(e) => setResetToken(e.target.value)}
                placeholder="Paste reset token..."
                className="w-full rounded-lg bg-slate-950/80 border border-slate-700 px-3 py-1.5 text-xs text-white focus:border-cyan-400 focus:outline-none"
              />
            </div>
            {resetToken && (
              <div className="grid grid-cols-2 gap-2">
                <div>
                  <label className="block text-[11px] text-slate-400 mb-1">New Password</label>
                  <input
                    type="password"
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                    required
                    minLength={8}
                    className="w-full rounded-lg bg-slate-950/80 border border-slate-700 px-3 py-1.5 text-xs text-white"
                  />
                </div>
                <div>
                  <label className="block text-[11px] text-slate-400 mb-1">Confirm Password</label>
                  <input
                    type="password"
                    value={confirmPassword}
                    onChange={(e) => setConfirmPassword(e.target.value)}
                    required
                    minLength={8}
                    className="w-full rounded-lg bg-slate-950/80 border border-slate-700 px-3 py-1.5 text-xs text-white"
                  />
                </div>
              </div>
            )}
            <button
              type="submit"
              disabled={busy}
              className="w-full py-2 rounded-lg bg-cyan-600 hover:bg-cyan-500 text-white text-xs font-semibold flex items-center justify-center gap-2"
            >
              <KeyRound className="w-3.5 h-3.5" />
              {busy ? "Processing..." : resetToken ? "Reset Password" : "Send Reset Link"}
            </button>
          </form>
        )}

        {mode === "email_otp" && (
          <form onSubmit={handleSendLoginOtp} noValidate className="space-y-3">
            <div className="text-[11px] text-slate-300 bg-slate-900/70 border border-slate-700 rounded p-2.5">
              Enter your registered email address to receive a 6-digit login verification code.
            </div>
            <div>
              <label className="block text-[11px] text-slate-400 mb-1">Email Address</label>
              <input
                type="email"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                required
                placeholder="you@gmail.com"
                className="w-full rounded-lg bg-slate-950/80 border border-slate-700 px-3 py-2 text-xs text-white focus:border-cyan-400 focus:outline-none"
              />
            </div>
            <button
              type="submit"
              disabled={busy}
              className="w-full py-2.5 rounded-lg bg-emerald-600 hover:bg-emerald-500 text-white text-xs font-semibold flex items-center justify-center gap-2 transition-all disabled:opacity-50"
            >
              <MailCheck className="w-3.5 h-3.5" />
              {busy ? "Sending Code..." : "Send Verification Code"}
            </button>
            <div className="text-center">
              <button
                type="button"
                onClick={() => { setMode("login"); setError(""); setInfo(""); }}
                className="text-[11px] text-slate-400 hover:text-white"
              >
                Back to Password Login
              </button>
            </div>
          </form>
        )}

        {mode === "email_otp_verify" && (
          <form onSubmit={handleVerifyLoginOtp} className="space-y-3">
            <div className="text-[11px] text-slate-300 bg-slate-900/70 border border-slate-700 rounded p-2.5">
              Enter the 6-digit verification code sent to <strong className="text-cyan-300">{email}</strong>. Code expires in 5 minutes.
            </div>
            <div>
              <label className="block text-[11px] text-slate-400 mb-1">6-Digit Verification Code</label>
              <input
                value={otp}
                onChange={(e) => setOtp(e.target.value.replace(/\D/g, "").slice(0, 6))}
                required
                maxLength={6}
                placeholder="123456"
                className="w-full text-center tracking-[0.4em] font-mono text-base rounded-lg bg-slate-950/80 border border-emerald-500/40 px-3 py-2 text-white focus:border-emerald-400 focus:outline-none"
              />
            </div>
            <button
              type="submit"
              disabled={busy || otp.length !== 6}
              className="w-full py-2.5 rounded-lg bg-emerald-600 hover:bg-emerald-500 text-white text-xs font-semibold flex items-center justify-center gap-2 disabled:opacity-50"
            >
              <MailCheck className="w-3.5 h-3.5" />
              {busy ? "Verifying..." : "Verify & Login"}
            </button>
            <div className="flex items-center justify-between text-[11px]">
              <button
                type="button"
                disabled={busy || resendCooldown > 0}
                onClick={() => void handleSendLoginOtp()}
                className="text-cyan-300 hover:underline disabled:text-slate-500 disabled:no-underline"
              >
                {resendCooldown > 0 ? `Resend code in ${resendCooldown}s` : "Resend Verification Code"}
              </button>
              <button
                type="button"
                onClick={() => { setMode("email_otp"); setOtp(""); setError(""); setInfo(""); }}
                className="text-slate-400 hover:text-white"
              >
                Change Email
              </button>
            </div>
          </form>
        )}

        {mode === "guest" && (
          <form onSubmit={handleGuestSubmit} noValidate className="space-y-3">
            <div className="text-[11px] text-slate-300 bg-slate-900/70 border border-slate-700 rounded p-2.5">
              Guest Mode provides read-only access to watched movies, series, TV shows, watching time, and public analytics. No password required.
            </div>
            <div>
              <label className="block text-[11px] text-slate-400 mb-1">Your Name</label>
              <input
                value={guestName}
                onChange={(e) => setGuestName(e.target.value)}
                required
                placeholder="Enter your name..."
                className="w-full rounded-lg bg-slate-950/80 border border-slate-700 px-3 py-2 text-xs text-white focus:border-blue-400 focus:outline-none"
              />
            </div>
            <button
              type="submit"
              disabled={busy}
              className="w-full py-2.5 rounded-lg bg-blue-600/80 hover:bg-blue-500 text-white text-xs font-semibold transition-all disabled:opacity-50"
            >
              {busy ? "Entering..." : "Continue as Guest"}
            </button>
          </form>
        )}
      </div>
    </div>
  );
}
