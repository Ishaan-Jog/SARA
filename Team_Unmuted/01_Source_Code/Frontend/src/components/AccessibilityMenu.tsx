import {
  useCallback,
  useEffect,
  useId,
  useLayoutEffect,
  useRef,
  useState,
  type ReactNode,
} from "react";
import { createPortal } from "react-dom";
import {
  Accessibility,
  AlignJustify,
  ALargeSmall,
  Contrast,
  Droplet,
  EyeOff,
  ImageOff,
  Link2,
  Minus,
  Moon,
  MousePointer2,
  MoveHorizontal,
  Plus,
  RotateCcw,
  Sun,
  Volume2,
  X,
} from "lucide-react";
import {
  TEXT_SCALE_DEFAULT,
  TEXT_SCALE_MAX,
  TEXT_SCALE_MIN,
  useAccessibility,
} from "../lib/accessibility";
import { useI18n } from "../lib/i18n";

export function ThemeToggle({ light = false }: { light?: boolean }) {
  const { theme, toggleTheme } = useAccessibility();
  const { t } = useI18n();
  const isDark = theme === "dark";
  const label = isDark ? t("theme_to_light") : t("theme_to_dark");

  return (
    <button
      type="button"
      onClick={toggleTheme}
      aria-label={label}
      title={label}
      aria-pressed={isDark}
      className={`inline-flex size-9 shrink-0 items-center justify-center rounded-md border transition-colors ${
        light
          ? "border-white/20 text-white hover:bg-white/10"
          : "border-line bg-white text-ink hover:bg-sky hover:text-navy"
      }`}
    >
      {isDark ? (
        <Sun className="size-4.5" aria-hidden />
      ) : (
        <Moon className="size-4.5" aria-hidden />
      )}
    </button>
  );
}

interface TileProps {
  icon: ReactNode;
  label: string;
  onClick: () => void;
  active?: boolean;
  isToggle?: boolean;
  disabled?: boolean;
  badge?: string;
  title?: string;
}

function A11yTile({
  icon,
  label,
  onClick,
  active = false,
  isToggle = false,
  disabled = false,
  badge,
  title,
}: TileProps) {
  return (
    <button
      type="button"
      onClick={onClick}
      disabled={disabled}
      title={title ?? label}
      aria-pressed={isToggle ? active : undefined}
      className={`a11y-tile relative flex min-h-[5.25rem] flex-col items-center justify-center gap-1.5 rounded-xl border px-1.5 py-2.5 text-center transition-colors disabled:cursor-not-allowed disabled:opacity-45 ${
        active
          ? "a11y-tile-active border-primary bg-sky text-navy ring-1 ring-primary/40"
          : "border-line bg-page text-ink hover:border-primary/60 hover:bg-sky/60"
      }`}
    >
      {badge && (
        <span className="a11y-tile-badge absolute right-1 top-1 rounded bg-primary px-1 py-0.5 text-[0.65rem] font-semibold leading-none text-white">
          {badge}
        </span>
      )}
      <span className="flex size-7 items-center justify-center" aria-hidden>
        {icon}
      </span>
      <span className="text-[0.75rem] font-medium leading-tight">{label}</span>
    </button>
  );
}

function Section({
  title,
  expanded,
  onToggle,
  children,
}: {
  title: string;
  expanded: boolean;
  onToggle: () => void;
  children: ReactNode;
}) {
  const bodyId = useId();
  return (
    <div className="a11y-section rounded-xl border border-line">
      <button
        type="button"
        onClick={onToggle}
        aria-expanded={expanded}
        aria-controls={bodyId}
        className="a11y-section-header flex w-full items-center justify-between gap-2 px-3 py-2 text-left text-sm font-semibold text-navy"
      >
        <span>{title}</span>
        <span
          className="inline-flex size-5 items-center justify-center rounded border border-line bg-page text-ink"
          aria-hidden
        >
          {expanded ? <Minus className="size-3.5" /> : <Plus className="size-3.5" />}
        </span>
      </button>
      {expanded && (
        <div id={bodyId} className="grid grid-cols-3 gap-2 px-3 pb-3 pt-1">
          {children}
        </div>
      )}
    </div>
  );
}

