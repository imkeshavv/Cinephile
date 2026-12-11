"use client";
import React, { useEffect, useState } from "react";
import { Bot, Check, Mic, MicOff, RotateCcw, Send, ShieldAlert, Volume2, X } from "lucide-react";
import { api } from "@/lib/api";
import { ActionButton } from "./ActionButton";

const SUGGESTED_COMMANDS = [
  "How many hours have I watched this year?",
  "Recommend five psychological thrillers.",
  "Show my most rewatched movies.",
  "Make a PDF of my complete cinema history.",
  "Add Interstellar to my library."
];

interface ChatMsg {
  role: "user" | "assistant";
  content: string;
  confirmationToken?: string | null;
}

export function AIChatPanel() {
  const [status, setStatus] = useState<any>(null);
  const [messages, setMessages] = useState<ChatMsg[]>([]);
  const [input, setInput] = useState("");
  const [convId, setConvId] = useState<number | null>(null);
  const [busy, setBusy] = useState(false);
  const [listening, setListening] = useState(false);
  const [speakReplies, setSpeakReplies] = useState(false);

  useEffect(() => {
    api.getAgentStatus().then(setStatus).catch(() => {});
  }, []);

  const sendMessage = async (text: string, viaVoice = false) => {
    if (!text.trim() || busy) return;
    setMessages((prev) => [...prev, { role: "user", content: text }]);
    setInput("");
    setBusy(true);
    try {
      const res = await api.agentChat(text, convId, viaVoice);
      setConvId(res.conversation_id);
      setMessages((prev) => [
        ...prev,
        {
          role: "assistant",
          content: res.reply,
          confirmationToken: res.requires_confirmation ? res.confirmation_token : null
        }
      ]);
      if (speakReplies && typeof window !== "undefined" && "speechSynthesis" in window) {
        window.speechSynthesis.speak(new SpeechSynthesisUtterance(res.voice_speech_text || res.reply));
      }
    } catch (err: any) {
      setMessages((prev) => [...prev, { role: "assistant", content: `Error: ${err.message}` }]);
    } finally {
      setBusy(false);
    }
  };

  const handleConfirm = async (token: string, approved: boolean) => {
    try {
      const res = await api.agentConfirm(token, approved);
      setMessages((prev) => [
        ...prev,
        {
          role: "assistant",
          content: approved
            ? `Confirmed and executed: ${res.action?.result_summary || "Done."}`
            : "Action cancelled by user."
        }
      ]);
    } catch (err: any) {
      setMessages((prev) => [...prev, { role: "assistant", content: `Confirmation error: ${err.message}` }]);
    }
  };

  const startVoice = () => {
    if (typeof window === "undefined") return;
    const SpeechRec = (window as any).SpeechRecognition || (window as any).webkitSpeechRecognition;
    if (!SpeechRec) {
      setMessages((prev) => [
        ...prev,
        { role: "assistant", content: "Browser SpeechRecognition API is unavailable in this environment." }
      ]);
      return;
    }
    const rec = new SpeechRec();
    rec.lang = "en-US";
    rec.onstart = () => setListening(true);
    rec.onend = () => setListening(false);
    rec.onresult = (e: any) => {
      const transcript = e.results?.[0]?.[0]?.transcript;
      if (transcript) sendMessage(transcript, true);
    };
    rec.start();
  };

  return (
    <div className="bg-[#262a2e] border border-[#32373d] rounded flex flex-col h-[520px]">
      <div className="flex items-center justify-between px-3 py-2 border-b border-[#32373d] bg-[#171a1d]">
        <div className="flex items-center gap-2">
          <Bot className="w-4 h-4 text-[#a78bfa]" />
          <span className="text-xs font-semibold text-white">Cinephile AI Agent</span>
          <span className="text-[10px] px-1.5 py-0.5 rounded bg-[#16a34a]/20 text-[#4ade80]">
            {status?.status === "ready" ? "Ready" : "Connecting..."}
          </span>
        </div>
        <div className="flex items-center gap-1.5">
          <button
            type="button"
            onClick={async () => {
              try {
                const res = await api.agentNewConversation();
                setConvId(res.conversation_id ?? null);
                setMessages([]);
              } catch {
                setConvId(null);
                setMessages([]);
              }
            }}
            className="text-[11px] flex items-center gap-1 px-2 py-0.5 rounded border border-[#32373d] text-[#9ca3af] hover:text-white hover:border-[#7c3aed]"
            title="Start a clean conversation without deleting any library data"
          >
            <RotateCcw className="w-3 h-3" /> New Conversation
          </button>
          <button
            onClick={() => setSpeakReplies((v) => !v)}
            className={`text-[11px] flex items-center gap-1 px-2 py-0.5 rounded border ${
              speakReplies
                ? "border-[#7c3aed] text-[#c4b5fd] bg-[#7c3aed]/20"
                : "border-[#32373d] text-[#9ca3af]"
            }`}
          >
            <Volume2 className="w-3 h-3" /> Voice TTS {speakReplies ? "On" : "Off"}
          </button>
        </div>
      </div>

      <div className="flex-1 overflow-y-auto p-3 space-y-2.5">
        {messages.length === 0 && (
          <div className="space-y-2">
            <p className="text-xs text-[#9ca3af]">
              Project-scoped AI agent connected to your library, Cinema DNA, recommendations, and PDF reports.
            </p>
            <div className="flex flex-wrap gap-1.5">
              {SUGGESTED_COMMANDS.map((cmd) => (
                <button
                  key={cmd}
                  onClick={() => sendMessage(cmd)}
                  className="text-[11px] px-2 py-1 rounded bg-[#1c1f23] border border-[#32373d] text-[#d1d5db] hover:border-[#7c3aed]"
                >
                  {cmd}
                </button>
              ))}
            </div>
          </div>
        )}
        {messages.map((m, idx) => (
          <div
            key={idx}
            className={`p-2.5 rounded text-xs ${
              m.role === "user"
                ? "bg-[#7c3aed]/20 border border-[#7c3aed]/40 ml-8 text-white"
                : "bg-[#1c1f23] border border-[#32373d] mr-8 text-[#e5e7eb]"
            }`}
          >
            <p className="whitespace-pre-wrap">{m.content}</p>
            {m.confirmationToken && (
              <div className="mt-2 pt-2 border-t border-[#32373d] flex items-center gap-2">
                <ShieldAlert className="w-3.5 h-3.5 text-[#f97316]" />
                <ActionButton variant="danger" onClick={() => handleConfirm(m.confirmationToken!, true)}>
                  <Check className="w-3 h-3" /> Confirm
                </ActionButton>
                <ActionButton variant="neutral" onClick={() => handleConfirm(m.confirmationToken!, false)}>
                  <X className="w-3 h-3" /> Cancel
                </ActionButton>
              </div>
            )}
          </div>
        ))}
      </div>

      <form
        onSubmit={(e) => {
          e.preventDefault();
          sendMessage(input);
        }}
        className="p-2 border-t border-[#32373d] flex items-center gap-1.5 bg-[#171a1d]"
      >
        <button
          type="button"
          onClick={startVoice}
          title="Voice command"
          className={`p-1.5 rounded border ${
            listening
              ? "bg-[#ea580c] border-[#ea580c] text-white"
              : "bg-[#262a2e] border-[#32373d] text-[#9ca3af] hover:text-white"
          }`}
        >
          {listening ? <MicOff className="w-3.5 h-3.5" /> : <Mic className="w-3.5 h-3.5" />}
        </button>
        <input
          value={input}
          onChange={(e) => setInput(e.target.value)}
          placeholder="Ask Cinephile AI to add, log, analyze, or export..."
          className="flex-1 bg-[#202326] border border-[#32373d] rounded px-2.5 py-1.5 text-xs text-white placeholder-[#6b7280] focus:outline-none focus:border-[#7c3aed]"
        />
        <ActionButton type="submit" variant="purple" disabled={busy}>
          <Send className="w-3.5 h-3.5" /> Send
        </ActionButton>
      </form>
    </div>
  );
}
