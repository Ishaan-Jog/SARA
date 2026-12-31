import { useEffect, useRef, useState } from "react";

const RECAPTCHA_SCRIPT_ID = "google-recaptcha-api-script";
const RECAPTCHA_SCRIPT_SRC = "https://www.google.com/recaptcha/api.js?render=explicit";
// Google's official reCAPTCHA v2 test site key (local dev fallback only).
export const RECAPTCHA_TEST_SITE_KEY = "6LeIxAcTAAAAAJcZVRqyHh71UMIEGNQ_MXjiZKhI";

export const RECAPTCHA_SITE_KEY =
  (import.meta.env.VITE_RECAPTCHA_SITE_KEY as string | undefined)?.trim() ||
  RECAPTCHA_TEST_SITE_KEY;

interface GrecaptchaApi {
  ready: (cb: () => void) => void;
  render: (
    container: HTMLElement,
    params: {
      sitekey: string;
      theme?: "light" | "dark";
      callback?: (token: string) => void;
      "expired-callback"?: () => void;
      "error-callback"?: () => void;
    },
  ) => number;
  reset: (widgetId?: number) => void;
}

declare global {
  interface Window {
    grecaptcha?: GrecaptchaApi;
  }
}

let scriptPromise: Promise<void> | null = null;

function loadRecaptchaScript(): Promise<void> {
  if (typeof window === "undefined") return Promise.resolve();
  if (window.grecaptcha?.render) return Promise.resolve();
  if (scriptPromise) return scriptPromise;

  scriptPromise = new Promise<void>((resolve, reject) => {
    const existing = document.getElementById(RECAPTCHA_SCRIPT_ID) as HTMLScriptElement | null;
    if (existing) {
      existing.addEventListener("load", () => resolve(), { once: true });
      existing.addEventListener("error", () => {
        scriptPromise = null;
        reject(new Error("Failed to load Google reCAPTCHA."));
      }, { once: true });
      return;
    }

    const script = document.createElement("script");
    script.id = RECAPTCHA_SCRIPT_ID;
    script.src = RECAPTCHA_SCRIPT_SRC;
    script.async = true;
    script.defer = true;
    script.onload = () => resolve();
    script.onerror = () => {
      scriptPromise = null;
      reject(new Error("Failed to load Google reCAPTCHA."));
    };
    document.head.appendChild(script);
  });

  return scriptPromise;
}

interface ReCaptchaProps {
  theme: "light" | "dark";
  resetSignal: number;
  onToken: (token: string | null) => void;
  onLoadError?: (message: string) => void;
  loadingLabel: string;
}

export function ReCaptcha({
  theme,
  resetSignal,
  onToken,
  onLoadError,
  loadingLabel,
}: ReCaptchaProps) {
  const hostRef = useRef<HTMLDivElement>(null);
  const widgetIdRef = useRef<number | null>(null);
  const onTokenRef = useRef(onToken);
  const onLoadErrorRef = useRef(onLoadError);
  const [ready, setReady] = useState(false);

  onTokenRef.current = onToken;
  onLoadErrorRef.current = onLoadError;

  // Render (or re-render when theme changes) the explicit reCAPTCHA v2 checkbox.
  useEffect(() => {
    let active = true;
    setReady(false);
    widgetIdRef.current = null;

    loadRecaptchaScript()
      .then(() => {
        if (!active || !window.grecaptcha) return;
        window.grecaptcha.ready(() => {
          if (!active || !hostRef.current || !window.grecaptcha) return;
          hostRef.current.innerHTML = "";
          const id = window.grecaptcha.render(hostRef.current, {
            sitekey: RECAPTCHA_SITE_KEY,
            theme,
            callback: (token) => onTokenRef.current(token),
            "expired-callback": () => onTokenRef.current(null),
            "error-callback": () => onTokenRef.current(null),
          });
          widgetIdRef.current = id;
          setReady(true);
        });
      })
      .catch((err: Error) => {
        if (active) onLoadErrorRef.current?.(err.message);
      });

    return () => {
      active = false;
      onTokenRef.current(null);
    };
  }, [theme]);

  // Reset widget when parent increments resetSignal (failed lookup or "Track another").
  useEffect(() => {
    if (resetSignal === 0) return;
    if (widgetIdRef.current !== null && window.grecaptcha?.reset) {
      try {
        window.grecaptcha.reset(widgetIdRef.current);
      } catch {
        // Ignore transient reset errors if widget unmounted
      }
    }
    onTokenRef.current(null);
  }, [resetSignal]);

  return (
    <div className="min-h-[4.875rem]">
      {!ready && (
        <p className="mb-2 text-sm text-muted">{loadingLabel}</p>
      )}
      <div ref={hostRef} />
    </div>
  );
}
