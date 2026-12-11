import type { Metadata } from "next";
import "./globals.css";
import { AppShell } from "@/components/AppShell";

export const metadata: Metadata = {
  title: "ORBIT — Personal Cinema AI OS",
  description: "JARVIS-inspired personal entertainment management system, Cinema DNA, hybrid ML recommendations, and ORBIT AI."
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" className="dark">
      <body>
        <AppShell>{children}</AppShell>
      </body>
    </html>
  );
}
