/** SARA wordmark: a speech line that turns into an S, in saffron on navy. */
export function Logo({ light = false }: { light?: boolean }) {
  return (
    <span className="inline-flex items-center gap-2">
      <svg viewBox="0 0 32 32" className="size-8" aria-hidden>
        <rect width="32" height="32" rx="7" fill={light ? "#FFFFFF" : "#172B4D"} />
        <path d="M9 21c2 1.6 4.3 2.4 7 2.4 3.6 0 6-1.7 6-4.3 0-5.6-12-3.2-12-8.4C10 8.4 12.3 7 15.5 7c2.3 0 4.4.7 6 1.9"
          fill="none" stroke="#E9A34A" strokeWidth="2.6" strokeLinecap="round" />
      </svg>
      <span className={`text-xl font-bold tracking-tight ${light ? "text-white" : "text-navy"}`}>SARA</span>
    </span>
  );
}
