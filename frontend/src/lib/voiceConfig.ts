/**
 * Centralized ORBIT voice configuration & single-voice TTS controller.
 * Ensures one consistent voice, language, rate, and pitch across all components,
 * and prevents overlapping speech synthesis.
 */

export const VOICE_DEFAULTS = {
  lang: "en-US",
  rate: 1.0,
  pitch: 1.0,
} as const;

const VOICE_URI_KEY = "orbit_tts_voice_uri";
const VOICE_LANG_KEY = "orbit_voice_lang";

let lockedVoice: SpeechSynthesisVoice | null = null;
let voicesInitAttached = false;

function pickPreferredVoice(voices: SpeechSynthesisVoice[], lang: string): SpeechSynthesisVoice | null {
  if (!voices.length) return null;
  const savedUri = typeof window !== "undefined" ? localStorage.getItem(VOICE_URI_KEY) : null;
  if (savedUri) {
    const exact = voices.find((v) => v.voiceURI === savedUri);
    if (exact) return exact;
  }

  const langPrefix = lang.split("-")[0].toLowerCase();
  const preferredNames = [
    "Microsoft David",
    "Microsoft Mark",
    "Google US English",
    "Google UK English Male",
    "Daniel",
    "Alex",
  ];
  for (const name of preferredNames) {
    const found = voices.find((v) => v.name.includes(name) && v.lang.toLowerCase().startsWith(langPrefix));
    if (found) return found;
  }

  const localMatch = voices.find((v) => v.localService && v.lang.toLowerCase() === lang.toLowerCase());
  if (localMatch) return localMatch;

  const langMatch = voices.find((v) => v.lang.toLowerCase().startsWith(langPrefix));
  return langMatch || voices[0];
}

export function getLockedVoice(lang = getPersistedVoiceLang()): SpeechSynthesisVoice | null {
  if (typeof window === "undefined" || !("speechSynthesis" in window)) return null;
  const voices = window.speechSynthesis.getVoices();
  if (!voices.length) {
    if (!voicesInitAttached) {
      voicesInitAttached = true;
      window.speechSynthesis.addEventListener?.("voiceschanged", () => {
        const loaded = window.speechSynthesis.getVoices();
        if (loaded.length) {
          lockedVoice = pickPreferredVoice(loaded, getPersistedVoiceLang());
          if (lockedVoice) {
            localStorage.setItem(VOICE_URI_KEY, lockedVoice.voiceURI);
          }
        }
      });
    }
    return lockedVoice;
  }

  if (!lockedVoice || !voices.some((v) => v.voiceURI === lockedVoice?.voiceURI)) {
    lockedVoice = pickPreferredVoice(voices, lang);
    if (lockedVoice) {
      localStorage.setItem(VOICE_URI_KEY, lockedVoice.voiceURI);
    }
  }
  return lockedVoice;
}

export function getPersistedVoiceLang(): string {
  if (typeof window === "undefined") return VOICE_DEFAULTS.lang;
  return localStorage.getItem(VOICE_LANG_KEY) || VOICE_DEFAULTS.lang;
}

export function setPersistedVoiceLang(lang: string): void {
  if (typeof window === "undefined") return;
  localStorage.setItem(VOICE_LANG_KEY, lang);
  lockedVoice = null;
}

export function stopOrbitSpeech(): void {
  if (typeof window === "undefined" || !("speechSynthesis" in window)) return;
  try {
    window.speechSynthesis.cancel();
  } catch {
    /* ignore */
  }
}

export function speakOrbit(
  text: string,
  opts?: {
    lang?: string;
    onStart?: () => void;
    onEnd?: () => void;
  }
): () => void {
  if (typeof window === "undefined" || !("speechSynthesis" in window) || !text.trim()) {
    opts?.onEnd?.();
    return () => {};
  }

  stopOrbitSpeech();
  const lang = opts?.lang || getPersistedVoiceLang();
  const utter = new SpeechSynthesisUtterance(text);
  const voice = getLockedVoice(lang);
  if (voice) {
    utter.voice = voice;
    utter.lang = voice.lang || lang;
  } else {
    utter.lang = lang;
  }
  utter.rate = VOICE_DEFAULTS.rate;
  utter.pitch = VOICE_DEFAULTS.pitch;

  let finished = false;
  let safetyTimer: number | null = null;
  const finish = () => {
    if (finished) return;
    finished = true;
    if (safetyTimer !== null) {
      window.clearTimeout(safetyTimer);
      safetyTimer = null;
    }
    opts?.onEnd?.();
  };

  const safetyMs = Math.min(20000, Math.max(2500, text.length * 85));
  safetyTimer = window.setTimeout(() => {
    stopOrbitSpeech();
    finish();
  }, safetyMs);

  utter.onstart = () => opts?.onStart?.();
  utter.onend = finish;
  utter.onerror = finish;

  window.speechSynthesis.speak(utter);
  return () => {
    stopOrbitSpeech();
    finish();
  };
}
