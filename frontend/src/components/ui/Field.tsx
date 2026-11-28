import { forwardRef, useId, useState, type InputHTMLAttributes, type ReactNode, type TextareaHTMLAttributes } from "react";
import { Eye, EyeOff } from "lucide-react";
import { cn } from "../../lib/cn";

const control =
  "block w-full rounded border bg-surface px-3 text-base text-ink placeholder:text-ink-3 shadow-xs transition-colors focus:outline-none focus:ring-2 focus:ring-accent/25 disabled:bg-subtle disabled:text-ink-3";
const stateCls = (err?: string) =>
  err ? "border-danger focus:border-danger focus:ring-danger/20" : "border-line-strong focus:border-accent";

interface FieldProps {
  label: string;
  error?: string;
  hint?: ReactNode;
  optional?: boolean;
  trailing?: ReactNode;
}

function FieldShell({ id, label, error, hint, optional, trailing, children }: FieldProps & { id: string; children: ReactNode }) {
  return (
    <div className="space-y-1.5">
      <div className="flex items-baseline justify-between gap-2">
        <label htmlFor={id} className="text-sm font-medium text-ink">
          {label}
          {optional && <span className="ml-1 font-normal text-ink-3">(optional)</span>}
        </label>
        {trailing}
      </div>
      {children}
      {error ? (
        <p id={`${id}-error`} className="text-sm text-danger">
          {error}
        </p>
      ) : hint ? (
        <div id={`${id}-hint`} className="text-sm text-ink-3">
          {hint}
        </div>
      ) : null}
    </div>
  );
}

export const TextField = forwardRef<HTMLInputElement, InputHTMLAttributes<HTMLInputElement> & FieldProps>(
  ({ label, error, hint, optional, trailing, className, type, ...rest }, ref) => {
    const id = useId();
    const [show, setShow] = useState(false);
    const isPassword = type === "password";
    return (
      <FieldShell id={id} label={label} error={error} hint={hint} optional={optional} trailing={trailing}>
        <div className="relative">
          <input
            ref={ref}
            id={id}
            type={isPassword && show ? "text" : type}
            aria-invalid={!!error}
            aria-describedby={error ? `${id}-error` : hint ? `${id}-hint` : undefined}
            className={cn(control, "h-9", stateCls(error), isPassword && "pr-10", className)}
            {...rest}
          />
          {isPassword && (
            <button
              type="button"
              onClick={() => setShow((s) => !s)}
              className="absolute inset-y-0 right-0 flex w-9 items-center justify-center text-ink-3 hover:text-ink"
              aria-label={show ? "Hide password" : "Show password"}
              tabIndex={-1}
            >
              {show ? <EyeOff size={16} /> : <Eye size={16} />}
            </button>
          )}
        </div>
      </FieldShell>
    );
  },
);
TextField.displayName = "TextField";

export const TextArea = forwardRef<HTMLTextAreaElement, TextareaHTMLAttributes<HTMLTextAreaElement> & FieldProps>(
  ({ label, error, hint, optional, trailing, className, ...rest }, ref) => {
    const id = useId();
    return (
      <FieldShell id={id} label={label} error={error} hint={hint} optional={optional} trailing={trailing}>
        <textarea
          ref={ref}
          id={id}
          aria-invalid={!!error}
          className={cn(control, "py-2 leading-relaxed", stateCls(error), className)}
          {...rest}
        />
      </FieldShell>
    );
  },
);
TextArea.displayName = "TextArea";

export function Checkbox({
  label,
  description,
  ...rest
}: InputHTMLAttributes<HTMLInputElement> & { label: string; description?: string }) {
  const id = useId();
  return (
    <div className="flex items-start gap-2.5">
      <input
        id={id}
        type="checkbox"
        className="mt-[3px] h-4 w-4 rounded-[4px] border-line-strong text-accent accent-[rgb(var(--accent))]"
        {...rest}
      />
      <label htmlFor={id} className="text-sm">
        <span className="font-medium text-ink">{label}</span>
        {description && <span className="block text-ink-3">{description}</span>}
      </label>
    </div>
  );
}

export const inputClass = cn(control, "h-9 border-line-strong focus:border-accent");
