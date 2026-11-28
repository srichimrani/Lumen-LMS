import { Check, Circle } from "lucide-react";
import { passwordChecks } from "../../lib/validation";
import { cn } from "../../lib/cn";

export function PasswordChecklist({ value }: { value: string }) {
  return (
    <ul className="flex flex-wrap gap-x-4 gap-y-1">
      {passwordChecks(value).map((c) => (
        <li key={c.label} className={cn("flex items-center gap-1 text-xs", c.ok ? "text-ok" : "text-ink-3")}>
          {c.ok ? <Check size={12} strokeWidth={3} /> : <Circle size={10} />}
          {c.label}
        </li>
      ))}
    </ul>
  );
}
