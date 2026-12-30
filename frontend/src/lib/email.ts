import { randomUUID } from "crypto";
import nodemailer from "nodemailer";
import type SMTPTransport from "nodemailer/lib/smtp-transport";

if (typeof window !== "undefined") {
  throw new Error("frontend/src/lib/email.ts must only be imported on the server.");
}

export interface EmailPayload {
  to: string;
  subject: string;
  text: string;
  html: string;
  replyTo?: string;
}

const EMAIL_RE = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

export function sanitizeHeaderValue(value: string): string {
  return value.replace(/[\r\n]+/g, " ").trim();
}

export function isValidEmailAddress(email: string): boolean {
  if (!email || /[\r\n]/.test(email)) return false;
  return EMAIL_RE.test(email.trim());
}

function escapeHtml(raw: string): string {
  return raw
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

function getSmtpConfig() {
  const host = (process.env.SMTP_HOST || "").trim();
  const port = Number(process.env.SMTP_PORT || "587");
  const user = (process.env.SMTP_USER || "").trim();
  const pass = (process.env.SMTP_PASS || "").trim();
  const rawFrom = (process.env.SMTP_FROM || user || "noreply@orbit.local").trim();
  const fromName = sanitizeHeaderValue(process.env.SMTP_FROM_NAME || "ORBIT Admin") || "ORBIT Admin";

  if (!host) {
    throw new Error("SMTP_HOST is not configured.");
  }
  if (host.toLowerCase().includes("gmail.com")) {
    if (!user || !pass) {
      throw new Error("SMTP_USER and SMTP_PASS are required for Gmail SMTP.");
    }
  }

  const from = rawFrom.includes("<") ? sanitizeHeaderValue(rawFrom) : `${fromName} <${sanitizeHeaderValue(rawFrom)}>`;
  const domainMatch = rawFrom.match(/@([^>\s]+)/);
  const domain = domainMatch ? domainMatch[1] : "orbit.local";
  return { host, port, user, pass, from, domain };
}

function createTransporter() {
  const cfg = getSmtpConfig();
  const options: SMTPTransport.Options = {
    host: cfg.host,
    port: cfg.port,
    secure: cfg.port === 465,
    auth: cfg.user && cfg.pass ? { user: cfg.user, pass: cfg.pass } : undefined,
    tls: {
      minVersion: "TLSv1.2",
    },
    connectionTimeout: 12000,
    greetingTimeout: 12000,
    socketTimeout: 15000,
  };
  return { transporter: nodemailer.createTransport(options), from: cfg.from, domain: cfg.domain };
}

export async function verifySmtpConnection(): Promise<boolean> {
  const { transporter } = createTransporter();
  await transporter.verify();
  return true;
}

export async function sendOrbitEmail(
  payload: EmailPayload
): Promise<{ messageId: string; requestId: string; acceptedCount: number; rejectedCount: number }> {
  const requestId = randomUUID();
  const timestamp = new Date().toISOString();
  const to = sanitizeHeaderValue(payload.to);
  if (!isValidEmailAddress(to)) {
    throw new Error("Invalid recipient email address.");
  }
  const subject = sanitizeHeaderValue(payload.subject);
  if (!subject) {
    throw new Error("Email subject is required.");
  }

  const { transporter, from, domain } = createTransporter();
  const replyTo = payload.replyTo && isValidEmailAddress(payload.replyTo)
    ? sanitizeHeaderValue(payload.replyTo)
    : from;
  const messageId = `<${requestId}@${domain}>`;

  try {
    const info = await transporter.sendMail({
      from,
      to,
      replyTo,
      subject,
      date: new Date(),
      messageId,
      headers: {
        "X-Entity-Ref-ID": requestId,
      },
      text: payload.text,
      html: payload.html,
    });
    const acceptedCount = Array.isArray(info.accepted) ? info.accepted.length : 0;
    const rejectedCount = Array.isArray(info.rejected) ? info.rejected.length : 0;
    console.info(
      `[ORBIT:EMAIL:METRICS] request_id=${requestId} status=accepted_by_smtp message_id=${info.messageId || messageId} accepted=${acceptedCount} rejected=${rejectedCount} timestamp=${timestamp}`
    );
    return { messageId: info.messageId || messageId, requestId, acceptedCount, rejectedCount };
  } catch (err) {
    const msg = err instanceof Error ? err.message : "SMTP delivery error";
    console.error(`[ORBIT:EMAIL:METRICS] request_id=${requestId} status=failed timestamp=${timestamp} error=${msg}`);
    throw new Error("Failed to deliver email via SMTP.");
  }
}

export async function sendVerificationEmail(to: string, otpCode: string) {
  const code = otpCode.trim();
  const safeCode = escapeHtml(code);
  return sendOrbitEmail({
    to,
    subject: `${code} is your ORBIT verification code`,
    text:
      `Hi,\n\n` +
      `Your ORBIT verification code is: ${code}\n` +
      `It expires in 5 minutes and can be used only once.\n\n` +
      `If you did not ask for this code, you can ignore this email.\n\n` +
      `ORBIT\n`,
    html:
      `<div style="font-family:Arial,sans-serif;font-size:14px;line-height:1.6;color:#111827;">` +
      `<p>Hi,</p>` +
      `<p>Your ORBIT verification code is: ${safeCode}<br/>It expires in 5 minutes and can be used only once.</p>` +
      `<p>If you did not ask for this code, you can ignore this email.</p>` +
      `<p style="color:#6b7280;">ORBIT</p>` +
      `</div>`,
  });
}

export async function sendLoginOtpEmail(to: string, otpCode: string) {
  const code = otpCode.trim();
  const safeCode = escapeHtml(code);
  return sendOrbitEmail({
    to,
    subject: `${code} is your ORBIT login code`,
    text:
      `Hi,\n\n` +
      `Your ORBIT login code is: ${code}\n` +
      `It expires in 5 minutes and can be used only once.\n\n` +
      `If you did not ask for this code, you can ignore this email.\n\n` +
      `ORBIT\n`,
    html:
      `<div style="font-family:Arial,sans-serif;font-size:14px;line-height:1.6;color:#111827;">` +
      `<p>Hi,</p>` +
      `<p>Your ORBIT login code is: ${safeCode}<br/>It expires in 5 minutes and can be used only once.</p>` +
      `<p>If you did not ask for this code, you can ignore this email.</p>` +
      `<p style="color:#6b7280;">ORBIT</p>` +
      `</div>`,
  });
}

export async function sendPasswordResetEmail(
  to: string,
  username: string,
  resetLink: string
) {
  const safeName = escapeHtml(username);
  const safeLink = escapeHtml(resetLink);
  return sendOrbitEmail({
    to,
    subject: "ORBIT Password Reset",
    text:
      `Hi ${username},\n\n` +
      `Reset your ORBIT password using this link (valid for 30 minutes):\n${resetLink}\n\n` +
      `If you did not request a password reset, you can safely ignore this email.\n`,
    html:
      `<div style="font-family:Arial,sans-serif;max-width:480px;margin:0 auto;padding:24px;color:#0f172a;background:#f8fafc;border-radius:12px;">` +
      `<h2 style="margin:0 0 12px;font-size:18px;color:#0f172a;">ORBIT Password Reset</h2>` +
      `<p style="margin:0 0 12px;font-size:14px;line-height:1.5;color:#334155;">Hi ${safeName},</p>` +
      `<p style="margin:0 0 16px;font-size:14px;line-height:1.5;color:#334155;">Click the button below to reset your ORBIT password. This link expires in 30 minutes.</p>` +
      `<div style="text-align:center;margin:0 0 16px;"><a href="${safeLink}" style="display:inline-block;padding:12px 24px;background:#0f172a;color:#38bdf8;text-decoration:none;font-weight:700;border-radius:8px;font-size:14px;">Reset Password</a></div>` +
      `<p style="margin:0;font-size:12px;color:#64748b;">If you did not request a password reset, you can safely ignore this email.</p>` +
      `</div>`,
  });
}

export async function sendContactEmail(
  name: string,
  replyEmail: string,
  message: string
) {
  const recipient = (process.env.CONTACT_TO_EMAIL || process.env.SMTP_FROM || process.env.SMTP_USER || "").trim();
  if (!isValidEmailAddress(recipient)) {
    throw new Error("Contact recipient email is not configured.");
  }
  const safeName = escapeHtml(name.trim());
  const safeReply = escapeHtml(replyEmail.trim());
  const safeMsg = escapeHtml(message.trim()).replace(/\n/g, "<br/>");
  return sendOrbitEmail({
    to: recipient,
    replyTo: replyEmail.trim(),
    subject: `ORBIT Contact Message from ${sanitizeHeaderValue(name)}`,
    text: `From: ${name.trim()} (${replyEmail.trim()})\n\n${message.trim()}\n`,
    html:
      `<div style="font-family:Arial,sans-serif;max-width:540px;margin:0 auto;padding:24px;color:#0f172a;background:#f8fafc;border-radius:12px;">` +
      `<h2 style="margin:0 0 12px;font-size:18px;color:#0f172a;">ORBIT Contact Message</h2>` +
      `<p style="margin:0 0 12px;font-size:13px;color:#334155;"><strong>From:</strong> ${safeName} (${safeReply})</p>` +
      `<div style="padding:14px;background:#ffffff;border:1px solid #cbd5e1;border-radius:8px;font-size:14px;line-height:1.5;color:#0f172a;">${safeMsg}</div>` +
      `</div>`,
  });
}

export async function sendLoginAlertEmail(to: string, detail: string) {
  const safeDetail = escapeHtml(detail.trim());
  return sendOrbitEmail({
    to,
    subject: "New sign-in to your ORBIT account",
    text: `Hi,\n\nA new sign-in to your ORBIT account was recorded.\n${detail.trim()}\n\nIf this wasn't you, reset your password immediately.\n`,
    html:
      `<div style="font-family:Arial,sans-serif;max-width:480px;margin:0 auto;padding:24px;color:#0f172a;background:#f8fafc;border-radius:12px;">` +
      `<h2 style="margin:0 0 12px;font-size:18px;color:#0f172a;">ORBIT Security Alert</h2>` +
      `<p style="margin:0 0 12px;font-size:14px;line-height:1.5;color:#334155;">A new sign-in to your ORBIT account was recorded:</p>` +
      `<p style="margin:0 0 16px;font-size:13px;color:#0f172a;background:#ffffff;border:1px solid #cbd5e1;border-radius:8px;padding:12px;">${safeDetail}</p>` +
      `<p style="margin:0;font-size:12px;color:#64748b;">If this wasn't you, reset your password immediately.</p>` +
      `</div>`,
  });
}

export async function sendSystemNotificationEmail(to: string, title: string, message: string) {
  const safeTitle = escapeHtml(title.trim());
  const safeMsg = escapeHtml(message.trim()).replace(/\n/g, "<br/>");
  return sendOrbitEmail({
    to,
    subject: `ORBIT: ${sanitizeHeaderValue(title)}`,
    text: `${title.trim()}\n\n${message.trim()}\n`,
    html:
      `<div style="font-family:Arial,sans-serif;max-width:480px;margin:0 auto;padding:24px;color:#0f172a;background:#f8fafc;border-radius:12px;">` +
      `<h2 style="margin:0 0 12px;font-size:18px;color:#0f172a;">${safeTitle}</h2>` +
      `<p style="margin:0;font-size:14px;line-height:1.5;color:#334155;">${safeMsg}</p>` +
      `</div>`,
  });
}
