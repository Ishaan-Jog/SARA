import { useEffect, useId, useRef, useState } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";
import { LogOut, UserRound, UserRoundPen } from "lucide-react";
import { useAuth } from "../lib/auth";
import { useI18n } from "../lib/i18n";
import { useDepartmentName } from "../lib/useDepartment";

export function AccountMenu({ light = false, onOpen }: { light?: boolean; onOpen?: () => void }) {
  const { user, signOut } = useAuth();
  const { t } = useI18n();
  const navigate = useNavigate();
  const location = useLocation();
  const department = useDepartmentName(user?.department_id);
  const [open, setOpen] = useState(false);
  const root = useRef<HTMLDivElement>(null);
  const trigger = useRef<HTMLButtonElement>(null);
  const id = useId();

  useEffect(() => { setOpen(false); }, [location.key, user?.id]);
  useEffect(() => {
    if (!open) return;
    function outside(event: Event) {
      if (!root.current?.contains(event.target as Node)) setOpen(false);
    }
    function escape(event: KeyboardEvent) {
      if (event.key === "Escape") {
        setOpen(false);
        trigger.current?.focus();
      }
    }
    document.addEventListener("pointerdown", outside);
    document.addEventListener("focusin", outside);
    document.addEventListener("keydown", escape);
    return () => {
      document.removeEventListener("pointerdown", outside);
      document.removeEventListener("focusin", outside);
      document.removeEventListener("keydown", escape);
    };
  }, [open]);

  if (!user) return null;
  const action = "flex w-full items-center gap-3 rounded-lg px-3 py-2.5 text-left font-medium hover:bg-sky focus-visible:bg-sky";
  return (
    <div ref={root} className="relative shrink-0">
      <button type="button" ref={trigger} aria-label={t("account_menu")} title={t("account_menu")}
        aria-expanded={open} aria-controls={open ? id : undefined}
        onClick={() => { if (!open) onOpen?.(); setOpen(!open); }}
        className={`flex size-10 items-center justify-center rounded-full border transition-colors ${light
          ? "border-white/30 bg-white/10 text-white hover:bg-white/20 aria-expanded:bg-white/20"
          : "border-line bg-sky text-navy hover:border-primary aria-expanded:border-primary"}`}>
        <UserRound className="size-5" aria-hidden />
      </button>
      {open && (
        <div id={id} role="group" aria-label={t("account_menu")}
          className="absolute right-0 top-full z-50 mt-2 w-64 max-w-[calc(100vw-2rem)] overflow-y-auto max-h-[calc(100dvh-5rem)] rounded-2xl border border-line bg-white text-ink shadow-xl">
          <div className="border-b border-line px-5 py-4">
            <p className="font-semibold text-navy [overflow-wrap:anywhere]"><bdi>{user.username}</bdi></p>
            <p className="text-sm text-muted [overflow-wrap:anywhere]">
              {t(`role_${user.role}`)}
              {user.role === "officer" && department && ` · ${department}`}
            </p>
          </div>
          <div className="p-2">
            <Link className={action} to="/profile" onClick={() => setOpen(false)}>
              <UserRoundPen className="size-4.5" aria-hidden />{t("edit_profile")}
            </Link>
            <button type="button" className={action}
              onClick={() => { signOut(); navigate("/signin", { replace: true }); }}>
              <LogOut className="size-4.5" aria-hidden />{t("nav_signout")}
            </button>
          </div>
        </div>
      )}
    </div>
  );
}