export function AccessibilityMenu({ light = false }: { light?: boolean }) {
  const { t } = useI18n();
  const {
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
    resetAll,
    hasActiveAdjustments,
  } = useAccessibility();

  const [open, setOpen] = useState(false);
  const [sections, setSections] = useState({
    color: true,
    text: true,
    nav: true,
  });
  const [pos, setPos] = useState<{ top: number; left: number; maxHeight: number }>({
    top: 64,
    left: 12,
    maxHeight: 600,
  });

  const panelId = useId();
  const titleId = useId();
  const triggerRef = useRef<HTMLButtonElement>(null);
  const panelRef = useRef<HTMLDivElement>(null);

  const updatePosition = useCallback(() => {
    const trigger = triggerRef.current;
    if (!trigger) return;
    const rect = trigger.getBoundingClientRect();
    const margin = 12;
    const vw = window.innerWidth;
    const vh = window.innerHeight;
    const panelWidth = Math.min(360, vw - margin * 2);

    let left = rect.right - panelWidth;
    if (left < margin) left = margin;
    if (left + panelWidth > vw - margin) left = vw - panelWidth - margin;

    const top = Math.min(rect.bottom + 8, vh - 120);
    const maxHeight = Math.max(200, vh - top - margin);
    setPos({ top, left, maxHeight });
  }, []);

  useLayoutEffect(() => {
    if (!open) return;
    updatePosition();
  }, [open, updatePosition]);

  useEffect(() => {
    if (!open) return;
    const onResizeOrScroll = () => updatePosition();
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        setOpen(false);
        triggerRef.current?.focus();
      }
    };
    const onPointerDown = (e: MouseEvent | TouchEvent) => {
      const target = e.target as Node | null;
      if (
        !target ||
        panelRef.current?.contains(target) ||
        triggerRef.current?.contains(target)
      ) {
        return;
      }
      setOpen(false);
    };

    window.addEventListener("resize", onResizeOrScroll);
    window.addEventListener("scroll", onResizeOrScroll, true);
    document.addEventListener("keydown", onKeyDown);
    document.addEventListener("mousedown", onPointerDown);
    document.addEventListener("touchstart", onPointerDown);
    return () => {
      window.removeEventListener("resize", onResizeOrScroll);
      window.removeEventListener("scroll", onResizeOrScroll, true);
      document.removeEventListener("keydown", onKeyDown);
      document.removeEventListener("mousedown", onPointerDown);
      document.removeEventListener("touchstart", onPointerDown);
    };
  }, [open, updatePosition]);

  const satBadge =
    settings.saturation === "low"
      ? t("a11y_sat_low")
      : settings.saturation === "high"
        ? t("a11y_sat_high")
        : undefined;

  const textBadge =
    settings.textScale !== TEXT_SCALE_DEFAULT
      ? `${settings.textScale}%`
      : undefined;

  const lineBadge =
    settings.lineHeight === "relaxed"
      ? "1.75×"
      : settings.lineHeight === "loose"
        ? "2.0×"
        : undefined;

  const spacingBadge =
    settings.textSpacing === "wide"
      ? "+1"
      : settings.textSpacing === "wider"
        ? "+2"
        : undefined;

  const toggleSection = (key: keyof typeof sections) =>
    setSections((prev) => ({ ...prev, [key]: !prev[key] }));

  return (
    <>
      <button
        ref={triggerRef}
        type="button"
        onClick={() => setOpen((v) => !v)}
        aria-expanded={open}
        aria-controls={panelId}
        aria-haspopup="dialog"
        aria-label={t("a11y_open")}
        title={t("a11y_title")}
        className={`relative inline-flex size-9 shrink-0 items-center justify-center rounded-md border transition-colors ${
          light
            ? "border-white/20 text-white hover:bg-white/10"
            : "border-line bg-white text-ink hover:bg-sky hover:text-navy"
        }`}
      >
        <Accessibility className="size-4.5" aria-hidden />
        {hasActiveAdjustments && (
          <span
            className="absolute right-1 top-1 size-2 rounded-full bg-saffron"
            aria-hidden
          />
        )}
      </button>

      {open &&
        createPortal(
          <div
            ref={panelRef}
            id={panelId}
            role="dialog"
            aria-modal="false"
            aria-labelledby={titleId}
            data-a11y-portal="true"
            style={{
              top: `${pos.top}px`,
              left: `${pos.left}px`,
              width: "min(22.5rem, calc(100vw - 1.5rem))",
              maxHeight: `${pos.maxHeight}px`,
            }}
            className="a11y-popover fixed z-50 flex flex-col overflow-hidden rounded-2xl border border-line bg-white text-ink shadow-xl"
          >
            <header className="a11y-popover-header flex items-center justify-between gap-2 bg-navy px-4 py-3 text-white">
              <div className="flex items-center gap-2">
                <Accessibility className="size-5 shrink-0" aria-hidden />
                <h2 id={titleId} className="text-base font-bold leading-tight">
                  {t("a11y_title")}
                </h2>
              </div>
              <div className="flex items-center gap-2">
                <button
                  type="button"
                  onClick={resetAll}
                  disabled={!hasActiveAdjustments}
                  className="inline-flex items-center gap-1 rounded-md border border-white/25 px-2 py-1 text-xs font-semibold text-white transition-colors hover:bg-white/15 disabled:cursor-not-allowed disabled:opacity-45"
                >
                  <RotateCcw className="size-3" aria-hidden />
                  {t("a11y_reset_all")}
                </button>
                <button
                  type="button"
                  onClick={() => {
                    setOpen(false);
                    triggerRef.current?.focus();
                  }}
                  aria-label={t("a11y_close")}
                  className="inline-flex size-7 items-center justify-center rounded-md text-white/90 hover:bg-white/15 hover:text-white"
                >
                  <X className="size-4" aria-hidden />
                </button>
              </div>
            </header>

            <div className="flex-1 space-y-2.5 overflow-y-auto p-3">
              <Section
                title={t("a11y_sec_color")}
                expanded={sections.color}
                onToggle={() => toggleSection("color")}
              >
                <A11yTile
                  icon={<Contrast className="size-5" />}
                  label={t("a11y_high_contrast")}
                  onClick={toggleHighContrast}
                  active={settings.highContrast}
                  isToggle
                />
                <A11yTile
                  icon={<Moon className="size-5" />}
                  label={t("a11y_dark_contrast")}
                  onClick={toggleDarkContrast}
                  active={settings.darkContrast}
                  isToggle
                />
                <A11yTile
                  icon={<Link2 className="size-5" />}
                  label={t("a11y_highlight_links")}
                  onClick={toggleHighlightLinks}
                  active={settings.highlightLinks}
                  isToggle
                />
                <A11yTile
                  icon={<EyeOff className="size-5" />}
                  label={t("a11y_invert")}
                  onClick={toggleInvert}
                  active={settings.invert}
                  isToggle
                />
                <A11yTile
                  icon={<Droplet className="size-5" />}
                  label={t("a11y_saturation")}
                  onClick={cycleSaturation}
                  active={settings.saturation !== "normal"}
                  isToggle
                  badge={satBadge}
                />
              </Section>

              <Section
                title={t("a11y_sec_text")}
                expanded={sections.text}
                onToggle={() => toggleSection("text")}
              >
                <A11yTile
                  icon={<ALargeSmall className="size-5" />}
                  label={t("a11y_inc_text")}
                  onClick={increaseText}
                  disabled={settings.textScale >= TEXT_SCALE_MAX}
                  badge={settings.textScale > TEXT_SCALE_DEFAULT ? textBadge : undefined}
                />
                <A11yTile
                  icon={<ALargeSmall className="size-4" />}
                  label={t("a11y_dec_text")}
                  onClick={decreaseText}
                  disabled={settings.textScale <= TEXT_SCALE_MIN}
                  badge={settings.textScale < TEXT_SCALE_DEFAULT ? textBadge : undefined}
                />
                <A11yTile
                  icon={<RotateCcw className="size-5" />}
                  label={t("a11y_reset_text")}
                  onClick={resetText}
                  disabled={
                    settings.textScale === TEXT_SCALE_DEFAULT &&
                    settings.lineHeight === "normal" &&
                    settings.textSpacing === "normal"
                  }
                />
                <A11yTile
                  icon={<AlignJustify className="size-5" />}
                  label={t("a11y_line_height")}
                  onClick={cycleLineHeight}
                  active={settings.lineHeight !== "normal"}
                  isToggle
                  badge={lineBadge}
                />
                <A11yTile
                  icon={<MoveHorizontal className="size-5" />}
                  label={t("a11y_text_spacing")}
                  onClick={cycleTextSpacing}
                  active={settings.textSpacing !== "normal"}
                  isToggle
                  badge={spacingBadge}
                />
              </Section>

              <Section
                title={t("a11y_sec_nav")}
                expanded={sections.nav}
                onToggle={() => toggleSection("nav")}
              >
                <A11yTile
                  icon={<MousePointer2 className="size-5" />}
                  label={t("a11y_big_cursor")}
                  onClick={toggleBigCursor}
                  active={settings.bigCursor}
                  isToggle
                />
                <A11yTile
                  icon={<ImageOff className="size-5" />}
                  label={t("a11y_hide_image")}
                  onClick={toggleHideImages}
                  active={settings.hideImages}
                  isToggle
                />
                <A11yTile
                  icon={<Volume2 className="size-5" />}
                  label={t("a11y_screen_reader")}
                  onClick={toggleScreenReader}
                  active={settings.screenReader}
                  isToggle
                  disabled={!speechSupported}
                  badge={
                    settings.screenReader
                      ? isSpeaking
                        ? "…"
                        : t("a11y_sr_active")
                      : undefined
                  }
                  title={!speechSupported ? t("a11y_sr_unsupported") : t("a11y_screen_reader")}
                />
              </Section>
            </div>
          </div>,
          document.body,
        )}
    </>
  );
}
