import type { ReactNode } from "react";
import { Link } from "react-router-dom";
import { ChevronLeft } from "lucide-react";
import { cn } from "../../lib/cn";

export function PageHeader({
  title,
  description,
  actions,
  back,
}: {
  title: ReactNode;
  description?: ReactNode;
  actions?: ReactNode;
  back?: { to: string; label: string };
}) {
  return (
    <header className="mb-6">
      {back && (
        <Link to={back.to} className="mb-3 inline-flex items-center gap-1 text-sm text-ink-3 hover:text-ink">
          <ChevronLeft size={15} />
          {back.label}
        </Link>
      )}
      <div className="flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
        <div className="min-w-0">
          <h1 className="text-2xl font-semibold">{title}</h1>
          {description && <p className="mt-1 text-base text-ink-2">{description}</p>}
        </div>
        {actions && <div className="flex shrink-0 flex-wrap gap-2">{actions}</div>}
      </div>
    </header>
  );
}

export function Section({
  title,
  action,
  children,
  className,
  bodyClass,
}: {
  title?: ReactNode;
  action?: ReactNode;
  children: ReactNode;
  className?: string;
  bodyClass?: string;
}) {
  return (
    <section className={cn("panel", className)}>
      {title && (
        <div className="flex min-h-[48px] items-center justify-between gap-3 border-b border-line px-4 py-2.5">
          <h2 className="text-base font-semibold">{title}</h2>
          {action}
        </div>
      )}
      <div className={bodyClass}>{children}</div>
    </section>
  );
}

export function StatStrip({ items }: { items: { label: string; value: ReactNode; hint?: ReactNode }[] }) {
  const cols = items.length === 3 ? "sm:grid-cols-3" : "grid-cols-2 lg:grid-cols-4";
  return (
    <div className={cn("grid gap-px overflow-hidden rounded-lg border border-line bg-line", cols)}>
      {items.map((it) => (
        <div key={it.label} className="bg-surface px-4 py-3.5">
          <p className="text-sm text-ink-3">{it.label}</p>
          <p className="tabular mt-1 text-2xl font-semibold">{it.value}</p>
          {it.hint && <div className="mt-0.5 text-xs text-ink-3">{it.hint}</div>}
        </div>
      ))}
    </div>
  );
}

export function DetailList({ items }: { items: { label: string; value: ReactNode }[] }) {
  return (
    <dl className="divide-y divide-line">
      {items.map((it) => (
        <div key={it.label} className="flex items-start justify-between gap-4 px-4 py-2.5 text-sm">
          <dt className="shrink-0 text-ink-3">{it.label}</dt>
          <dd className="min-w-0 text-right text-ink">{it.value}</dd>
        </div>
      ))}
    </dl>
  );
}

export function Segmented<T extends string>({
  value,
  onChange,
  options,
}: {
  value: T;
  onChange: (v: T) => void;
  options: { value: T; label: string; count?: number }[];
}) {
  return (
    <div className="inline-flex max-w-full overflow-x-auto rounded border border-line bg-subtle p-0.5" role="tablist">
      {options.map((o) => (
        <button
          key={o.value}
          role="tab"
          aria-selected={value === o.value}
          onClick={() => onChange(o.value)}
          className={cn(
            "flex h-7 items-center gap-1.5 whitespace-nowrap rounded-[5px] px-2.5 text-sm font-medium transition-colors",
            value === o.value ? "bg-surface text-ink shadow-xs" : "text-ink-2 hover:text-ink",
          )}
        >
          {o.label}
          {o.count !== undefined && <span className="tabular text-xs text-ink-3">{o.count}</span>}
        </button>
      ))}
    </div>
  );
}

export function Avatar({ name, size = 32 }: { name: string; size?: number }) {
  const initials = name
    .replace(/^(dr|prof|mr|ms|mrs)\.?\s+/i, "")
    .split(/\s+/)
    .filter(Boolean);
  const text = ((initials[0]?.[0] ?? "") + (initials.length > 1 ? initials[initials.length - 1][0] : "")).toUpperCase();
  // Stable muted hue per name.
  const hue = [...name].reduce((h, c) => (h * 31 + c.charCodeAt(0)) % 360, 7);
  return (
    <span
      className="inline-flex shrink-0 items-center justify-center rounded-full font-semibold"
      style={{ width: size, height: size, fontSize: size * 0.38, background: `hsl(${hue} 30% 92%)`, color: `hsl(${hue} 35% 30%)` }}
      aria-hidden
    >
      {text}
    </span>
  );
}

export function FileBadge({ name }: { name: string }) {
  const ext = name.split(".").pop()?.toLowerCase();
  const isPdf = ext === "pdf";
  return (
    <span
      className={cn(
        "inline-flex h-8 w-8 shrink-0 items-center justify-center rounded border text-[10px] font-bold uppercase tracking-wide",
        isPdf ? "border-danger/20 bg-danger-soft text-danger" : "border-accent/20 bg-accent-soft text-accent-ink",
      )}
      aria-hidden
    >
      {isPdf ? "PDF" : "DOC"}
    </span>
  );
}
