import { timingSafeEqual } from "crypto";
import { NextRequest, NextResponse } from "next/server";
import nodemailer from "nodemailer";

const EMAIL_RE = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;
const OTP_RE = /^\d{6}$/;

function secretsMatch(provided: string, expected: string): boolean {
  if (!provided || !expected) return false;
  const a = Buffer.from(provided, "utf8");
  const b = Buffer.from(expected, "utf8");
  if (a.length !== b.length) return false;
  return timingSafeEqual(a, b);
}

export async function POST(req: NextRequest) {
  const mailSecret = (process.env.MAIL_SECRET || "").trim();
  if (!mailSecret) {
    console.error("[ORBIT:SEND-OTP] Rejected request: MAIL_SECRET is not configured.");
    return NextResponse.json({ detail: "Email service is not configured." }, { status: 503 });
  }

  const providedSecret = (req.headers.get("x-mail-secret") || "").trim();
  if (!secretsMatch(providedSecret, mailSecret)) {
    return NextResponse.json({ detail: "Unauthorized." }, { status: 401 });
  }

  let body: Record<string, unknown>;
  try {
    body = (await req.json()) as Record<string, unknown>;
  } catch {
    return NextResponse.json({ detail: "Invalid JSON payload." }, { status: 400 });
  }

  const to = typeof body.to === "string" ? body.to.trim() : "";
  const otp = typeof body.otp === "string" ? body.otp.trim() : "";

  if (!to || /[\r\n]/.test(to) || !EMAIL_RE.test(to)) {
    return NextResponse.json({ detail: "Valid recipient email ('to') is required." }, { status: 400 });
  }
  if (!OTP_RE.test(otp)) {
    return NextResponse.json({ detail: "Valid 6-digit 'otp' is required." }, { status: 400 });
  }

  const smtpUser = (process.env.SMTP_USER || "").trim();
  const smtpPass = (process.env.SMTP_PASS || "").trim();
  if (!smtpUser || !smtpPass) {
    console.error("[ORBIT:SEND-OTP] Missing SMTP_USER or SMTP_PASS.");
    return NextResponse.json({ detail: "SMTP credentials are not configured." }, { status: 503 });
  }

  const transporter = nodemailer.createTransport({
    host: "smtp.gmail.com",
    port: 465,
    secure: true,
    auth: {
      user: smtpUser,
      pass: smtpPass,
    },
    connectionTimeout: 12000,
    greetingTimeout: 12000,
    socketTimeout: 15000,
  });

  const subject = `${otp} is your ORBIT verification code`;
  const text =
    "Hi,\n\n" +
    `Your ORBIT verification code is: ${otp}\n` +
    "It expires in 5 minutes and can be used only once.\n\n" +
    "If you did not ask for this code, you can ignore this email.\n\n" +
    "ORBIT\n";
  const html =
    '<div style="font-family:Arial,sans-serif;font-size:14px;line-height:1.6;color:#111827;">' +
    "<p>Hi,</p>" +
    `<p>Your ORBIT verification code is: ${otp}<br/>It expires in 5 minutes and can be used only once.</p>` +
    "<p>If you did not ask for this code, you can ignore this email.</p>" +
    '<p style="color:#6b7280;">ORBIT</p>' +
    "</div>";

  try {
    await transporter.sendMail({
      from: `ORBIT Admin <${smtpUser}>`,
      to,
      subject,
      text,
      html,
    });
    return NextResponse.json({ sent: true });
  } catch (err) {
    const msg = err instanceof Error ? err.message : "SMTP delivery error";
    console.error("[ORBIT:SEND-OTP] Gmail SMTP delivery failed:", msg);
    return NextResponse.json({ detail: "Failed to deliver verification email." }, { status: 502 });
  }
}
