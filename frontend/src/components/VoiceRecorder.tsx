import { useEffect, useRef, useState } from "react";
import { Mic, Square, Loader2 } from "lucide-react";
import { api, ApiError } from "../lib/api";
import { useI18n } from "../lib/i18n";

type State = "idle" | "requesting" | "recording" | "working";

/**
 * Records in the browser and sends the audio to POST /intake/transcribe.
 * The text is handed back for the citizen to check and edit; nothing is sent automatically,
 * and no transcript is ever shown unless the API returned it.
 */
export function VoiceRecorder({ onText, onNotice, disabled }: {
  onText: (text: string) => void;
  onNotice: (message: string | null, tone?: "info" | "error") => void;
  disabled?: boolean;
}) {
  const { t, lang } = useI18n();
  const [state, setState] = useState<State>("idle");
  const [seconds, setSeconds] = useState(0);
  const recorder = useRef<MediaRecorder | null>(null);
  const chunks = useRef<Blob[]>([]);
  const timer = useRef<number | null>(null);

  const mounted = useRef(false);
  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
      if (recorder.current) {
        recorder.current.onstop = null;
        recorder.current.ondataavailable = null;
      }
      stopTracks();
      chunks.current = [];
    };
  }, []);
  // Keep recordings well under the API's 10 MB limit.
  useEffect(() => {
    if (state === "recording" && seconds >= 180) stop();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [seconds, state]);

  function stopTracks() {
    if (timer.current) window.clearInterval(timer.current);
    recorder.current?.stream.getTracks().forEach((track) => track.stop());
  }

  async function start() {
    if (!navigator.mediaDevices?.getUserMedia || typeof MediaRecorder === "undefined") {
      onNotice(t("voice_unsupported"), "error");
      return;
    }
    setState("requesting");
    let stream: MediaStream | undefined;
    try {
      stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      if (!mounted.current) {
        stream.getTracks().forEach(track => track.stop());
        return;
      }
      const type = ["audio/webm;codecs=opus", "audio/webm", "audio/mp4"].find((m) => MediaRecorder.isTypeSupported(m));
      const rec = new MediaRecorder(stream, type ? { mimeType: type } : undefined);
      chunks.current = [];
      rec.ondataavailable = (e) => e.data.size && chunks.current.push(e.data);
      rec.onstop = () => {
        stopTracks();
        const blob = new Blob(chunks.current, { type: rec.mimeType || "audio/webm" });
        chunks.current = [];
        if (mounted.current) void send(blob);
      };
      recorder.current = rec;
      rec.start();
      setSeconds(0);
      timer.current = window.setInterval(() => setSeconds((s) => s + 1), 1000);
      setState("recording");
      onNotice(t("voice_listening"), "info");
    } catch {
      stream?.getTracks().forEach(track => track.stop());
      if (!mounted.current) return;
      setState("idle");
      onNotice(t("voice_denied"), "error");
    }
  }

  function stop() {
    if (recorder.current?.state === "recording") recorder.current.stop();
    stopTracks();
  }

  async function send(blob: Blob) {
    setState("working");
    onNotice(t("voice_working"), "info");
    try {
      const { text } = await api.transcribe(blob, lang); // the chosen language is a hint
      if (!mounted.current) return;
      if (text.trim()) {
        onText(text.trim());
        onNotice(t("voice_ready"), "info");
      } else {
        onNotice(t("voice_unavailable"), "error");
      }
    } catch (err) {
      if (!mounted.current) return;
      const status = err instanceof ApiError ? err.status : 0;
      onNotice(status === 422 ? (err as Error).message : t("voice_unavailable"), "error");
    } finally {
      if (mounted.current) setState("idle");
    }
  }

  if (state === "recording") {
    return (
      <button type="button" onClick={stop} aria-label={t("voice_stop")}
        className="relative inline-flex h-12 shrink-0 items-center gap-2 rounded-full bg-critical-dark px-4 font-semibold text-white">
        <span className="anim-pulse absolute inset-0 rounded-full bg-critical" aria-hidden />
        <Square className="relative size-4 fill-white" aria-hidden />
        <span className="relative tabular-nums">{Math.floor(seconds / 60)}:{String(seconds % 60).padStart(2, "0")}</span>
      </button>
    );
  }
  return (
    <button type="button" onClick={start} disabled={disabled || state !== "idle"} aria-label={t("voice_start")}
      className="inline-flex size-12 shrink-0 items-center justify-center rounded-full border border-line bg-white text-primary hover:border-primary hover:bg-sky disabled:opacity-50">
      {state === "working" ? <Loader2 className="size-5 animate-spin" aria-hidden /> : <Mic className="size-5" aria-hidden />}
    </button>
  );
}
