import { useEffect, useId, useState } from "react";
import { Loader2, Square, Volume2 } from "lucide-react";
import { api } from "../lib/api";
import { useI18n, type Lang } from "../lib/i18n";

const BCP47: Record<Lang, string> = { en: "en-IN", hi: "hi-IN", mr: "mr-IN" };

// Only one message speaks at a time across the page.
let stopCurrent: (() => void) | null = null;
let owner: string | null = null;

/** The device's own voice for the language, if it has one (prefers the Indian variant). */
function deviceVoice(lang: Lang): SpeechSynthesisVoice | null {
  if (typeof speechSynthesis === "undefined") return null;
  const voices = speechSynthesis.getVoices();
  const base = lang === "en" ? "en" : lang;
  return voices.find((v) => v.lang.toLowerCase() === BCP47[lang].toLowerCase())
    ?? voices.find((v) => v.lang.toLowerCase().startsWith(base))
    ?? null;
}

/**
 * Reads one of SARA's messages aloud: the browser's voice first (free, offline),
 * then the API's /intake/speak as a fallback. Says so plainly when neither works.
 */
export function ListenButton({ text, lang }: { text: string; lang: Lang }) {
  const { t } = useI18n();
  const [state, setState] = useState<"idle" | "loading" | "speaking">("idle");
  const [unavailable, setUnavailable] = useState(false);
  const id = useId();

  // Voices load asynchronously in some browsers.
  useEffect(() => {
    if (typeof speechSynthesis === "undefined") return;
    const warm = () => speechSynthesis.getVoices();
    warm();
    speechSynthesis.addEventListener?.("voiceschanged", warm);
    return () => speechSynthesis.removeEventListener?.("voiceschanged", warm);
  }, []);
  // Stop speaking if this message leaves the screen (e.g. Start over).
  useEffect(() => () => { if (owner === id) stopCurrent?.(); }, [id]);

  async function play() {
    stopCurrent?.();
    setUnavailable(false);
    const voice = deviceVoice(lang);
    if (voice) {
      const u = new SpeechSynthesisUtterance(text);
      u.lang = voice.lang;
      try {
        u.voice = voice;
      } catch {
        // Some browsers reject a voice object; the language alone still selects one.
      }
      u.rate = 0.95;
      u.onend = u.onerror = () => setState("idle");
      owner = id;
      stopCurrent = () => { speechSynthesis.cancel(); setState("idle"); };
      setState("speaking");
      speechSynthesis.speak(u);
      return;
    }
    setState("loading");
    try {
      const blob = await api.speak(text, lang);
      const url = URL.createObjectURL(blob);
      const audio = new Audio(url);
      const done = () => { URL.revokeObjectURL(url); setState("idle"); };
      audio.onended = done;
      audio.onerror = done;
      owner = id;
      stopCurrent = () => { audio.pause(); done(); };
      setState("speaking");
      await audio.play();
    } catch {
      setState("idle");
      setUnavailable(true);
    }
  }

  return (
    <span className="contents">
      {state === "speaking" ? (
        <button type="button" onClick={() => stopCurrent?.()} className="inline-flex items-center gap-1 rounded-full px-1.5 py-0.5 text-xs font-semibold text-primary hover:bg-sky">
          <Square className="size-3 fill-primary" aria-hidden />{t("listen_stop")}
        </button>
      ) : (
        <button type="button" onClick={play} disabled={state === "loading"} aria-label={`${t("listen")}: ${text}`}
          className="inline-flex items-center gap-1 rounded-full px-1.5 py-0.5 text-xs font-semibold text-primary hover:bg-sky disabled:opacity-60">
          {state === "loading" ? <Loader2 className="size-3.5 animate-spin" aria-hidden /> : <Volume2 className="size-3.5" aria-hidden />}{t("listen")}
        </button>
      )}
      {unavailable && <span role="status" className="basis-full text-xs text-muted">{t("listen_unavailable")}</span>}
    </span>
  );
}
