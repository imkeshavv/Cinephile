"use client";
import { FormEvent, useCallback, useEffect, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { Mic, MicOff, Moon, Send, Sun, Volume2, VolumeX } from "lucide-react";
import { api, getStoredSession } from "@/lib/api";
import { getLockedVoice, getPersistedVoiceLang, setPersistedVoiceLang, speakOrbit, stopOrbitSpeech } from "@/lib/voiceConfig";

export type OrbitUiState =
  | "IDLE"
  | "LISTENING_FOR_WAKE_WORD"
  | "ACTIVE_LISTENING"
  | "PROCESSING"
  | "SPEAKING"
  | "STOPPING"
  | "CLOSED"
  | "ERROR";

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

const EXIT_COMMAND_RE =
  /^(?:(?:yo|hey|hi|hello|ok|okay)\s+orbit[,:\s]+)?(?:exit(?:\s+orbit)?|quit|leave|be\s+quiet|quiet|go\s+to\s+sleep|sleep|cancel(?:\s+everything)?|stop(?:\s+listening|\s+orbit|\s+everything)?|close\s+(?:voice\s+)?(?:assistant|orbit)|end\s+(?:conversation|session)|turn\s+off\s+orbit|shut\s+down\s+orbit)[.!?]*$/i;

const WAKE_PHRASE_RE = /\b(?:(?:hey|yo|hi|ok|okay)\s+)?(?:orbit|or\s*bit)\b/i;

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
  "delete_title",
  "delete_titles_bulk",
  "delete_clarify_franchise",
]);

