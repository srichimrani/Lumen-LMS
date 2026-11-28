import { forwardRef, type ButtonHTMLAttributes, type ReactNode } from "react";
import { Link, type LinkProps } from "react-router-dom";
import { cn } from "../../lib/cn";
import { Spinner } from "./Spinner";

type Variant = "primary" | "secondary" | "ghost" | "danger";
type Size = "sm" | "md";

const base =
  "inline-flex items-center justify-center gap-1.5 whitespace-nowrap rounded font-medium transition-colors disabled:cursor-not-allowed disabled:opacity-55 select-none";
const variants: Record<Variant, string> = {
  primary: "bg-accent text-white hover:bg-accent-hover shadow-xs",
  secondary: "bg-surface text-ink border border-line-strong hover:bg-subtle shadow-xs",
  ghost: "text-ink-2 hover:bg-subtle hover:text-ink",
  danger: "bg-danger text-white hover:bg-danger/90 shadow-xs",
};
const sizes: Record<Size, string> = {
  sm: "h-8 px-2.5 text-sm",
  md: "h-9 px-3.5 text-base",
};

interface Common {
  variant?: Variant;
  size?: Size;
  icon?: ReactNode;
  className?: string;
}

export const Button = forwardRef<
  HTMLButtonElement,
  ButtonHTMLAttributes<HTMLButtonElement> & Common & { loading?: boolean }
>(({ variant = "secondary", size = "md", icon, loading, className, children, disabled, ...rest }, ref) => (
  <button
    ref={ref}
    className={cn(base, variants[variant], sizes[size], className)}
    disabled={disabled || loading}
    {...rest}
  >
    {loading ? <Spinner className="h-3.5 w-3.5" /> : icon}
    {children}
  </button>
));
Button.displayName = "Button";

export const buttonClass = (variant: Variant = "secondary", size: Size = "md") => cn(base, variants[variant], sizes[size]);

export function ButtonLink({ variant = "secondary", size = "md", icon, className, children, ...rest }: LinkProps & Common) {
  return (
    <Link className={cn(base, variants[variant], sizes[size], className)} {...rest}>
      {icon}
      {children}
    </Link>
  );
}
