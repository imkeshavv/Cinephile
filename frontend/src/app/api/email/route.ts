import { NextRequest, NextResponse } from "next/server";
import { timingSafeEqual } from "crypto";
import {
  isValidEmailAddress,
  sendContactEmail,
  sendLoginAlertEmail,
  sendLoginOtpEmail,
  sendOrbitEmail,
  sendPasswordResetEmail,
  sendSystemNotificationEmail,
  sendVerificationEmail,
} from "@/lib/email";

const buckets = new Map<string, number[]>();

function checkRateLimit(key: string, maxRequests: number, windowMs: number): boolean {
  const now = Date.now();
  const cutoff = now - windowMs;
  const list = (buckets.get(key) || []).filter((ts) => ts >= cutoff);
  if (list.length >= maxRequests) {
    buckets.set(key, list);
    return false;
  }
  list.push(now);
  buckets.set(key, list);
  return true;
}

function getClientIp(req: NextRequest): string {
  const fwd = req.headers.get("x-forwarded-for");
  if (fwd) return fwd.split(",")[0].trim();
  return req.headers.get("x-real-ip") || "local";
}

function secretsMatch(provided: string, expected: string): boolean {
  if (!provided || !expected) return false;
  const a = Buffer.from(provided, "utf8");
  const b = Buffer.from(expected, "utf8");
  if (a.length !== b.length) return false;
  return timingSafeEqual(a, b);
}

async function authorizeRequest(req: NextRequest): Promise<{ ok: boolean; isInternal: boolean; role?: string }> {
  const internalSecret = (process.env.ORBIT_INTERNAL_EMAIL_SECRET || "").trim();
  const providedSecret = (req.headers.get("x-orbit-email-secret") || "").trim();
  if (internalSecret && secretsMatch(providedSecret, internalSecret)) {
    return { ok: true, isInternal: true, role: "internal" };
  }

  const authHeader = (req.headers.get("authorization") || "").trim();
  if (authHeader.toLowerCase().startsWith("bearer ")) {
    const apiBase = (
      process.env.NEXT_PUBLIC_API_BASE_URL ||
      process.env.NEXT_PUBLIC_API_URL ||
      "http://127.0.0.1:8000"
    ).replace(/\/$/, "");
    try {
      const resp = await fetch(`${apiBase}/api/auth/me`, {
        headers: { Authorization: authHeader },
        cache: "no-store",
      });
      if (resp.ok) {
        const data = await resp.json();
        if (data?.authenticated) {
          return { ok: true, isInternal: false, role: String(data.role || "user") };
        }
      }
    } catch {
      /* backend unreachable */
    }
  }
  return { ok: false, isInternal: false };
}

export async function POST(req: NextRequest) {
  const ip = getClientIp(req);
  if (!checkRateLimit(`ip:${ip}`, 15, 60_000)) {
    return NextResponse.json({ detail: "Too many email requests. Please slow down." }, { status: 429 });
  }

  const auth = await authorizeRequest(req);
  if (!auth.ok) {
    return NextResponse.json({ detail: "Unauthorized email request." }, { status: 401 });
  }

  let body: Record<string, unknown>;
  try {
    body = (await req.json()) as Record<string, unknown>;
  } catch {
    return NextResponse.json({ detail: "Invalid JSON payload." }, { status: 400 });
  }

  const type = String(body.type || "custom").trim();
  const to = String(body.to || "").trim();

  if (type === "contact") {
    const name = String(body.name || "").trim();
    const replyEmail = String(body.email || "").trim();
    const message = String(body.message || "").trim();
    if (!name || !isValidEmailAddress(replyEmail) || message.length < 5 || message.length > 5000) {
      return NextResponse.json({ detail: "Valid name, email, and message (5-5000 chars) are required." }, { status: 400 });
    }
    if (!checkRateLimit(`contact:${replyEmail.toLowerCase()}`, 5, 300_000)) {
      return NextResponse.json({ detail: "Too many contact requests for this email." }, { status: 429 });
    }
    try {
      const result = await sendContactEmail(name, replyEmail, message);
      return NextResponse.json({ sent: true, messageId: result.messageId });
    } catch {
      return NextResponse.json({ detail: "Failed to deliver email." }, { status: 502 });
    }
  }

  if (!auth.isInternal && auth.role !== "admin") {
    return NextResponse.json({ detail: "Forbidden." }, { status: 403 });
  }

  if (!isValidEmailAddress(to)) {
    return NextResponse.json({ detail: "Valid recipient email is required." }, { status: 400 });
  }
  if (!checkRateLimit(`to:${to.toLowerCase()}`, 5, 300_000)) {
    return NextResponse.json({ detail: "Too many emails sent to this address." }, { status: 429 });
  }

  try {
    if (type === "verification") {
      const code = String(body.code || "").trim();
      if (!/^\d{6}$/.test(code)) {
        return NextResponse.json({ detail: "Valid 6-digit code is required." }, { status: 400 });
      }
      const result = await sendVerificationEmail(to, code);
      return NextResponse.json({ sent: true, messageId: result.messageId });
    }

    if (type === "login_otp") {
      const code = String(body.code || "").trim();
      if (!/^\d{6}$/.test(code)) {
        return NextResponse.json({ detail: "Valid 6-digit code is required." }, { status: 400 });
      }
      const result = await sendLoginOtpEmail(to, code);
      return NextResponse.json({ sent: true, messageId: result.messageId });
    }

    if (type === "password_reset") {
      const username = String(body.username || "User").trim();
      const resetLink = String(body.reset_link || "").trim();
      if (!resetLink.startsWith("http://") && !resetLink.startsWith("https://")) {
        return NextResponse.json({ detail: "Valid reset link is required." }, { status: 400 });
      }
      const result = await sendPasswordResetEmail(to, username, resetLink);
      return NextResponse.json({ sent: true, messageId: result.messageId, requestId: result.requestId });
    }

    if (type === "login_alert") {
      const detail = String(body.detail || "Sign-in detected.").trim();
      const result = await sendLoginAlertEmail(to, detail);
      return NextResponse.json({ sent: true, messageId: result.messageId, requestId: result.requestId });
    }

    if (type === "system_notification") {
      const title = String(body.title || "Notification").trim();
      const message = String(body.message || body.text || "").trim();
      if (!message) {
        return NextResponse.json({ detail: "Notification message is required." }, { status: 400 });
      }
      const result = await sendSystemNotificationEmail(to, title, message);
      return NextResponse.json({ sent: true, messageId: result.messageId, requestId: result.requestId });
    }

    const subject = String(body.subject || "").trim();
    const text = String(body.text || body.message || "").trim();
    const html = String(body.html || "").trim() || `<p>${text.replace(/</g, "&lt;").replace(/>/g, "&gt;")}</p>`;
    if (!subject || !text) {
      return NextResponse.json({ detail: "Subject and message text are required." }, { status: 400 });
    }
    const result = await sendOrbitEmail({ to, subject, text, html });
    return NextResponse.json({ sent: true, messageId: result.messageId, requestId: result.requestId });
  } catch {
    return NextResponse.json({ detail: "Failed to deliver email via SMTP." }, { status: 502 });
  }
}
