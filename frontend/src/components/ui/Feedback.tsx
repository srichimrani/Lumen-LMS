import type { ReactNode } from "react";
import { AlertCircle, CheckCircle2, Info, TriangleAlert } from "lucide-react";
import { cn } from "../../lib/cn";

type Tone = "info" | "success" | "warning" | "error";
const tones: Record<Tone, { cls: string; Icon: typeof Info }> = {
  info: { cls: "bg-accent-soft text-accent-ink border-accent/15", Icon: Info },
  success: { cls: "bg-ok-soft text-ok border-ok/15", Icon: CheckCircle2 },
  warning: { cls: "bg-warn-soft text-warn border-warn/15", Icon: TriangleAlert },
  error: { cls: "bg-danger-soft text-danger border-danger/15", Icon: AlertCircle },
};

export function Alert({ tone = "info", title, children, className }: { tone?: Tone; title?: string; children?: ReactNode; className?: string }) {
  const { cls, Icon } = tones[tone];
  return (
    <div role={tone === "error" ? "alert" : "status"} className={cn("flex gap-2.5 rounded border px-3 py-2.5 text-sm", cls, className)}>
      <Icon size={16} className="mt-0.5 shrink-0" />
      <div className="min-w-0 space-y-0.5">
        {title && <p className="font-medium">{title}</p>}
        {children && <div className={cn(title && "opacity-90")}>{children}</div>}
      </div>
    </div>
  );
}

export function EmptyState({
  icon,
  title,
  children,
  action,
  className,
}: {
  icon?: ReactNode;
  title: string;
  children?: ReactNode;
  action?: ReactNode;
  className?: string;
}) {
  return (
    <div className={cn("flex flex-col items-center px-6 py-12 text-center", className)}>
      {icon && <div className="mb-3 flex h-10 w-10 items-center justify-center rounded-lg border border-line bg-subtle text-ink-3">{icon}</div>}
      <p className="font-medium text-ink">{title}</p>
      {children && <p className="mt-1 max-w-sm text-sm text-ink-3">{children}</p>}
      {action && <div className="mt-4">{action}</div>}
    </div>
  );
}

export function ErrorState({ error, onRetry }: { error: Error; onRetry?: () => void }) {
  return (
    <div className="panel flex flex-col items-center px-6 py-12 text-center">
      <div className="mb-3 flex h-10 w-10 items-center justify-center rounded-lg bg-danger-soft text-danger">
        <AlertCircle size={18} />
      </div>
      <p className="font-medium">We couldn't load this page</p>
      <p className="mt-1 max-w-sm text-sm text-ink-3">{error.message}</p>
      {onRetry && (
        <button onClick={onRetry} className="mt-4 text-sm font-medium text-accent hover:underline">
          Try again
        </button>
      )}
    </div>
  );
}
