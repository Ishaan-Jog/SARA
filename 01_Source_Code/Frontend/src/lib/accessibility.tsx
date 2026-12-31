import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from "react";

export type Theme = "light" | "dark";
export type SaturationLevel = "normal" | "low" | "high";
export type LineHeightLevel = "normal" | "relaxed" | "loose";
export type TextSpacingLevel = "normal" | "wide" | "wider";

export const THEME_STORAGE_KEY = "sara.theme";
export const A11Y_STORAGE_KEY = "sara.accessibility";

export const TEXT_SCALE_MIN = 87.5;
export const TEXT_SCALE_MAX = 137.5;
export const TEXT_SCALE_STEP = 12.5;
export const TEXT_SCALE_DEFAULT = 100;

export interface AccessibilitySettings {
  highContrast: boolean;
  darkContrast: boolean;
  highlightLinks: boolean;
  invert: boolean;
  saturation: SaturationLevel;
  textScale: number;
  lineHeight: LineHeightLevel;
  textSpacing: TextSpacingLevel;
  bigCursor: boolean;
  hideImages: boolean;
  screenReader: boolean;
}

export const DEFAULT_A11Y: AccessibilitySettings = {
  highContrast: false,
  darkContrast: false,
  highlightLinks: false,
  invert: false,
  saturation: "normal",
  textScale: TEXT_SCALE_DEFAULT,
  lineHeight: "normal",
  textSpacing: "normal",
  bigCursor: false,
  hideImages: false,
  screenReader: false,
};

function readInitialTheme(): Theme {
  if (typeof window === "undefined") return "light";
  try {
    const saved = window.localStorage.getItem(THEME_STORAGE_KEY);
    if (saved === "dark" || saved === "light") return saved;
  } catch {
    // Ignore storage errors (private browsing, blocked storage)
  }
  return window.matchMedia?.("(prefers-color-scheme: dark)").matches
    ? "dark"
    : "light";
}

function clampTextScale(value: unknown): number {
  if (typeof value !== "number" || Number.isNaN(value)) return TEXT_SCALE_DEFAULT;
  return Math.min(TEXT_SCALE_MAX, Math.max(TEXT_SCALE_MIN, value));
}

function readInitialSettings(): AccessibilitySettings {
  if (typeof window === "undefined") return DEFAULT_A11Y;
  try {
    const raw = window.localStorage.getItem(A11Y_STORAGE_KEY);
    if (!raw) return DEFAULT_A11Y;
    const parsed = JSON.parse(raw) as Partial<AccessibilitySettings>;
    const highContrast = Boolean(parsed.highContrast);
    const darkContrast = !highContrast && Boolean(parsed.darkContrast);
    const saturation: SaturationLevel =
      parsed.saturation === "low" || parsed.saturation === "high"
        ? parsed.saturation
        : "normal";
    const lineHeight: LineHeightLevel =
      parsed.lineHeight === "relaxed" || parsed.lineHeight === "loose"
        ? parsed.lineHeight
        : "normal";
    const textSpacing: TextSpacingLevel =
      parsed.textSpacing === "wide" || parsed.textSpacing === "wider"
        ? parsed.textSpacing
        : "normal";
    return {
      highContrast,
      darkContrast,
      highlightLinks: Boolean(parsed.highlightLinks),
      invert: Boolean(parsed.invert),
      saturation,
      textScale: clampTextScale(parsed.textScale),
      lineHeight,
      textSpacing,
      bigCursor: Boolean(parsed.bigCursor),
      hideImages: Boolean(parsed.hideImages),
      // Screen reader always starts off on reload so speech doesn't auto-trigger unexpectedly
      screenReader: false,
    };
  } catch {
    return DEFAULT_A11Y;
  }
}

export function applyThemeToDocument(theme: Theme) {
  const root = document.documentElement;
  root.classList.toggle("dark", theme === "dark");
  root.dataset.theme = theme;
}

