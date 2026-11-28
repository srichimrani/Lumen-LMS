import type { ReactNode } from "react";
import { Link } from "react-router-dom";
import { ChevronRight } from "lucide-react";
import { formatTime } from "../lib/format";

/** A list row with a compact calendar block for the deadline. */
export function DeadlineRow({ to, deadline, title, meta, right }: { to: string; deadline: string; title: string; meta: ReactNode; right?: ReactNode }) {
  const d = new Date(deadline);
  return (
    <li>
      <Link to={to} className="group flex items-center gap-3.5 px-4 py-3 hover:bg-canvas/70">
        <div className="flex w-11 shrink-0 flex-col items-center rounded border border-line bg-surface py-1 leading-none">
          <span className="text-2xs font-semibold uppercase text-ink-3">{d.toLocaleString(undefined, { month: "short" })}</span>
          <span className="tabular mt-0.5 text-lg font-semibold text-ink">{d.getDate()}</span>
        </div>
        <div className="min-w-0 flex-1">
          <p className="truncate font-medium text-ink group-hover:text-accent">{title}</p>
          <p className="mt-0.5 truncate text-sm text-ink-3">
            {meta} · {formatTime(deadline)}
          </p>
        </div>
        {right && <div className="hidden shrink-0 sm:block">{right}</div>}
        <ChevronRight size={16} className="shrink-0 text-ink-3" />
      </Link>
    </li>
  );
}
