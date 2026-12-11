"use client";
import React from "react";

type Variant = "purple" | "green" | "orange" | "neutral" | "danger";

const VARIANT_CLASSES: Record<Variant, string> = {
  purple: "bg-[#7c3aed] hover:bg-[#6d28d9] text-white border-[#7c3aed]",
  green: "bg-[#16a34a] hover:bg-[#15803d] text-white border-[#16a34a]",
  orange: "bg-[#ea580c] hover:bg-[#c2410c] text-white border-[#ea580c]",
  neutral: "bg-[#2c3136] hover:bg-[#363c42] text-[#e5e7eb] border-[#3d434a]",
  danger: "bg-[#b91c1c] hover:bg-[#991b1b] text-white border-[#b91c1c]"
};

interface ActionButtonProps extends React.ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: Variant;
  size?: "sm" | "md";
}

export function ActionButton({
  variant = "purple",
  size = "sm",
  className = "",
  children,
  ...rest
}: ActionButtonProps) {
  const sz = size === "sm" ? "px-2.5 py-1 text-xs" : "px-3.5 py-1.5 text-xs";
  return (
    <button
      className={`inline-flex items-center gap-1.5 rounded border font-medium transition-colors disabled:opacity-50 ${VARIANT_CLASSES[variant]} ${sz} ${className}`}
      {...rest}
    >
      {children}
    </button>
  );
}
