"use client";

import React from "react";
import { useRouter } from "next/navigation";
import { WelcomeGate } from "@/components/WelcomeGate";

export default function LoginPage() {
  const router = useRouter();

  return (
    <WelcomeGate
      onAuthenticated={() => {
        window.dispatchEvent(new Event("orbit:auth-changed"));
        router.replace("/");
      }}
    />
  );
}