export function VoiceAssistant() {
  const router = useRouter();
  const [uiState, setUiState] = useState<OrbitUiState>("IDLE");
  const uiStateRef = useRef<OrbitUiState>("IDLE");
  const setOrbitState = useCallback((next: OrbitUiState) => {
    uiStateRef.current = next;
    setUiState(next);
  }, []);

  const [status, setStatus] = useState<Status | null>(null);
  const [text, setText] = useState("");
  const [reply, setReply] = useState("ORBIT READY. Say 'Hey Orbit' or type a command.");
  const [transcript, setTranscript] = useState("");
  const [busy, setBusy] = useState(false);
  const [speakOut, setSpeakOut] = useState(true);
  const [micActive, setMicActive] = useState(false);
  const [wakeListening, setWakeListening] = useState(false);
  const [wakeEnabled, setWakeEnabled] = useState(true);
  const [tabPaused, setTabPaused] = useState(false);
  const [speaking, setSpeaking] = useState(false);
  const [sttLang, setSttLang] = useState<"en-IN" | "en-US" | "hi-IN">(() => {
    const saved = getPersistedVoiceLang();
    return saved === "en-IN" || saved === "hi-IN" ? saved : "en-US";
  });
  const [candidates, setCandidates] = useState<any[]>([]);
  const [confirmation, setConfirmation] = useState<string | null>(null);

  const sttLangRef = useRef<"en-IN" | "en-US" | "hi-IN">(sttLang);
  const abortControllerRef = useRef<AbortController | null>(null);
  const cancelSpeechRef = useRef<(() => void) | null>(null);
  const silenceCommitTimerRef = useRef<number | null>(null);
  const finalBufferRef = useRef("");
  const activeConversationRef = useRef(false);
  const noSpeechCountRef = useRef(0);
  const lastSpokenReplyRef = useRef("");
  const lastSpokenAtRef = useRef(0);
  const lastEvent = useRef<string | undefined>();
  const wsRef = useRef<WebSocket | null>(null);
  const recRef = useRef<any>(null);
  const wakeRecRef = useRef<any>(null);
  const wakeRestartTimerRef = useRef<number | null>(null);
  const lastInputWasVoiceRef = useRef(false);
  const sleepingRef = useRef(false);
  const wakeEnabledRef = useRef(true);
  const hardwareListeningRef = useRef(false);
  const tabHiddenRef = useRef(false);
  const isSpeakingRef = useRef(false);
  const busyRef = useRef(false);
  const micStartingRef = useRef(false);
  const wakeTriggeredRef = useRef(false);
  const wakeCommandTimerRef = useRef<number | null>(null);
  const hasUserGestureRef = useRef(false);
  const activeRequestIdRef = useRef(0);
  const sessionEpochRef = useRef(0);
  const lastSubmittedRef = useRef<{ text: string; ts: number }>({ text: "", ts: 0 });

  const stopWakeListener = useCallback(() => {
    if (wakeRestartTimerRef.current !== null) {
      window.clearTimeout(wakeRestartTimerRef.current);
      wakeRestartTimerRef.current = null;
    }
    if (wakeCommandTimerRef.current !== null) {
      window.clearTimeout(wakeCommandTimerRef.current);
      wakeCommandTimerRef.current = null;
    }
    try {
      wakeRecRef.current?.abort?.();
    } catch {
      /* ignore */
    }
    wakeRecRef.current = null;
    wakeTriggeredRef.current = false;
    setWakeListening(false);
  }, []);

  const stopBrowserMic = useCallback(() => {
    if (silenceCommitTimerRef.current !== null) {
      window.clearTimeout(silenceCommitTimerRef.current);
      silenceCommitTimerRef.current = null;
    }
    try {
      recRef.current?.abort?.();
    } catch {
      /* ignore */
    }
    recRef.current = null;
    setMicActive(false);
    console.info("[ORBIT:WAKE] MICROPHONE_STOPPED");
  }, []);

  const speakText = useCallback(
    (msg: string, epochAtStart: number, onDone?: () => void) => {
      if (!speakOut || !msg || typeof window === "undefined" || epochAtStart !== sessionEpochRef.current) {
        onDone?.();
        return;
      }
      stopBrowserMic();
      stopWakeListener();
      isSpeakingRef.current = true;
      setSpeaking(true);
      setOrbitState("SPEAKING");
      console.info("[ORBIT:WAKE] TTS_STARTED");

      lastSpokenReplyRef.current = msg.toLowerCase();
      lastSpokenAtRef.current = Date.now();
      cancelSpeechRef.current?.();
      cancelSpeechRef.current = speakOrbit(msg, {
        lang: sttLangRef.current,
        onEnd: () => {
          cancelSpeechRef.current = null;
          isSpeakingRef.current = false;
          lastSpokenAtRef.current = Date.now();
          setSpeaking(false);
          if (epochAtStart === sessionEpochRef.current && uiStateRef.current === "SPEAKING") {
            setOrbitState("IDLE");
          }
          console.info("[ORBIT:WAKE] TTS_COMPLETED");
          onDone?.();
        },
      });
    },
    [setOrbitState, speakOut, stopBrowserMic, stopWakeListener]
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

  const startWakeListenerRef = useRef<() => void>(() => {});

  const handleExitAssistant = useCallback(
    async (notifyBackend = true) => {
      setOrbitState("STOPPING");
      sessionEpochRef.current += 1;
      activeRequestIdRef.current += 1;
      abortControllerRef.current?.abort();
      abortControllerRef.current = null;
      activeConversationRef.current = false;
      finalBufferRef.current = "";
      noSpeechCountRef.current = 0;
      sleepingRef.current = false;
      isSpeakingRef.current = false;
      lastSubmittedRef.current = { text: "", ts: 0 };

      cancelSpeechRef.current?.();
      cancelSpeechRef.current = null;
      stopOrbitSpeech();
      stopBrowserMic();
      stopWakeListener();

      busyRef.current = false;
      setBusy(false);
      setSpeaking(false);
      setTranscript("");
      setCandidates([]);
      setConfirmation(null);
      setText("");
      setReply("ORBIT stopped. Say 'Hey Orbit' to activate again.");

      if (notifyBackend) {
        try {
          await api.voiceExit();
        } catch {
          /* ignore */
        }
      }

      setStatus((prev) =>
        prev
          ? {
              ...prev,
              state: "CLOSED",
              sleeping: false,
              waiting_for_answer: false,
              expected_answer_type: null,
            }
          : prev
      );
      setOrbitState("CLOSED");

      // Require a fresh wake-word activation to start again (do not auto-open active mic)
      if (wakeEnabledRef.current && !hardwareListeningRef.current && !tabHiddenRef.current) {
        window.setTimeout(() => {
          console.info("[ORBIT:WAKE] WAKE_LISTENER_RESTARTED");
          startWakeListenerRef.current();
        }, 400);
      }
    },
    [setOrbitState, stopBrowserMic, stopWakeListener]
  );

  useEffect(() => {
    let active = true;
    const session = getStoredSession();
    getLockedVoice(sttLangRef.current);
    const initialize = async () => {
      try {
        const st = await api.voiceActivate();
        if (active) {
          setStatus(st);
          hardwareListeningRef.current = Boolean(st?.hardware_listening);
          if (st?.hardware_listening) {
            console.info("[ORBIT:WAKE] WAKE_ENGINE_READY (backend hardware listener active)");
          }
        }
      } catch {
        if (active) {
          hardwareListeningRef.current = false;
          setStatus({
            name: "ORBIT",
            state: "IDLE_READY",
            wake_phrase: "Hey Orbit",
            engine_ready: false,
            missing_components: [],
            error: null,
          });
        }
      }
      if (active && wakeEnabledRef.current && !hardwareListeningRef.current && !tabHiddenRef.current) {
        window.setTimeout(() => startWakeListenerRef.current(), 350);
      }
    };
    void initialize();

    let ws: WebSocket | null = null;
    try {
      ws = new WebSocket(api.wsUrl(session?.token));
      wsRef.current = ws;
      ws.onmessage = (ev) => {
        try {
          const msg = JSON.parse(ev.data);
          if (msg.type === "orbit_status" && active) {
            setStatus(msg.payload);
            hardwareListeningRef.current = Boolean(msg.payload?.hardware_listening);
            sleepingRef.current = Boolean(msg.payload?.sleeping);
          }
        } catch {
          /* ignore */
        }
      };
    } catch {
      /* fallback to polling */
    }

    const timer = window.setInterval(async () => {
      try {
        const res = await api.voiceEvents(lastEvent.current);
        for (const event of res.events || []) {
          lastEvent.current = event.id;
          if (event.kind === "frontend_command") execute(event.payload);
          if (event.kind === "assistant_exit") void handleExitAssistant(false);
          if (event.kind === "transcription") setTranscript(event.payload.text || "");
          if (event.kind === "assistant_response") {
            setReply(event.payload.text || "");
            if (event.payload.requires_confirmation) setConfirmation(event.payload.confirmation_token || null);
          }
        }
      } catch {
        /* backend may still be starting */
      }
    }, 1800);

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
      stopBrowserMic();
      stopWakeListener();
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
    };
  }, [execute, handleExitAssistant, stopBrowserMic, stopWakeListener]);

  const pickBestTranscript = (resList: any): string => {
    if (!resList || !resList.length) return "";
    const commandHint =
      /\b(orbit|add|remove|delete|watched|watchlist|pending|yes|no|haan|nahi|season|rate|recommend|exit|abort|cancel|stop)\b/i;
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

  const sendCommandTextRef = useRef<(cmdText: string, viaVoice?: boolean) => Promise<void>>(async () => {});

  const startBrowserMic = useCallback(() => {
    if (typeof window === "undefined") return;
    const SpeechRec = (window as any).SpeechRecognition || (window as any).webkitSpeechRecognition;
    if (!SpeechRec) {
      setReply("Browser microphone SpeechRecognition is unavailable here; type your command below, Boss.");
      setOrbitState("ERROR");
      return;
    }
    if (recRef.current) {
      stopBrowserMic();
      setOrbitState("IDLE");
      if (wakeEnabledRef.current && !hardwareListeningRef.current && !tabHiddenRef.current) {
        window.setTimeout(() => startWakeListenerRef.current(), 250);
      }
      return;
    }
    micStartingRef.current = true;
    stopWakeListener();
    cancelSpeechRef.current?.();
    cancelSpeechRef.current = null;
    stopOrbitSpeech();
    isSpeakingRef.current = false;
    finalBufferRef.current = "";
    setTranscript("");

    const rec = new SpeechRec();
    rec.lang = sttLangRef.current;
    rec.continuous = true;
    rec.interimResults = true;
    rec.maxAlternatives = 3;
    recRef.current = rec;

    rec.onstart = () => {
      micStartingRef.current = false;
      setMicActive(true);
      setOrbitState("ACTIVE_LISTENING");
      console.info("[ORBIT:WAKE] MICROPHONE_STARTED STT_STARTED");
    };
    rec.onend = () => {
      micStartingRef.current = false;
      if (silenceCommitTimerRef.current !== null) {
        window.clearTimeout(silenceCommitTimerRef.current);
        silenceCommitTimerRef.current = null;
      }
      const leftover = finalBufferRef.current.trim();
      finalBufferRef.current = "";
      recRef.current = null;
      setMicActive(false);
      console.info("[ORBIT:WAKE] MICROPHONE_STOPPED STT_COMPLETED");
      if (leftover) {
        lastInputWasVoiceRef.current = true;
        setTranscript(leftover);
        void sendCommandTextRef.current(leftover, true);
      } else if (uiStateRef.current === "ACTIVE_LISTENING") {
        setOrbitState("IDLE");
        if (wakeEnabledRef.current && !hardwareListeningRef.current && !tabHiddenRef.current) {
          window.setTimeout(() => {
            console.info("[ORBIT:WAKE] WAKE_LISTENER_RESTARTED");
            startWakeListenerRef.current();
          }, 250);
        }
      }
    };
    rec.onerror = (err: any) => {
      micStartingRef.current = false;
      if (silenceCommitTimerRef.current !== null) {
        window.clearTimeout(silenceCommitTimerRef.current);
        silenceCommitTimerRef.current = null;
      }
      finalBufferRef.current = "";
      recRef.current = null;
      setMicActive(false);
      if (err?.error === "not-allowed" || err?.error === "service-not-allowed") {
        console.warn("[ORBIT:WAKE] MICROPHONE_PERMISSION_DENIED");
        activeConversationRef.current = false;
        setWakeEnabled(false);
        wakeEnabledRef.current = false;
        setOrbitState("ERROR");
        setReply("Microphone permission was blocked by the browser, Boss. Allow mic access and try again.");
      } else if (err?.error === "no-speech") {
        noSpeechCountRef.current += 1;
        if (noSpeechCountRef.current >= 2) {
          activeConversationRef.current = false;
          noSpeechCountRef.current = 0;
          setOrbitState("IDLE");
          if (wakeEnabledRef.current && !hardwareListeningRef.current && !tabHiddenRef.current) {
            window.setTimeout(() => startWakeListenerRef.current(), 250);
          }
        } else if (activeConversationRef.current && !tabHiddenRef.current) {
          window.setTimeout(() => startBrowserMic(), 200);
        } else {
          setOrbitState("IDLE");
        }
      } else if (err?.error === "audio-capture") {
        console.warn("[ORBIT:WAKE] MICROPHONE_NOT_FOUND");
        activeConversationRef.current = false;
        setWakeEnabled(false);
        wakeEnabledRef.current = false;
        setOrbitState("ERROR");
        setReply("No microphone detected. Check your audio input device and permissions.");
      } else if (err?.error && err.error !== "aborted") {
        setOrbitState("ERROR");
        setReply(`Microphone error (${err.error}), Boss.`);
      }
    };
    rec.onresult = (e: any) => {
      noSpeechCountRef.current = 0;
      console.info("[ORBIT:WAKE] AUDIO_STREAM_RECEIVED");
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

      if (liveText && EXIT_COMMAND_RE.test(liveText)) {
        finalBufferRef.current = "";
        void handleExitAssistant(true);
        return;
      }

      if (silenceCommitTimerRef.current !== null) {
        window.clearTimeout(silenceCommitTimerRef.current);
      }
      if (finalBufferRef.current || interim) {
        const trailingClause =
          /\b(?:and|or|but|about|in|of|to|for|with|like|is|are|was|were|the|a|an|which|what|how|who|when|where)$/i.test(
            liveText
          );
        const waitMs = trailingClause ? 1350 : 850;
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
            const spLow = spoken.toLowerCase();
            const withinEchoWindow = Date.now() - lastSpokenAtRef.current < 2500;
            if (
              withinEchoWindow &&
              lastSpokenReplyRef.current &&
              spLow.length > 8 &&
              lastSpokenReplyRef.current.includes(spLow)
            ) {
              if (activeConversationRef.current && !tabHiddenRef.current) startBrowserMic();
              return;
            }
            lastInputWasVoiceRef.current = true;
            setTranscript(spoken);
            void sendCommandTextRef.current(spoken, true);
          }
        }, waitMs);
      }
    };

    window.setTimeout(() => {
      try {
        rec.start();
      } catch {
        micStartingRef.current = false;
        recRef.current = null;
        setMicActive(false);
      }
    }, 180);
  }, [handleExitAssistant, setOrbitState, stopBrowserMic, stopWakeListener]);

  const startWakeListener = useCallback(() => {
    if (
      typeof window === "undefined" ||
      !wakeEnabledRef.current ||
      hardwareListeningRef.current ||
      tabHiddenRef.current ||
      isSpeakingRef.current ||
      micStartingRef.current
    ) {
      return;
    }
    if (
      uiStateRef.current === "ACTIVE_LISTENING" ||
      uiStateRef.current === "PROCESSING" ||
      uiStateRef.current === "SPEAKING"
    ) {
      return;
    }
    if (recRef.current || wakeRecRef.current) return;

    const scheduleWakeRetry = (delay = 550) => {
      if (
        wakeRestartTimerRef.current === null &&
        wakeEnabledRef.current &&
        !hardwareListeningRef.current &&
        !recRef.current &&
        !micStartingRef.current &&
        !tabHiddenRef.current &&
        !isSpeakingRef.current &&
        uiStateRef.current !== "ACTIVE_LISTENING" &&
        uiStateRef.current !== "PROCESSING" &&
        uiStateRef.current !== "SPEAKING"
      ) {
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
    if (!SpeechRec) {
      console.warn("[ORBIT:WAKE] WAKE_ENGINE_FAILED (SpeechRecognition unavailable)");
      setOrbitState("ERROR");
      setReply("Speech recognition is not supported in this browser. Use Chrome or Edge, or type your command below.");
      return;
    }

    console.info("[ORBIT:WAKE] WAKE_ENGINE_INITIALIZING");
    wakeTriggeredRef.current = false;
    const wakeRec = new SpeechRec();
    wakeRec.lang = sttLangRef.current;
    wakeRec.continuous = true;
    wakeRec.interimResults = true;
    wakeRec.maxAlternatives = 3;
    wakeRecRef.current = wakeRec;

    wakeRec.onstart = () => {
      setWakeListening(true);
      if (uiStateRef.current === "IDLE" || uiStateRef.current === "CLOSED" || uiStateRef.current === "ERROR") {
        setOrbitState("LISTENING_FOR_WAKE_WORD");
      }
      console.info("[ORBIT:WAKE] WAKE_ENGINE_READY MICROPHONE_PERMISSION_GRANTED MICROPHONE_STARTED");
    };
    wakeRec.onend = () => {
      wakeRecRef.current = null;
      setWakeListening(false);
      console.info("[ORBIT:WAKE] MICROPHONE_STOPPED");
      if (
        wakeEnabledRef.current &&
        !hardwareListeningRef.current &&
        !recRef.current &&
        !micStartingRef.current &&
        !tabHiddenRef.current &&
        !isSpeakingRef.current &&
        uiStateRef.current !== "ACTIVE_LISTENING" &&
        uiStateRef.current !== "PROCESSING" &&
        uiStateRef.current !== "SPEAKING"
      ) {
        scheduleWakeRetry(450);
      }
    };
    wakeRec.onerror = (err: any) => {
      wakeRecRef.current = null;
      setWakeListening(false);
      if (err?.error === "not-allowed" || err?.error === "service-not-allowed") {
        console.warn("[ORBIT:WAKE] MICROPHONE_PERMISSION_DENIED WAKE_ENGINE_FAILED");
        if (!hasUserGestureRef.current) {
          // Browser blocked auto-start before user gesture; keep wake enabled so first click/tap starts it
          setOrbitState("IDLE");
          setReply("Tap anywhere or click the mic to activate 'Hey Orbit' voice listening.");
        } else {
          wakeEnabledRef.current = false;
          setWakeEnabled(false);
          setOrbitState("ERROR");
          setReply("Microphone permission denied. Allow microphone access in browser settings and click the mic.");
        }
      } else if (err?.error === "audio-capture") {
        console.warn("[ORBIT:WAKE] MICROPHONE_NOT_FOUND");
        wakeEnabledRef.current = false;
        setWakeEnabled(false);
        setOrbitState("ERROR");
        setReply("No microphone detected. Check your audio input device.");
      } else if (err?.error !== "aborted") {
        console.warn("[ORBIT:WAKE] WAKE_ENGINE_FAILED error=", err?.error);
        scheduleWakeRetry(650);
      }
    };
    wakeRec.onresult = async (e: any) => {
      if (isSpeakingRef.current || wakeTriggeredRef.current) return;
      console.info("[ORBIT:WAKE] AUDIO_STREAM_RECEIVED");

      const triggerWakeActivation = async (afterWake: string, conf: number) => {
        if (wakeTriggeredRef.current) return;
        wakeTriggeredRef.current = true;
        if (wakeCommandTimerRef.current !== null) {
          window.clearTimeout(wakeCommandTimerRef.current);
          wakeCommandTimerRef.current = null;
        }
        console.info(`[ORBIT:WAKE] WAKE_PHRASE_DETECTED WAKE_CONFIDENCE=${conf.toFixed(2)}`);
        micStartingRef.current = true;
        stopWakeListener();
        setOrbitState("ACTIVE_LISTENING");
        console.info("[ORBIT:WAKE] ORBIT_ACTIVATED");
        activeConversationRef.current = true;
        noSpeechCountRef.current = 0;

        if (sleepingRef.current) {
          try {
            const st = await api.voiceWake();
            setStatus(st);
            sleepingRef.current = false;
          } catch {
            /* ignore */
          }
        }

        const isOnlyWakeUp = !afterWake || /^(?:wake\s*up|please|are\s+you\s+there)$/i.test(afterWake);
        if (isOnlyWakeUp) {
          const epoch = sessionEpochRef.current;
          const msg = sleepingRef.current ? "Welcome back, Boss. I'm listening." : "Yes?";
          setReply(msg);
          speakText(msg, epoch, () => {
            window.setTimeout(() => {
              if (epoch === sessionEpochRef.current && !recRef.current && !tabHiddenRef.current) {
                startBrowserMic();
              } else {
                micStartingRef.current = false;
              }
            }, 150);
          });
        } else {
          micStartingRef.current = false;
          setTranscript(afterWake);
          void sendCommandTextRef.current(afterWake, true);
        }
      };

      for (let i = e.resultIndex; i < e.results.length; i++) {
        const res = e.results[i];
        let matchedRaw = "";
        let wakeMatch: RegExpMatchArray | null = null;
        let conf = 0.0;
        for (let alt = 0; alt < Math.min(3, res.length); alt++) {
          const cand = (res?.[alt]?.transcript || "").trim();
          if (!cand) continue;
          const m = cand.match(WAKE_PHRASE_RE);
          if (m) {
            matchedRaw = cand;
            wakeMatch = m;
            conf = Number(res?.[alt]?.confidence ?? 0.85);
            break;
          }
        }
        if (!wakeMatch || !matchedRaw) continue;

        const afterWake = matchedRaw
          .slice((wakeMatch.index ?? 0) + wakeMatch[0].length)
          .replace(/^[,:\s]+/, "")
          .trim();

        if (afterWake && !res.isFinal) {
          if (wakeCommandTimerRef.current !== null) {
            window.clearTimeout(wakeCommandTimerRef.current);
          }
          wakeCommandTimerRef.current = window.setTimeout(() => {
            wakeCommandTimerRef.current = null;
            void triggerWakeActivation(afterWake, conf);
          }, 650);
          continue;
        }

        await triggerWakeActivation(afterWake, conf);
        break;
      }
    };

    try {
      wakeRec.start();
    } catch {
      wakeRecRef.current = null;
      setWakeListening(false);
    }
  }, [setOrbitState, speakText, startBrowserMic, stopWakeListener]);

  startWakeListenerRef.current = startWakeListener;

  useEffect(() => {
    const onVisibility = () => {
      const hidden = document.visibilityState !== "visible";
      tabHiddenRef.current = hidden;
      setTabPaused(hidden);
      if (hidden) {
        stopBrowserMic();
        stopWakeListener();
      } else if (wakeEnabledRef.current && !hardwareListeningRef.current && !recRef.current && !isSpeakingRef.current) {
        window.setTimeout(() => {
          console.info("[ORBIT:WAKE] WAKE_LISTENER_RESTARTED");
          startWakeListener();
        }, 300);
      }
    };
    const onUserGesture = () => {
      hasUserGestureRef.current = true;
      if (
        wakeEnabledRef.current &&
        !hardwareListeningRef.current &&
        !recRef.current &&
        !wakeRecRef.current &&
        !micStartingRef.current &&
        !tabHiddenRef.current &&
        !isSpeakingRef.current
      ) {
        startWakeListener();
      }
    };
    document.addEventListener("visibilitychange", onVisibility);
    window.addEventListener("pointerdown", onUserGesture, { passive: true });
    return () => {
      document.removeEventListener("visibilitychange", onVisibility);
      window.removeEventListener("pointerdown", onUserGesture);
    };
  }, [startWakeListener, stopBrowserMic, stopWakeListener]);

  const sendCommandText = useCallback(
    async (cmdText: string, viaVoice = false) => {
      const cleanCmd = cmdText.trim();
      if (!cleanCmd) return;

      if (EXIT_COMMAND_RE.test(cleanCmd)) {
        await handleExitAssistant(true);
        return;
      }

      const now = Date.now();
      if (
        (busyRef.current && lastSubmittedRef.current.text === cleanCmd.toLowerCase()) ||
        (lastSubmittedRef.current.text === cleanCmd.toLowerCase() && now - lastSubmittedRef.current.ts < 1500)
      ) {
        return;
      }
      lastSubmittedRef.current = { text: cleanCmd.toLowerCase(), ts: now };

      const reqId = ++activeRequestIdRef.current;
      const epochAtStart = sessionEpochRef.current;
      abortControllerRef.current?.abort();
      const controller = new AbortController();
      abortControllerRef.current = controller;

      lastInputWasVoiceRef.current = viaVoice;
      busyRef.current = true;
      setBusy(true);
      setOrbitState("PROCESSING");
      try {
        const result = await api.voiceCommand(cleanCmd, controller.signal);
        if (reqId !== activeRequestIdRef.current || epochAtStart !== sessionEpochRef.current) {
          return;
        }
        const actionTaken = result.agent?.action_taken || "";
        if (result.exited || actionTaken === "voice_exit") {
          await handleExitAssistant(false);
          return;
        }

        setReply(result.reply);
        const cands = result.agent?.data?.candidates;
        setCandidates(
          Array.isArray(cands) &&
            (actionTaken === "clarify_content_type" ||
              actionTaken === "clarify_candidate" ||
              actionTaken === "delete_clarify_franchise" ||
              actionTaken === "delete_title_not_resolved")
            ? cands
            : []
        );
        setConfirmation(result.requires_confirmation ? result.confirmation_token || null : null);

        if (!result.sleeping) {
          const shouldReopenMic =
            viaVoice &&
            (activeConversationRef.current || Boolean(result.waiting_for_answer) || FOLLOWUP_ACTIONS.has(actionTaken));
          speakText(result.reply, epochAtStart, () => {
            window.setTimeout(() => {
              if (tabHiddenRef.current || epochAtStart !== sessionEpochRef.current) return;
              if (shouldReopenMic) {
                if (!recRef.current) startBrowserMic();
              } else {
                setOrbitState("IDLE");
                if (wakeEnabledRef.current && !hardwareListeningRef.current && !recRef.current) {
                  console.info("[ORBIT:WAKE] WAKE_LISTENER_RESTARTED");
                  startWakeListener();
                }
              }
            }, 150);
          });
        } else {
          activeConversationRef.current = false;
          setOrbitState("IDLE");
          if (wakeEnabledRef.current && !hardwareListeningRef.current && !recRef.current && !tabHiddenRef.current) {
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
        if ((error as any)?.name === "AbortError") {
          return;
        }
        if (reqId === activeRequestIdRef.current && epochAtStart === sessionEpochRef.current) {
          const msg = error instanceof Error ? error.message : "Command failed.";
          setOrbitState("ERROR");
          if (msg.includes("402") || msg.includes("AI_SUBSCRIPTION_REQUIRED")) {
            setReply("Unlock Orbit AI with a monthly subscription to use AI voice commands. Visit /subscription to subscribe.");
          } else {
            setReply(msg);
          }
        }
      } finally {
        if (reqId === activeRequestIdRef.current && epochAtStart === sessionEpochRef.current) {
          busyRef.current = false;
          setBusy(false);
        }
      }
    },
    [handleExitAssistant, setOrbitState, speakText, startBrowserMic, startWakeListener]
  );

  sendCommandTextRef.current = sendCommandText;

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    await sendCommandText(text, false);
  };

  const confirm = async (approved: boolean) => {
    if (!confirmation) return;
    const epochAtStart = sessionEpochRef.current;
    try {
      const res = await api.agentConfirm(confirmation, approved);
      if (epochAtStart !== sessionEpochRef.current) return;
      setConfirmation(null);
      const msg = approved ? res.action?.result_summary || "Executed, Boss." : "Cancelled, Boss.";
      setReply(msg);
      if (lastInputWasVoiceRef.current) {
        speakText(msg, epochAtStart);
      } else {
        setOrbitState("IDLE");
      }
    } catch (err) {
      setOrbitState("ERROR");
      setReply(err instanceof Error ? err.message : "Confirmation failed.");
    }
  };

  const toggleSleep = async () => {
    try {
      if (status?.state === "SLEEPING" || sleepingRef.current) {
        const st = await api.voiceWake();
        setStatus(st);
        sleepingRef.current = false;
        const msg = "ORBIT READY. Systems online, Boss.";
        setReply(msg);
        setOrbitState("IDLE");
        speakText(msg, sessionEpochRef.current);
      } else {
        const st = await api.voiceSleep();
        setStatus(st);
        sleepingRef.current = true;
        cancelSpeechRef.current?.();
        cancelSpeechRef.current = null;
        stopOrbitSpeech();
        setOrbitState("IDLE");
        setReply("Standing by, Boss. Say 'Hey Orbit' anytime.");
      }
    } catch (error) {
      setOrbitState("ERROR");
      setReply(error instanceof Error ? error.message : "Could not update ORBIT state.");
    }
  };

  const sleeping = Boolean(status?.sleeping || sleepingRef.current);
  const bargeIn = () => {
    hasUserGestureRef.current = true;
    wakeEnabledRef.current = true;
    setWakeEnabled(true);
    abortControllerRef.current?.abort();
    abortControllerRef.current = null;
    activeRequestIdRef.current += 1;
    cancelSpeechRef.current?.();
    cancelSpeechRef.current = null;
    stopOrbitSpeech();
    setSpeaking(false);
    isSpeakingRef.current = false;
    activeConversationRef.current = true;
    startBrowserMic();
  };

  return (
    <section
      aria-label="ORBIT AI Assistant"
      style={{
        background: "rgba(15, 18, 30, 0.18)",
        backdropFilter: "blur(12px)",
        WebkitBackdropFilter: "blur(12px)",
        border: "1px solid rgba(255, 255, 255, 0.12)",
        boxShadow: "0 8px 32px rgba(0, 0, 0, 0.12)",
      }}
      className="fixed bottom-4 right-4 z-40 w-[min(390px,calc(100vw-2rem))] rounded-2xl p-3.5"
    >
      <div className="flex items-center justify-between gap-2 pb-2 border-b border-white/10">
        <div className="flex items-center gap-2.5">
          {/* Multi-Ring ORBIT Core */}
          <button
            type="button"
            onClick={bargeIn}
            title="Tap core to speak or interrupt ORBIT"
            className="relative w-9 h-9 flex items-center justify-center shrink-0"
          >
            <div
              className={`absolute inset-0 rounded-full border border-dashed ${
                tabPaused || sleeping
                  ? "border-slate-500/50"
                  : micActive
                  ? "border-cyan-300 animate-spin"
                  : "border-cyan-400/60 animate-[spin_10s_linear_infinite]"
              }`}
            />
            <div
              className={`absolute inset-1 rounded-full border ${
                tabPaused || sleeping
                  ? "border-slate-600/60"
                  : speaking
                  ? "border-emerald-400 animate-ping"
                  : micActive
                  ? "border-cyan-300 animate-pulse"
                  : "border-cyan-500/40"
              }`}
            />
            <div
              className={`w-3 h-3 rounded-full shadow-[0_0_10px_currentColor] ${
                tabPaused || sleeping
                  ? "bg-slate-400 text-slate-400"
                  : uiState === "ERROR"
                  ? "bg-rose-400 text-rose-400"
                  : speaking
                  ? "bg-emerald-400 text-emerald-400"
                  : "bg-cyan-400 text-cyan-400"
              }`}
            />
          </button>
          <div>
            <div className="text-xs font-bold tracking-widest text-white flex items-center gap-1.5">
              ORBIT <span className="text-[9px] font-normal text-cyan-300/80">OS</span>
              <span
                className={`rounded px-1.5 py-0.5 text-[10px] font-medium ${
                  tabPaused
                    ? "bg-slate-900/50 text-amber-300"
                    : sleeping
                    ? "bg-slate-900/50 text-slate-300"
                    : uiState === "ERROR"
                    ? "bg-rose-500/25 text-rose-200"
                    : busy || uiState === "PROCESSING"
                    ? "bg-amber-500/25 text-amber-200"
                    : speaking
                    ? "bg-emerald-500/25 text-emerald-200"
                    : status?.waiting_for_answer
                    ? "bg-cyan-500/25 text-cyan-200 animate-pulse"
                    : status?.hardware_listening || micActive || wakeListening
                    ? "bg-cyan-500/20 text-cyan-200"
                    : "bg-blue-500/20 text-cyan-200"
                }`}
              >
                {tabPaused
                  ? "PAUSED (TAB HIDDEN)"
                  : sleeping
                  ? wakeListening
                    ? "SLEEPING (HEY ORBIT)"
                    : "SLEEPING"
                  : uiState === "ERROR"
                  ? "ERROR"
                  : busy || uiState === "PROCESSING"
                  ? "THINKING"
                  : speaking
                  ? "SPEAKING"
                  : status?.waiting_for_answer
                  ? "WAITING FOR YOUR ANSWER"
                  : status?.hardware_listening || micActive
                  ? "LISTENING"
                  : wakeListening
                  ? "HEY ORBIT READY"
                  : "ORBIT READY"}
              </span>
            </div>
            {(micActive || speaking || wakeListening || status?.hardware_listening) && !tabPaused && (
              <div className="mt-1 flex items-center gap-0.5 h-2">
                {[1, 2, 3, 4, 5].map((bar) => (
                  <span
                    key={bar}
                    className={`w-0.5 rounded-full transition-all ${
                      speaking
                        ? "bg-emerald-400 animate-pulse h-2"
                        : micActive
                        ? "bg-cyan-300 animate-bounce h-2"
                        : "bg-cyan-400/60 h-1"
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
              setPersistedVoiceLang(next);
              stopWakeListener();
              if (wakeEnabledRef.current && !hardwareListeningRef.current && !recRef.current && !tabHiddenRef.current) {
                window.setTimeout(() => startWakeListener(), 200);
              }
            }}
            className="rounded-lg px-1.5 py-1 text-[9px] font-semibold border border-white/15 text-cyan-200 hover:bg-white/10"
            title="Switch speech recognition accent/language (EN-IN / EN-US / HI-IN)"
          >
            {sttLang.toUpperCase()}
          </button>
          <button
            type="button"
            onClick={() => setSpeakOut((v) => !v)}
            className="rounded-lg p-1.5 text-slate-200 hover:bg-white/10"
            title={speakOut ? "Mute voice output" : "Enable voice output"}
          >
            {speakOut ? <Volume2 className="h-3.5 w-3.5 text-cyan-300" /> : <VolumeX className="h-3.5 w-3.5 text-slate-400" />}
          </button>
          <button
            type="button"
            onClick={() => {
              hasUserGestureRef.current = true;
              wakeEnabledRef.current = true;
              setWakeEnabled(true);
              startBrowserMic();
            }}
            disabled={sleeping}
            className={`rounded-lg p-1.5 transition-colors ${
              micActive ? "bg-cyan-500/30 text-cyan-200" : "text-slate-200 hover:bg-white/10"
            } disabled:opacity-40`}
            title="Speak to ORBIT"
          >
            {micActive ? <Mic className="h-3.5 w-3.5 text-cyan-300" /> : <MicOff className="h-3.5 w-3.5" />}
          </button>
          <button
            type="button"
            onClick={toggleSleep}
            className="rounded-lg px-2 py-1 text-[10px] font-medium border border-white/15 text-cyan-100 hover:bg-white/10 flex items-center gap-1"
            title={sleeping ? "Wake ORBIT" : "Put ORBIT to sleep"}
          >
            {sleeping ? <Sun className="h-3 w-3" /> : <Moon className="h-3 w-3" />}
            {sleeping ? "Wake" : "Sleep"}
          </button>
        </div>
      </div>

      {transcript && <p className="mt-2 text-[11px] text-slate-200/90 truncate drop-shadow-sm">Boss: {transcript}</p>}
      {reply && (
        <p className="mt-2 rounded-lg bg-slate-950/35 backdrop-blur-sm border border-white/10 px-2.5 py-2 text-xs text-white leading-relaxed drop-shadow-sm">
          {reply}
        </p>
      )}

      {candidates.length > 0 && (
        <div className="mt-2 grid grid-cols-2 gap-1.5 max-h-40 overflow-y-auto">
          {candidates.slice(0, 4).map((c: any, idx: number) => (
            <button
              key={`${c.external_id || c.id || idx}-${c.media_type}`}
              type="button"
              onClick={() =>
                void sendCommandText(
                  c.title || (c.media_type === "movie" ? "movie" : c.media_type === "series" ? "series" : String(c.release_year || idx + 1))
                )
              }
              className="flex items-center gap-2 p-1.5 rounded-lg bg-slate-900/45 backdrop-blur-sm border border-white/15 hover:border-cyan-400 text-left"
            >
              {c.poster_url && (
                <img src={c.poster_url} alt={c.title} className="w-8 h-11 object-cover rounded shrink-0" />
              )}
              <div className="min-w-0">
                <div className="text-[11px] font-semibold text-white truncate">{c.title}</div>
                <div className="text-[10px] text-cyan-300 uppercase">
                  {c.media_type} {c.release_year ? `• ${c.release_year}` : ""}
                </div>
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
            className="flex-1 rounded-lg bg-rose-600/85 hover:bg-rose-500 px-2 py-1 text-xs font-medium text-white"
          >
            Confirm
          </button>
          <button
            type="button"
            onClick={() => confirm(false)}
            className="flex-1 rounded-lg bg-slate-800/70 hover:bg-slate-700/80 px-2 py-1 text-xs text-slate-100"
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
              className="rounded-full border border-white/15 bg-slate-950/30 px-2.5 py-0.5 text-[10px] text-cyan-100 hover:bg-cyan-500/20 disabled:opacity-40 transition-colors"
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
          placeholder={sleeping ? "Say 'Hey Orbit'..." : "Talk to ORBIT (EN / Hindi / Hinglish)..."}
          className="min-w-0 flex-1 rounded-lg border border-white/15 bg-slate-950/35 px-2.5 py-1.5 text-xs text-white placeholder-slate-300/70 focus:border-cyan-400 focus:outline-none"
        />
        <button
          type="submit"
          disabled={busy || !text.trim()}
          aria-label="Send ORBIT command"
          className="rounded-lg bg-cyan-600/85 hover:bg-cyan-500 px-2.5 py-1.5 text-white disabled:opacity-40 transition-colors"
        >
          <Send className="h-3.5 w-3.5" />
        </button>
      </form>
    </section>
  );
}