export function applyAccessibilityToDocument(s: AccessibilitySettings) {
  const root = document.documentElement;
  root.classList.toggle("a11y-high-contrast", s.highContrast);
  root.classList.toggle("a11y-dark-contrast", s.darkContrast);
  root.classList.toggle("a11y-highlight-links", s.highlightLinks);
  root.classList.toggle("a11y-invert", s.invert);
  root.classList.toggle("a11y-saturation-low", s.saturation === "low");
  root.classList.toggle("a11y-saturation-high", s.saturation === "high");
  root.classList.toggle("a11y-line-height-relaxed", s.lineHeight === "relaxed");
  root.classList.toggle("a11y-line-height-loose", s.lineHeight === "loose");
  root.classList.toggle("a11y-text-spacing-wide", s.textSpacing === "wide");
  root.classList.toggle("a11y-text-spacing-wider", s.textSpacing === "wider");
  root.classList.toggle("a11y-big-cursor", s.bigCursor);
  root.classList.toggle("a11y-hide-images", s.hideImages);
  root.classList.toggle("a11y-screen-reader", s.screenReader);

  root.dataset.saturation = s.saturation;
  root.dataset.lineHeight = s.lineHeight;
  root.dataset.textSpacing = s.textSpacing;

  if (s.textScale !== TEXT_SCALE_DEFAULT) {
    root.style.fontSize = `${s.textScale}%`;
  } else {
    root.style.fontSize = "";
  }

  // Handle hidden images alt-text labels cleanly
  if (typeof document !== "undefined") {
    const imgs = document.querySelectorAll("img");
    imgs.forEach((img) => {
      if (s.hideImages && !img.getAttribute("data-a11y-alt-injected")) {
        const alt = img.getAttribute("alt")?.trim();
        if (alt) {
          img.setAttribute("data-a11y-alt-label", alt);
          img.setAttribute("data-a11y-alt-injected", "true");
        }
      }
    });
  }
}

function getReadableText(el: EventTarget | null): string {
  if (!(el instanceof HTMLElement)) return "";
  if (el.closest("[data-a11y-portal]")) return "";
  const labelled = el.getAttribute("aria-label")?.trim();
  if (labelled) return labelled;
  if (el instanceof HTMLImageElement && el.alt.trim()) return el.alt.trim();
  if (
    el instanceof HTMLInputElement ||
    el instanceof HTMLTextAreaElement ||
    el instanceof HTMLSelectElement
  ) {
    const id = el.id;
    if (id) {
      const lbl = document.querySelector(`label[for="${CSS.escape(id)}"]`);
      if (lbl?.textContent?.trim()) return lbl.textContent.trim();
    }
    if (el instanceof HTMLInputElement || el instanceof HTMLTextAreaElement) {
      return el.placeholder?.trim() || "";
    }
    return el.selectedOptions?.[0]?.textContent?.trim() || "";
  }
  const text = (el.innerText || el.textContent || "").replace(/\s+/g, " ").trim();
  if (!text) return "";
  // Avoid reading the entire page when clicking empty container areas
  if (text.length > 600) {
    return `${text.slice(0, 600)}…`;
  }
  return text;
}

interface AccessibilityContextValue {
  theme: Theme;
  setTheme: (theme: Theme) => void;
  toggleTheme: () => void;
  settings: AccessibilitySettings;
  speechSupported: boolean;
  isSpeaking: boolean;
  toggleHighContrast: () => void;
  toggleDarkContrast: () => void;
  toggleHighlightLinks: () => void;
  toggleInvert: () => void;
  cycleSaturation: () => void;
  increaseText: () => void;
  decreaseText: () => void;
  resetText: () => void;
  cycleLineHeight: () => void;
  cycleTextSpacing: () => void;
  toggleBigCursor: () => void;
  toggleHideImages: () => void;
  toggleScreenReader: () => void;
  speakText: (text: string) => void;
  stopSpeaking: () => void;
  resetAll: () => void;
  hasActiveAdjustments: boolean;
}

const AccessibilityContext = createContext<AccessibilityContextValue | null>(null);

