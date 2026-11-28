import { useEffect, useRef, useState, type ReactNode } from "react";
import { cn } from "../../lib/cn";

export function RowMenu({ trigger, label, items }: { trigger: ReactNode; label: string; items: { label: string; icon?: ReactNode; danger?: boolean; onSelect: () => void }[] }) {
  const [open, setOpen] = useState(false);
  const [pos, setPos] = useState<{ top?: number; bottom?: number; right: number }>({ right: 0 });
  const ref = useRef<HTMLDivElement>(null);
  const btn = useRef<HTMLButtonElement>(null);
  // Position the menu against the viewport so table scrollers can't clip it; flip up near the bottom edge.
  const place = () => {
    const r = btn.current?.getBoundingClientRect();
    if (!r) return;
    const right = Math.max(8, window.innerWidth - r.right);
    setPos(window.innerHeight - r.bottom < 40 + items.length * 34 ? { bottom: window.innerHeight - r.top + 4, right } : { top: r.bottom + 4, right });
  };
  useEffect(() => {
    if (!open) return;
    const close = (e: MouseEvent) => !ref.current?.contains(e.target as Node) && setOpen(false);
    const esc = (e: KeyboardEvent) => e.key === "Escape" && setOpen(false);
    document.addEventListener("mousedown", close);
    document.addEventListener("keydown", esc);
    const hide = () => setOpen(false);
    window.addEventListener("scroll", hide, true);
    window.addEventListener("resize", hide);
    return () => {
      window.removeEventListener("scroll", hide, true);
      window.removeEventListener("resize", hide);
      document.removeEventListener("mousedown", close);
      document.removeEventListener("keydown", esc);
    };
  }, [open]);
  return (
    <div ref={ref} className="relative inline-block text-left">
      <button ref={btn} onClick={() => { if (!open) place(); setOpen((o) => !o); }} className="inline-flex h-7 w-7 items-center justify-center rounded text-ink-3 hover:bg-subtle hover:text-ink" aria-label={label} aria-haspopup="menu" aria-expanded={open}>
        {trigger}
      </button>
      {open && (
        <div role="menu" style={pos} className="fixed z-40 w-48 overflow-hidden rounded-lg border border-line bg-surface py-1 shadow-pop">
          {items.map((it) => (
            <button
              key={it.label}
              role="menuitem"
              onClick={() => { setOpen(false); it.onSelect(); }}
              className={cn("flex w-full items-center gap-2 px-3 py-1.5 text-left text-sm", it.danger ? "text-danger hover:bg-danger-soft" : "text-ink hover:bg-subtle")}
            >
              <span className={it.danger ? "" : "text-ink-3"}>{it.icon}</span>
              {it.label}
            </button>
          ))}
        </div>
      )}
    </div>
  );
}
