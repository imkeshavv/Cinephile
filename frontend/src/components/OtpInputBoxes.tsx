"use client";

import React, { useRef } from "react";

interface OtpInputBoxesProps {
  value: string;
  onChange: (next: string) => void;
  disabled?: boolean;
  ariaLabelPrefix?: string;
}

export function OtpInputBoxes({
  value,
  onChange,
  disabled = false,
  ariaLabelPrefix = "Verification code digit",
}: OtpInputBoxesProps) {
  const inputsRef = useRef<Array<HTMLInputElement | null>>([]);
  const digits = Array.from({ length: 6 }, (_, i) => value[i] ?? "");

  const focusBox = (idx: number) => {
    const clamped = Math.max(0, Math.min(5, idx));
    inputsRef.current[clamped]?.focus();
    inputsRef.current[clamped]?.select();
  };

  const handleChange = (idx: number, raw: string) => {
    const cleaned = raw.replace(/\D/g, "");
    if (!cleaned) {
      const next = digits.map((d, i) => (i === idx ? "" : d)).join("");
      onChange(next);
      return;
    }
    if (cleaned.length > 1) {
      const pasted = cleaned.slice(0, 6);
      const nextArr = [...digits];
      for (let offset = 0; offset < pasted.length && idx + offset < 6; offset += 1) {
        nextArr[idx + offset] = pasted[offset];
      }
      onChange(nextArr.join(""));
      focusBox(Math.min(5, idx + pasted.length));
      return;
    }
    const nextArr = [...digits];
    nextArr[idx] = cleaned[0];
    onChange(nextArr.join(""));
    if (idx < 5) {
      focusBox(idx + 1);
    }
  };

  const handleKeyDown = (idx: number, e: React.KeyboardEvent<HTMLInputElement>) => {
    if (e.key === "Backspace") {
      if (digits[idx]) {
        const nextArr = [...digits];
        nextArr[idx] = "";
        onChange(nextArr.join(""));
      } else if (idx > 0) {
        e.preventDefault();
        const nextArr = [...digits];
        nextArr[idx - 1] = "";
        onChange(nextArr.join(""));
        focusBox(idx - 1);
      }
    } else if (e.key === "ArrowLeft" && idx > 0) {
      e.preventDefault();
      focusBox(idx - 1);
    } else if (e.key === "ArrowRight" && idx < 5) {
      e.preventDefault();
      focusBox(idx + 1);
    }
  };

  const handlePaste = (e: React.ClipboardEvent<HTMLInputElement>) => {
    const pasted = e.clipboardData.getData("text").replace(/\D/g, "").slice(0, 6);
    if (!pasted) return;
    e.preventDefault();
    onChange(pasted);
    focusBox(Math.min(5, pasted.length - 1));
  };

  return (
    <div className="flex items-center justify-center gap-2 sm:gap-2.5">
      {digits.map((digit, idx) => (
        <input
          key={idx}
          ref={(el) => {
            inputsRef.current[idx] = el;
          }}
          type="text"
          inputMode="numeric"
          pattern="[0-9]*"
          maxLength={6}
          autoComplete={idx === 0 ? "one-time-code" : "off"}
          aria-label={`${ariaLabelPrefix} ${idx + 1}`}
          disabled={disabled}
          value={digit}
          onChange={(e) => handleChange(idx, e.target.value)}
          onKeyDown={(e) => handleKeyDown(idx, e)}
          onPaste={handlePaste}
          className="w-10 h-11 sm:w-11 sm:h-12 text-center font-mono text-lg font-bold rounded-lg bg-slate-950/80 border border-emerald-500/40 text-white focus:border-emerald-400 focus:ring-1 focus:ring-emerald-400/50 focus:outline-none disabled:opacity-50"
        />
      ))}
    </div>
  );
}