export function AccessibilityProvider({ children }: { children: ReactNode }) {
  const [theme, setThemeState] = useState<Theme>(readInitialTheme);
  const [settings, setSettings] = useState<AccessibilitySettings>(readInitialSettings);
  const [isSpeaking, setIsSpeaking] = useState(false);

  const speechSupported =
    typeof window !== "undefined" &&
    "speechSynthesis" in window &&
    typeof window.SpeechSynthesisUtterance === "function";

  useEffect(() => {
    applyThemeToDocument(theme);
    try {
      window.localStorage.setItem(THEME_STORAGE_KEY, theme);
    } catch {
      // Ignore storage errors
    }
  }, [theme]);

  useEffect(() => {
    applyAccessibilityToDocument(settings);
    try {
      const toStore = { ...settings, screenReader: false };
      window.localStorage.setItem(A11Y_STORAGE_KEY, JSON.stringify(toStore));
    } catch {
      // Ignore storage errors
    }
  }, [settings]);

  const stopSpeaking = useCallback(() => {
    if (!speechSupported) return;
    window.speechSynthesis.cancel();
    setIsSpeaking(false);
  }, [speechSupported]);

  const speakText = useCallback(
    (text: string) => {
      if (!speechSupported || !text.trim()) return;
      window.speechSynthesis.cancel();
      const utterance = new window.SpeechSynthesisUtterance(text.trim());
      utterance.lang = document.documentElement.lang || "en";
      utterance.onstart = () => setIsSpeaking(true);
      utterance.onend = () => setIsSpeaking(false);
      utterance.onerror = () => setIsSpeaking(false);
      window.speechSynthesis.speak(utterance);
    },
    [speechSupported],
  );

  // When Screen Reader helper is enabled, read focused or clicked elements aloud.
  useEffect(() => {
    if (!settings.screenReader || !speechSupported) {
      return;
    }

    const handleClick = (e: MouseEvent) => {
      const target = e.target as HTMLElement | null;
      if (!target || target.closest("[data-a11y-portal]")) return;
      const readable =
        target.closest("a, button, h1, h2, h3, h4, p, li, th, td, label, [role='alert']") ??
        target;
      const text = getReadableText(readable);
      if (text) speakText(text);
    };

    const handleFocusIn = (e: FocusEvent) => {
      const target = e.target as HTMLElement | null;
      if (!target || target.closest("[data-a11y-portal]")) return;
      const text = getReadableText(target);
      if (text) speakText(text);
    };

    document.addEventListener("click", handleClick, true);
    document.addEventListener("focusin", handleFocusIn, true);

    return () => {
      document.removeEventListener("click", handleClick, true);
      document.removeEventListener("focusin", handleFocusIn, true);
    };
  }, [settings.screenReader, speechSupported, speakText]);

  // Clean up speech on unmount
  useEffect(() => {
    return () => {
      if (speechSupported) {
        window.speechSynthesis.cancel();
      }
    };
  }, [speechSupported]);

  const setTheme = useCallback((next: Theme) => setThemeState(next), []);
  const toggleTheme = useCallback(
    () => setThemeState((prev) => (prev === "dark" ? "light" : "dark")),
    [],
  );

  const toggleHighContrast = useCallback(
    () =>
      setSettings((s) => ({
        ...s,
        highContrast: !s.highContrast,
        darkContrast: !s.highContrast ? false : s.darkContrast,
      })),
    [],
  );

  const toggleDarkContrast = useCallback(
    () =>
      setSettings((s) => ({
        ...s,
        darkContrast: !s.darkContrast,
        highContrast: !s.darkContrast ? false : s.highContrast,
      })),
    [],
  );

  const toggleHighlightLinks = useCallback(
    () => setSettings((s) => ({ ...s, highlightLinks: !s.highlightLinks })),
    [],
  );

  const toggleInvert = useCallback(
    () => setSettings((s) => ({ ...s, invert: !s.invert })),
    [],
  );

  const cycleSaturation = useCallback(
    () =>
      setSettings((s) => ({
        ...s,
        saturation:
          s.saturation === "normal"
            ? "low"
            : s.saturation === "low"
              ? "high"
              : "normal",
      })),
    [],
  );

  const increaseText = useCallback(
    () =>
      setSettings((s) => ({
        ...s,
        textScale: Math.min(TEXT_SCALE_MAX, s.textScale + TEXT_SCALE_STEP),
      })),
    [],
  );

  const decreaseText = useCallback(
    () =>
      setSettings((s) => ({
        ...s,
        textScale: Math.max(TEXT_SCALE_MIN, s.textScale - TEXT_SCALE_STEP),
      })),
    [],
  );

  const resetText = useCallback(
    () =>
      setSettings((s) => ({
        ...s,
        textScale: TEXT_SCALE_DEFAULT,
        lineHeight: "normal",
        textSpacing: "normal",
      })),
    [],
  );

  const cycleLineHeight = useCallback(
    () =>
      setSettings((s) => ({
        ...s,
        lineHeight:
          s.lineHeight === "normal"
            ? "relaxed"
            : s.lineHeight === "relaxed"
              ? "loose"
              : "normal",
      })),
    [],
  );

  const cycleTextSpacing = useCallback(
    () =>
      setSettings((s) => ({
        ...s,
        textSpacing:
          s.textSpacing === "normal"
            ? "wide"
            : s.textSpacing === "wide"
              ? "wider"
              : "normal",
      })),
    [],
  );

  const toggleBigCursor = useCallback(
    () => setSettings((s) => ({ ...s, bigCursor: !s.bigCursor })),
    [],
  );

  const toggleHideImages = useCallback(
    () => setSettings((s) => ({ ...s, hideImages: !s.hideImages })),
    [],
  );

  const toggleScreenReader = useCallback(() => {
    if (!speechSupported) return;
    setSettings((s) => {
      const next = !s.screenReader;
      if (next) {
        const main = document.querySelector("main");
        const heading = main?.querySelector("h1")?.textContent?.trim();
        const msg = heading
          ? `Screen reader enabled. ${heading}. Click or focus any text to hear it read aloud.`
          : "Screen reader enabled. Click or focus any text to hear it read aloud.";
        window.speechSynthesis.cancel();
        const utterance = new window.SpeechSynthesisUtterance(msg);
        utterance.lang = document.documentElement.lang || "en";
        utterance.onstart = () => setIsSpeaking(true);
        utterance.onend = () => setIsSpeaking(false);
        utterance.onerror = () => setIsSpeaking(false);
        window.speechSynthesis.speak(utterance);
      } else {
        window.speechSynthesis.cancel();
        setIsSpeaking(false);
      }
      return { ...s, screenReader: next };
    });
  }, [speechSupported]);

  const resetAll = useCallback(() => {
    stopSpeaking();
    setSettings(DEFAULT_A11Y);
  }, [stopSpeaking]);

  const hasActiveAdjustments = useMemo(
    () =>
      settings.highContrast ||
      settings.darkContrast ||
      settings.highlightLinks ||
      settings.invert ||
      settings.saturation !== "normal" ||
      settings.textScale !== TEXT_SCALE_DEFAULT ||
      settings.lineHeight !== "normal" ||
      settings.textSpacing !== "normal" ||
      settings.bigCursor ||
      settings.hideImages ||
      settings.screenReader,
    [settings],
  );

  const value = useMemo<AccessibilityContextValue>(
    () => ({
      theme,
      setTheme,
      toggleTheme,
      settings,
      speechSupported,
      isSpeaking,
      toggleHighContrast,
      toggleDarkContrast,
      toggleHighlightLinks,
      toggleInvert,
      cycleSaturation,
      increaseText,
      decreaseText,
      resetText,
      cycleLineHeight,
      cycleTextSpacing,
      toggleBigCursor,
      toggleHideImages,
      toggleScreenReader,
      speakText,
      stopSpeaking,
      resetAll,
      hasActiveAdjustments,
    }),
    [
      theme,
      setTheme,
      toggleTheme,
      settings,
      speechSupported,
      isSpeaking,
      toggleHighContrast,
      toggleDarkContrast,
      toggleHighlightLinks,
      toggleInvert,
      cycleSaturation,
      increaseText,
      decreaseText,
      resetText,
      cycleLineHeight,
      cycleTextSpacing,
      toggleBigCursor,
      toggleHideImages,
      toggleScreenReader,
      speakText,
      stopSpeaking,
      resetAll,
      hasActiveAdjustments,
    ],
  );

  return (
    <AccessibilityContext.Provider value={value}>
      {children}
    </AccessibilityContext.Provider>
  );
}

export function useAccessibility() {
  const ctx = useContext(AccessibilityContext);
  if (!ctx) throw new Error("useAccessibility outside AccessibilityProvider");
  return ctx;
}
