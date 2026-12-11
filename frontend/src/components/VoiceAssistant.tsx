"use client";
import { FormEvent, useCallback, useEffect, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { Mic, MicOff, Moon, RotateCcw, Send, Sun, Volume2, VolumeX } from "lucide-react";
import { api, getStoredSession } from "@/lib/api";

type Status = {
  name?: string;
  state: string;
  sleeping?: boolean;
  hardware_listening?: boolean;
  manual_fallback_active?: boolean;
  microphone_available?: boolean;
  microphone_name?: string | null;
  microphone_error?: string | null;
  conversation_state?: string;
  waiting_for_answer?: boolean;
  expected_answer_type?: string | null;
  wake_phrase: string;
  engine_ready: boolean;
  missing_components: string[];
  error?: string | null;
};

export function VoiceAssistant() {
  const router = useRouter();
  const [status, setStatus] = useState<Status | null>(null);
  const [text, setText] = useState("");
  const [reply, setReply] = useState("Yo Boss! ORBIT is online. All systems ready.");
  const [transcript, setTranscript] = useState("");
  const [busy, setBusy] = useState(false);
  const [speakOut, setSpeakOut] = useState(true);
  const [micActive, setMicActive] = useState(false);
  const [wakeListening, setWakeListening] = useState(false);
  const [wakeEnabled, setWakeEnabled] = useState(true);
  const [tabPaused, setTabPaused] = useState(false);
  const [speaking, setSpeaking] = useState(false);
  const [sttLang, setSttLang] = useState<"en-IN" | "en-US" | "hi-IN">("en-IN");
  const sttLangRef = useRef<"en-IN" | "en-US" | "hi-IN">("en-IN");
  const silenceCommitTimerRef = useRef<number | null>(null);
  const finalBufferRef = useRef("");
  const activeConversationRef = useRef(false);
  const noSpeechCountRef = useRef(0);
  const lastSpokenReplyRef = useRef("");
  const lastSpokenAtRef = useRef(0);
  const [candidates, setCandidates] = useState<any[]>([]);
  const [confirmation, setConfirmation] = useState<string | null>(null);
  const lastEvent = useRef<string | undefined>();
  const wsRef = useRef<WebSocket | null>(null);
  const recRef = useRef<any>(null);
  const wakeRecRef = useRef<any>(null);
  const wakeRestartTimerRef = useRef<number | null>(null);
  const lastInputWasVoiceRef = useRef(false);
  const sleepingRef = useRef(false);
  const wakeEnabledRef = useRef(true);
  const busyRef = useRef(false);
  const tabHiddenRef = useRef(false);
  const isSpeakingRef = useRef(false);
  const activeRequestIdRef = useRef(0);
  const lastSubmittedRef = useRef<{ text: string; ts: number }>({ text: "", ts: 0 });

  const handleExitAssistant = useCallback(() => {
    activeRequestIdRef.current += 1;
    activeConversationRef.current = false;
    finalBufferRef.current = "";
    sleepingRef.current = false;
    wakeEnabledRef.current = false;
    setWakeEnabled(false);
    setBusy(false);
    setMicActive(false);
    setWakeListening(false);
    setSpeaking(false);
    isSpeakingRef.current = false;
    setTranscript("");
    setCandidates([]);
    setConfirmation(null);
    setReply("Voice assistant stopped. Goodbye, Boss.");
    if (wakeRestartTimerRef.current) {
      window.clearTimeout(wakeRestartTimerRef.current);
      wakeRestartTimerRef.current = null;
    }
    if (silenceCommitTimerRef.current) {
      window.clearTimeout(silenceCommitTimerRef.current);
      silenceCommitTimerRef.current = null;
    }
    try {
      recRef.current?.abort?.();
    } catch {
      /* ignore */
    }
    try {
      wakeRecRef.current?.abort?.();
    } catch {
      /* ignore */
    }
    recRef.current = null;
    wakeRecRef.current = null;
    if (typeof window !== "undefined" && "speechSynthesis" in window) {
      try {
        window.speechSynthesis.cancel();
      } catch {
        /* ignore */
      }
    }
    try {
      wsRef.current?.close();
    } catch {
      /* ignore */
    }
    wsRef.current = null;
    setStatus((prev) =>
      prev
        ? { ...prev, state: "PAUSED", hardware_listening: false, waiting_for_answer: false, expected_answer_type: null }
        : prev
    );
  }, []);

  const handleNewConversation = useCallback(async () => {
    activeConversationRef.current = false;
    finalBufferRef.current = "";
    setTranscript("");
    setCandidates([]);
    setConfirmation(null);
    try {
      const res = await api.agentNewConversation();
      setReply(res.reply || "Started a fresh conversation, Boss.");
    } catch {
      setReply("Started a fresh conversation, Boss.");
    }
  }, []);

  const speakText = useCallback(
    (msg: string, onDone?: () => void) => {
      if (!speakOut || !msg || typeof window === "undefined") {
        onDone?.();
        return;
      }
      if ("speechSynthesis" in window) {
        // Hard self-listening guard: abort active mic & wake listener while ORBIT speaks
        try {
          recRef.current?.abort?.();
        } catch {
          /* ignore */
        }
        try {
          wakeRecRef.current?.abort?.();
        } catch {
          /* ignore */
        }
        recRef.current = null;
        wakeRecRef.current = null;
        setMicActive(false);
        setWakeListening(false);
        isSpeakingRef.current = true;
        console.debug("[ORBIT:DIAG] TTS playback started");

        window.speechSynthesis.cancel();
        lastSpokenReplyRef.current = msg.toLowerCase();
        lastSpokenAtRef.current = Date.now();
        const utter = new SpeechSynthesisUtterance(msg);
        utter.rate = 1.02;
        setSpeaking(true);
        let finished = false;
        const finish = () => {
          if (finished) return;
          finished = true;
          isSpeakingRef.current = false;
          lastSpokenAtRef.current = Date.now();
          setSpeaking(false);
          console.debug("[ORBIT:DIAG] TTS playback completed");
          onDone?.();
        };
        const safetyMs = Math.min(18000, Math.max(2500, msg.length * 85));
        const safetyTimer = window.setTimeout(() => {
          try {
            window.speechSynthesis.cancel();
          } catch {
            /* ignore */
          }
          finish();
        }, safetyMs);
        utter.onend = () => {
          window.clearTimeout(safetyTimer);
          finish();
        };
        utter.onerror = () => {
          window.clearTimeout(safetyTimer);
          finish();
        };
        window.speechSynthesis.speak(utter);
      } else {
        onDone?.();
      }
    },
    [speakOut]
  );

  const execute = useCallback(
    (command: { name: string; parameters: Record<string, string> }) => {
      const p = command.parameters;
      switch (command.name) {
        case "navigate":
          router.push(p.path);
          break;
        case "navigate_back":
          router.back();
          break;
        case "navigate_forward":
          router.forward();
          break;
        case "search": {
          const path = location.pathname === "/tv" || location.pathname === "/anime" ? location.pathname : "/movies";
          router.push(`${path}?search=${encodeURIComponent(p.query)}`);
          window.dispatchEvent(new CustomEvent("cinephile:search", { detail: { query: p.query } }));
          break;
        }
        case "filter_genre":
          router.push(`/movies?genre=${encodeURIComponent(p.genre)}`);
          window.dispatchEvent(new CustomEvent("cinephile:filter", { detail: { genre: p.genre } }));
          break;
        case "clear_search":
          router.push(location.pathname);
          window.dispatchEvent(new CustomEvent("cinephile:search", { detail: { query: "" } }));
          break;
        case "scroll": {
          const direction = p.direction;
          window.scrollTo({
            top:
              direction === "to top"
                ? 0
                : direction === "to bottom"
                ? document.documentElement.scrollHeight
                : window.scrollY + (direction === "down" ? 600 : -600),
            behavior: "smooth",
          });
          break;
        }
      }
    },
    [router]
  );

  useEffect(() => {
    let active = true;
    const session = getStoredSession();
    const initialize = async () => {
      try {
        const st = await api.voiceActivate();
        if (active) setStatus(st);
      } catch {
        if (active) {
          setStatus({
            name: "ORBIT",
            state: "ERROR",
            wake_phrase: "Yo ORBIT",
            engine_ready: false,
            missing_components: ["FastAPI backend"],
            error: "ORBIT backend unavailable.",
          });
        }
      }
    };
    void initialize();

    // Real-time WebSocket connection for ORBIT wake/sleep/close lifecycle
    try {
      const ws = new WebSocket(api.wsUrl(session?.token));
      wsRef.current = ws;
      ws.onmessage = (ev) => {
        try {
          const msg = JSON.parse(ev.data);
          if (msg.type === "orbit_status" && active) {
            setStatus(msg.payload);
          }
        } catch {
          /* ignore */
        }
      };
    } catch {
      /* fallback to polling */
    }

    const timer = window.setInterval(async () => {
      if (!active || !getStoredSession()) {
        window.clearInterval(timer);
        return;
      }
      try {
        const result = await api.voiceEvents(lastEvent.current);
        for (const event of result.events || []) {
          lastEvent.current = event.id;
          if (event.kind === "frontend_command") execute(event.payload);
          if (event.kind === "assistant_exit") handleExitAssistant();
          if (event.kind === "transcription") setTranscript(event.payload.text || "");
          if (event.kind === "assistant_response") {
            setReply(event.payload.text || "");
            if (event.payload.requires_confirmation) setConfirmation(event.payload.confirmation_token || null);
          }
        }
        if (active) setStatus(await api.voiceStatus());
      } catch (err) {
        const msg = err instanceof Error ? err.message : "";
        if (msg.includes("401") || msg.includes("402") || !getStoredSession()) {
          window.clearInterval(timer);
        }
      }
    }, 1500);

    const handleClose = () => {
      try {
        wsRef.current?.send(JSON.stringify({ action: "close" }));
        wsRef.current?.close();
      } catch {
        /* ignore */
      }
      if (typeof window !== "undefined" && "speechSynthesis" in window) {
        window.speechSynthesis.cancel();
      }
      if (navigator.sendBeacon) {
        const tok = session?.token ? `?token=${encodeURIComponent(session.token)}` : "";
        navigator.sendBeacon(`${api.baseUrl}/api/voice/shutdown${tok}`);
      }
    };

    window.addEventListener("beforeunload", handleClose);
    window.addEventListener("pagehide", handleClose);

    return () => {
      active = false;
      window.clearInterval(timer);
      window.removeEventListener("beforeunload", handleClose);
      window.removeEventListener("pagehide", handleClose);
      try {
        wsRef.current?.close();
      } catch {
        /* ignore */
      }
    };
  }, [execute]);

  const toggleSleep = async () => {
    try {
      if (status?.state === "SLEEPING" || status?.state === "PAUSED") {
        const st = await api.voiceWake();
        setStatus(st);
        const msg = "Yo Boss! Systems online. What are we doing today?";
        setReply(msg);
        speakText(msg);
      } else {
        const st = await api.voiceSleep();
        setStatus(st);
        if (typeof window !== "undefined" && "speechSynthesis" in window) {
          window.speechSynthesis.cancel();
        }
        setReply("Standing by, Boss. Click Wake or say 'Yo ORBIT, wake up'.");
      }
    } catch (error) {
      setReply(error instanceof Error ? error.message : "Could not update ORBIT state.");
    }
  };

  const FOLLOWUP_ACTIONS = new Set([
    "ask_movie_watched",
    "confirm_commit_movie",
    "ask_series_entire_watched",
    "ask_which_seasons_watched",
    "confirm_commit_series",
    "confirm_title_spelling",
    "clarify_content_type",
    "clarify_candidate",
    "confirm_rewatch",
  ]);

  const stopWakeListener = useCallback(() => {
    if (wakeRestartTimerRef.current !== null) {
      window.clearTimeout(wakeRestartTimerRef.current);
      wakeRestartTimerRef.current = null;
    }
    try {
      wakeRecRef.current?.stop();
    } catch {
      /* ignore */
    }
    wakeRecRef.current = null;
    setWakeListening(false);
  }, []);

  const stopBrowserMic = useCallback(() => {
    if (silenceCommitTimerRef.current !== null) {
      window.clearTimeout(silenceCommitTimerRef.current);
      silenceCommitTimerRef.current = null;
    }
    try {
      recRef.current?.stop();
    } catch {
      /* ignore */
    }
    recRef.current = null;
    setMicActive(false);
  }, []);

  const pickBestTranscript = (resList: any): string => {
    if (!resList || !resList.length) return "";
    const commandHint = /\b(orbit|add|watched|watchlist|pending|yes|no|haan|nahi|season|rate|recommend|exit|abort|cancel)\b/i;
    let best = (resList[0]?.transcript || "").trim();
    for (let k = 0; k < Math.min(3, resList.length); k++) {
      const cand = (resList[k]?.transcript || "").trim();
      if (cand && commandHint.test(cand) && !commandHint.test(best)) {
        best = cand;
        break;
      }
    }
    return best;
  };

  const startBrowserMic = useCallback(() => {
    if (typeof window === "undefined") return;
    const SpeechRec = (window as any).SpeechRecognition || (window as any).webkitSpeechRecognition;
    if (!SpeechRec) {
      setReply("Browser microphone SpeechRecognition is unavailable here; type your command below, Boss.");
      return;
    }
    if (recRef.current) {
      stopBrowserMic();
      return;
    }
    stopWakeListener();
    if ("speechSynthesis" in window) {
      window.speechSynthesis.cancel();
    }
    finalBufferRef.current = "";
    const rec = new SpeechRec();
    rec.lang = sttLangRef.current;
    rec.continuous = true;
    rec.interimResults = true;
    rec.maxAlternatives = 3;
    recRef.current = rec;
    rec.onstart = () => setMicActive(true);
    rec.onend = () => {
      if (silenceCommitTimerRef.current !== null) {
        window.clearTimeout(silenceCommitTimerRef.current);
        silenceCommitTimerRef.current = null;
      }
      const leftover = finalBufferRef.current.trim();
      finalBufferRef.current = "";
      recRef.current = null;
      setMicActive(false);
      if (leftover) {
        lastInputWasVoiceRef.current = true;
        setTranscript(leftover);
        void sendCommandText(leftover, true);
      }
    };
    rec.onerror = (err: any) => {
      if (silenceCommitTimerRef.current !== null) {
        window.clearTimeout(silenceCommitTimerRef.current);
        silenceCommitTimerRef.current = null;
      }
      finalBufferRef.current = "";
      recRef.current = null;
      setMicActive(false);
      if (err?.error === "not-allowed") {
        activeConversationRef.current = false;
        setWakeEnabled(false);
        wakeEnabledRef.current = false;
        setReply("Microphone permission was blocked by the browser, Boss. Allow mic access and try again.");
      } else if (err?.error === "no-speech") {
        // Allow brief thinking pause once; after 2 silent windows return to background wake-word listening
        noSpeechCountRef.current += 1;
        if (noSpeechCountRef.current >= 2) {
          activeConversationRef.current = false;
          noSpeechCountRef.current = 0;
          if (wakeEnabledRef.current && !tabHiddenRef.current) {
            window.setTimeout(() => startWakeListener(), 250);
          }
        } else if (activeConversationRef.current && !tabHiddenRef.current) {
          window.setTimeout(() => startBrowserMic(), 200);
        }
      } else if (err?.error && err.error !== "aborted") {
        setReply(`Microphone error (${err.error}), Boss.`);
      }
    };
    rec.onresult = (e: any) => {
      noSpeechCountRef.current = 0;
      let interim = "";
      for (let i = e.resultIndex; i < e.results.length; i++) {
        const res = e.results[i];
        const chosen = pickBestTranscript(res);
        if (!chosen) continue;
        if (res.isFinal) {
          finalBufferRef.current = `${finalBufferRef.current} ${chosen}`.trim();
        } else {
          interim = `${interim} ${chosen}`.trim();
        }
      }
      const liveText = `${finalBufferRef.current} ${interim}`.trim();
      if (liveText) setTranscript(liveText);

      if (silenceCommitTimerRef.current !== null) {
        window.clearTimeout(silenceCommitTimerRef.current);
      }
      if (finalBufferRef.current || interim) {
        // Adaptive endpointing: give extra time if user pauses mid-clause
        const trailingClause = /\b(?:and|or|but|about|in|of|to|for|with|like|is|are|was|were|the|a|an|which|what|how|who|when|where)$/i.test(
          liveText
        );
        const waitMs = trailingClause ? 1450 : 900;
        silenceCommitTimerRef.current = window.setTimeout(() => {
          const spoken = (finalBufferRef.current || interim).trim();
          finalBufferRef.current = "";
          silenceCommitTimerRef.current = null;
          try {
            rec.stop();
          } catch {
            /* ignore */
          }
          recRef.current = null;
          setMicActive(false);
          if (spoken) {
            // Self-echo guard: ignore if mic picked up ORBIT's own TTS output
            const spLow = spoken.toLowerCase();
            const withinEchoWindow = Date.now() - lastSpokenAtRef.current < 2500;
            if (withinEchoWindow && lastSpokenReplyRef.current && spLow.length > 8 && lastSpokenReplyRef.current.includes(spLow)) {
              if (activeConversationRef.current && !tabHiddenRef.current) startBrowserMic();
              return;
            }
            lastInputWasVoiceRef.current = true;
            setTranscript(spoken);
            void sendCommandText(spoken, true);
          }
        }, waitMs);
      }
    };
    try {
      rec.start();
    } catch {
      recRef.current = null;
      setMicActive(false);
    }
  }, [stopBrowserMic, stopWakeListener]);

  const startWakeListener = useCallback(() => {
    if (typeof window === "undefined" || !wakeEnabledRef.current || tabHiddenRef.current || isSpeakingRef.current) return;
    if (recRef.current || wakeRecRef.current) return;
    const scheduleWakeRetry = (delay = 500) => {
      if (wakeRestartTimerRef.current === null && wakeEnabledRef.current && !recRef.current) {
        wakeRestartTimerRef.current = window.setTimeout(() => {
          wakeRestartTimerRef.current = null;
          startWakeListener();
        }, delay);
      }
    };
    if ("speechSynthesis" in window && window.speechSynthesis.speaking) {
      scheduleWakeRetry(500);
      return;
    }
    const SpeechRec = (window as any).SpeechRecognition || (window as any).webkitSpeechRecognition;
    if (!SpeechRec) return;

    const wakeRec = new SpeechRec();
    wakeRec.lang = sttLangRef.current;
    wakeRec.continuous = true;
    wakeRec.interimResults = true;
    wakeRec.maxAlternatives = 3;
    wakeRecRef.current = wakeRec;

    wakeRec.onstart = () => setWakeListening(true);
    wakeRec.onend = () => {
      wakeRecRef.current = null;
      setWakeListening(false);
      if (wakeEnabledRef.current && !recRef.current) {
        scheduleWakeRetry(450);
      }
    };
    wakeRec.onerror = (err: any) => {
      wakeRecRef.current = null;
      setWakeListening(false);
      if (err?.error === "not-allowed" || err?.error === "service-not-allowed") {
        wakeEnabledRef.current = false;
        setWakeEnabled(false);
        setReply("Microphone permission needed for 'Hey Orbit' wake word, Boss. Click the mic or allow access.");
      } else {
        scheduleWakeRetry(600);
      }
    };
    wakeRec.onresult = async (e: any) => {
      if (isSpeakingRef.current) return;
      for (let i = e.resultIndex; i < e.results.length; i++) {
        const res = e.results[i];
        const raw = (res?.[0]?.transcript || "").trim();
        if (!raw) continue;
        // Match "hey orbit", "yo orbit", "orbit", or common STT variants like "hey or bit"
        const wakeMatch = raw.match(/\b(?:(?:hey|yo)\s+)?(?:orbit|or\s*bit|orvit)\b/i);
        if (!wakeMatch) continue;

        // Wait for final result if user appears to be speaking a longer inline command
        const afterWake = raw.slice((wakeMatch.index ?? 0) + wakeMatch[0].length).replace(/^[,:\s]+/, "").trim();
        if (afterWake && !res.isFinal) {
          continue;
        }

        stopWakeListener();
        activeConversationRef.current = true;
        noSpeechCountRef.current = 0;
        if (sleepingRef.current) {
          try {
            const st = await api.voiceWake();
            setStatus(st);
          } catch {
            /* ignore */
          }
        }

        const isOnlyWakeUp = !afterWake || /^(?:wake\s*up|please|are\s+you\s+there)$/i.test(afterWake);
        if (isOnlyWakeUp) {
          const msg = sleepingRef.current ? "Welcome back, Boss. I'm listening." : "Yes?";
          setReply(msg);
          speakText(msg, () => {
            window.setTimeout(() => {
              if (!recRef.current && !tabHiddenRef.current) startBrowserMic();
            }, 150);
          });
        } else {
          setTranscript(afterWake);
          void sendCommandText(afterWake, true);
        }
        break;
      }
    };

    try {
      wakeRec.start();
    } catch {
      wakeRecRef.current = null;
      setWakeListening(false);
      scheduleWakeRetry(600);
    }
  }, [speakText, startBrowserMic, stopWakeListener]);

  const sendCommandText = async (cmdText: string, viaVoice = false) => {
    const cleanCmd = cmdText.trim();
    if (!cleanCmd) return;
    const now = Date.now();
    if (
      viaVoice &&
      lastSubmittedRef.current.text.toLowerCase() === cleanCmd.toLowerCase() &&
      now - lastSubmittedRef.current.ts < 1800
    ) {
      console.debug("[ORBIT:DIAG] Ignored duplicate voice request");
      return;
    }
    lastSubmittedRef.current = { text: cleanCmd, ts: now };
    const reqId = ++activeRequestIdRef.current;
    const startedAt = performance.now();
    console.debug(`[ORBIT:DIAG] Request #${reqId} started`);

    lastInputWasVoiceRef.current = viaVoice;
    setBusy(true);
    try {
      const result = await api.voiceCommand(cleanCmd);
      if (reqId !== activeRequestIdRef.current) {
        console.debug(`[ORBIT:DIAG] Request #${reqId} superseded; discarding stale response`);
        return;
      }
      console.debug(`[ORBIT:DIAG] Request #${reqId} completed in ${Math.round(performance.now() - startedAt)}ms`);
      const actionTaken = result.agent?.action_taken || "";
      if (result.exited || actionTaken === "voice_exit") {
        handleExitAssistant();
        setText("");
        return;
      }
      setReply(result.reply);
      const cands = result.agent?.data?.candidates;
      setCandidates(Array.isArray(cands) && (actionTaken === "clarify_content_type" || actionTaken === "clarify_candidate") ? cands : []);
      setConfirmation(result.requires_confirmation ? result.confirmation_token || null : null);
      if (!result.sleeping) {
        const endConv = /\b(?:that'?s\s+all|goodbye|bye|stop\s+listening|never\s*mind)\b/i.test(cmdText);
        if (endConv) {
          activeConversationRef.current = false;
        }
        const shouldReopenMic =
          viaVoice &&
          !endConv &&
          (activeConversationRef.current || Boolean(result.waiting_for_answer) || FOLLOWUP_ACTIONS.has(actionTaken));
        speakText(
          result.reply,
          () => {
            window.setTimeout(() => {
              if (tabHiddenRef.current) return;
              if (shouldReopenMic) {
                if (!recRef.current) startBrowserMic();
              } else if (wakeEnabledRef.current && !recRef.current) {
                startWakeListener();
              }
            }, 150);
          }
        );
      } else {
        activeConversationRef.current = false;
        if (wakeEnabledRef.current && !recRef.current && !tabHiddenRef.current) {
          window.setTimeout(() => startWakeListener(), 250);
        }
      }
      setStatus((prev) =>
        prev
          ? {
              ...prev,
              conversation_state: result.conversation_state ?? prev.conversation_state,
              waiting_for_answer: Boolean(result.waiting_for_answer),
              expected_answer_type: result.expected_answer_type ?? null,
            }
          : prev
      );
      setText("");
    } catch (error) {
      if (reqId === activeRequestIdRef.current) {
        const msg = error instanceof Error ? error.message : "Command failed.";
        if (msg.includes("402") || msg.includes("AI_SUBSCRIPTION_REQUIRED")) {
          setReply("Unlock Orbit AI with a monthly subscription to use AI voice commands. Visit /subscription to subscribe.");
        } else {
          setReply(msg);
        }
      }
    } finally {
      if (reqId === activeRequestIdRef.current) {
        setBusy(false);
      }
    }
  };

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    await sendCommandText(text, false);
  };

  const confirm = async (approved: boolean) => {
    if (!confirmation) return;
    try {
      await api.agentConfirm(confirmation, approved);
      const msg = approved ? "Confirmed and executed, Boss." : "Cancelled, Boss. No changes were made.";
      setReply(msg);
      speakText(msg);
    } catch (error) {
      setReply(error instanceof Error ? error.message : "Could not resolve the pending action.");
    } finally {
      setConfirmation(null);
    }
  };

  const sleeping = status?.state === "SLEEPING";

  useEffect(() => {
    sleepingRef.current = sleeping;
  }, [sleeping]);

  useEffect(() => {
    busyRef.current = busy;
  }, [busy]);

  // Auto-pause mic when user switches to another browser tab; resume when returning to ORBIT
  useEffect(() => {
    if (typeof document === "undefined") return;
    const onVisChange = () => {
      const hidden = document.hidden;
      tabHiddenRef.current = hidden;
      setTabPaused(hidden);
      if (hidden) {
        stopWakeListener();
        stopBrowserMic();
        if (typeof window !== "undefined" && "speechSynthesis" in window) {
          window.speechSynthesis.cancel();
        }
        setSpeaking(false);
      } else if (wakeEnabledRef.current && !recRef.current && !busyRef.current) {
        window.setTimeout(() => startWakeListener(), 250);
      }
    };
    document.addEventListener("visibilitychange", onVisChange);
    return () => document.removeEventListener("visibilitychange", onVisChange);
  }, [startWakeListener, stopBrowserMic, stopWakeListener]);

  // 3-second Mic Watchdog: ensures ORBIT never silently drops listening mid-conversation
  useEffect(() => {
    const watchdog = window.setInterval(() => {
      if (
        !tabHiddenRef.current &&
        wakeEnabledRef.current &&
        !busyRef.current &&
        !recRef.current &&
        !wakeRecRef.current &&
        !(typeof window !== "undefined" && "speechSynthesis" in window && window.speechSynthesis.speaking)
      ) {
        startWakeListener();
      }
    }, 3000);
    return () => window.clearInterval(watchdog);
  }, [startWakeListener]);

  useEffect(() => {
    wakeEnabledRef.current = wakeEnabled;
    if (wakeEnabled && !micActive && !busy && !tabHiddenRef.current) {
      const t = window.setTimeout(() => startWakeListener(), 300);
      return () => window.clearTimeout(t);
    }
    if (!wakeEnabled) {
      stopWakeListener();
    }
  }, [wakeEnabled, micActive, busy, startWakeListener, stopWakeListener]);

  useEffect(() => {
    return () => stopWakeListener();
  }, [stopWakeListener]);

  const bargeIn = () => {
    if (typeof window !== "undefined" && "speechSynthesis" in window) {
      window.speechSynthesis.cancel();
    }
    setSpeaking(false);
    startBrowserMic();
  };

  return (
    <section
      aria-label="ORBIT AI Assistant"
      className="fixed bottom-4 right-4 z-40 w-[min(390px,calc(100vw-2rem))] rounded-2xl bg-slate-950/90 backdrop-blur-xl border border-cyan-400/30 shadow-[0_0_40px_rgba(34,211,238,0.18)] p-3.5"
    >
      <div className="flex items-center justify-between gap-2 pb-2 border-b border-cyan-500/15">
        <div className="flex items-center gap-2.5">
          {/* Realistic Multi-Ring ORBIT Core */}
          <button
            type="button"
            onClick={bargeIn}
            title="Tap core to speak or interrupt ORBIT"
            className="relative w-9 h-9 flex items-center justify-center shrink-0"
          >
            <div
              className={`absolute inset-0 rounded-full border border-dashed ${
                tabPaused || sleeping
                  ? "border-slate-600/50"
                  : micActive
                  ? "border-cyan-300 animate-spin"
                  : "border-cyan-400/60 animate-[spin_10s_linear_infinite]"
              }`}
            />
            <div
              className={`absolute inset-1 rounded-full border ${
                tabPaused || sleeping
                  ? "border-slate-700"
                  : speaking
                  ? "border-emerald-400 animate-ping"
                  : micActive
                  ? "border-cyan-300 animate-pulse"
                  : "border-cyan-500/40"
              }`}
            />
            <div
              className={`w-3 h-3 rounded-full shadow-[0_0_12px_currentColor] ${
                tabPaused || sleeping
                  ? "bg-slate-500 text-slate-500"
                  : speaking
                  ? "bg-emerald-400 text-emerald-400"
                  : "bg-cyan-400 text-cyan-400"
              }`}
            />
          </button>
          <div>
            <div className="text-xs font-bold tracking-widest text-white flex items-center gap-1.5">
              ORBIT <span className="text-[9px] font-normal text-cyan-400/70">OS</span>
              <span
                className={`rounded px-1.5 py-0.5 text-[10px] font-medium ${
                  tabPaused
                    ? "bg-slate-800 text-amber-300"
                    : sleeping
                    ? "bg-slate-800 text-slate-400"
                    : busy
                    ? "bg-amber-500/20 text-amber-300"
                    : speaking
                    ? "bg-emerald-500/20 text-emerald-300"
                    : status?.waiting_for_answer
                    ? "bg-cyan-500/25 text-cyan-200 animate-pulse"
                    : status?.hardware_listening || micActive || wakeListening
                    ? "bg-cyan-500/20 text-cyan-300"
                    : "bg-blue-500/20 text-blue-300"
                }`}
              >
                {tabPaused
                  ? "PAUSED (TAB HIDDEN)"
                  : sleeping
                  ? wakeListening
                    ? "SLEEPING (HEY ORBIT)"
                    : "SLEEPING"
                  : busy
                  ? "THINKING"
                  : speaking
                  ? "SPEAKING"
                  : status?.waiting_for_answer
                  ? "WAITING FOR YOUR ANSWER"
                  : status?.hardware_listening || micActive
                  ? "LISTENING"
                  : wakeListening
                  ? "HEY ORBIT READY"
                  : "READY"}
              </span>
            </div>
            {(micActive || speaking || wakeListening) && !tabPaused && (
              <div className="mt-1 flex items-center gap-0.5 h-2">
                {[1, 2, 3, 4, 5].map((bar) => (
                  <span
                    key={bar}
                    className={`w-0.5 rounded-full transition-all ${
                      speaking
                        ? "bg-emerald-400 animate-pulse h-2"
                        : micActive
                        ? "bg-cyan-300 animate-bounce h-2"
                        : "bg-cyan-500/50 h-1"
                    }`}
                    style={{ animationDelay: `${bar * 80}ms` }}
                  />
                ))}
              </div>
            )}
          </div>
        </div>
        <div className="flex items-center gap-1">
          <button
            type="button"
            onClick={() => {
              const order: Array<"en-IN" | "en-US" | "hi-IN"> = ["en-IN", "en-US", "hi-IN"];
              const next = order[(order.indexOf(sttLang) + 1) % order.length];
              sttLangRef.current = next;
              setSttLang(next);
              stopWakeListener();
              if (wakeEnabledRef.current && !recRef.current && !tabHiddenRef.current) {
                window.setTimeout(() => startWakeListener(), 200);
              }
            }}
            className="rounded-lg px-1.5 py-1 text-[9px] font-semibold border border-cyan-500/25 text-cyan-300 hover:bg-cyan-500/15"
            title="Switch speech recognition accent/language (EN-IN / EN-US / HI-IN)"
          >
            {sttLang.toUpperCase()}
          </button>
          <button
            type="button"
            onClick={() => setSpeakOut((v) => !v)}
            className="rounded-lg p-1.5 text-slate-300 hover:bg-slate-800/80"
            title={speakOut ? "Mute voice output" : "Enable voice output"}
          >
            {speakOut ? <Volume2 className="h-3.5 w-3.5 text-cyan-300" /> : <VolumeX className="h-3.5 w-3.5 text-slate-500" />}
          </button>
          <button
            type="button"
            onClick={startBrowserMic}
            disabled={sleeping}
            className={`rounded-lg p-1.5 transition-colors ${
              micActive ? "bg-cyan-500/30 text-cyan-200" : "text-slate-300 hover:bg-slate-800/80"
            } disabled:opacity-40`}
            title="Speak to ORBIT"
          >
            {micActive ? <Mic className="h-3.5 w-3.5 text-cyan-300" /> : <MicOff className="h-3.5 w-3.5" />}
          </button>
          <button
            type="button"
            onClick={() => void handleNewConversation()}
            title="Start a new conversation without deleting library data"
            className="flex items-center gap-1 rounded-full px-2 py-1 text-[10px] font-medium border border-cyan-500/20 bg-slate-900 text-cyan-200 hover:bg-cyan-500/15"
          >
            <RotateCcw className="h-3 w-3" />
            New Chat
          </button>
          <button
            type="button"
            onClick={toggleSleep}
            className="rounded-lg px-2 py-1 text-[10px] font-medium border border-cyan-500/30 text-cyan-200 hover:bg-cyan-500/15 flex items-center gap-1"
            title={sleeping ? "Wake ORBIT" : "Put ORBIT to sleep"}
          >
            {sleeping ? <Sun className="h-3 w-3" /> : <Moon className="h-3 w-3" />}
            {sleeping ? "Wake" : "Sleep"}
          </button>
        </div>
      </div>

      {transcript && <p className="mt-2 text-[11px] text-slate-400 truncate">Boss: {transcript}</p>}
      {reply && (
        <p className="mt-2 rounded-lg bg-slate-950/70 border border-cyan-500/15 px-2.5 py-2 text-xs text-slate-100 leading-relaxed">
          {reply}
        </p>
      )}

      {candidates.length > 0 && (
        <div className="mt-2 grid grid-cols-2 gap-1.5 max-h-40 overflow-y-auto">
          {candidates.slice(0, 4).map((c: any, idx: number) => (
            <button
              key={`${c.external_id || idx}-${c.media_type}`}
              type="button"
              onClick={() => void sendCommandText(c.media_type === "movie" ? "movie" : c.media_type === "series" ? "series" : String(c.release_year || idx + 1))}
              className="flex items-center gap-2 p-1.5 rounded-lg bg-slate-900/90 border border-cyan-500/25 hover:border-cyan-400 text-left"
            >
              {c.poster_url && (
                <img src={c.poster_url} alt={c.title} className="w-8 h-11 object-cover rounded shrink-0" />
              )}
              <div className="min-w-0">
                <div className="text-[11px] font-semibold text-white truncate">{c.title}</div>
                <div className="text-[10px] text-cyan-300 uppercase">{c.media_type} {c.release_year ? `• ${c.release_year}` : ""}</div>
              </div>
            </button>
          ))}
        </div>
      )}

      {confirmation && (
        <div className="mt-2 flex gap-2">
          <button
            type="button"
            onClick={() => confirm(true)}
            className="flex-1 rounded-lg bg-rose-600/90 hover:bg-rose-500 px-2 py-1 text-xs font-medium text-white"
          >
            Confirm
          </button>
          <button
            type="button"
            onClick={() => confirm(false)}
            className="flex-1 rounded-lg bg-slate-800 hover:bg-slate-700 px-2 py-1 text-xs text-slate-200"
          >
            Cancel
          </button>
        </div>
      )}

      {!sleeping && (
        <div className="mt-2 flex flex-wrap gap-1.5">
          {[
            { label: "Pick Tonight", cmd: "What should I watch tonight?" },
            { label: "Recommend", cmd: "Give me one recommendation to watch" },
            { label: "Analytics", cmd: "How many hours have I spent watching?" },
          ].map((chip) => (
            <button
              key={chip.label}
              type="button"
              disabled={busy}
              onClick={() => void sendCommandText(chip.cmd, false)}
              className="rounded-full border border-cyan-500/25 bg-cyan-950/40 px-2.5 py-0.5 text-[10px] text-cyan-200 hover:bg-cyan-500/20 disabled:opacity-40 transition-colors"
            >
              {chip.label}
            </button>
          ))}
        </div>
      )}

      <form onSubmit={submit} className="mt-2.5 flex gap-1.5">
        <input
          value={text}
          onChange={(e) => setText(e.target.value)}
          placeholder={sleeping ? "Say 'Yo ORBIT, wake up'..." : "Talk to ORBIT (EN / Hindi / Hinglish)..."}
          className="min-w-0 flex-1 rounded-lg border border-cyan-500/20 bg-slate-950/80 px-2.5 py-1.5 text-xs text-white placeholder-slate-500 focus:border-cyan-400 focus:outline-none"
        />
        <button
          type="submit"
          disabled={busy || !text.trim()}
          aria-label="Send ORBIT command"
          className="rounded-lg bg-cyan-600 hover:bg-cyan-500 px-2.5 py-1.5 text-white disabled:opacity-40 transition-colors"
        >
          <Send className="h-3.5 w-3.5" />
        </button>
      </form>
    </section>
  );
}
