import { useState, type FormEvent } from "react";
import { Link, NavLink, useLocation, useNavigate, useSearchParams } from "react-router-dom";
import { GraduationCap, Presentation } from "lucide-react";
import { ApiError } from "../../lib/api";
import { homeFor, useAuth } from "../../lib/auth";
import { cn } from "../../lib/cn";
import type { Role } from "../../lib/types";
import { validateEmail } from "../../lib/validation";
import { AuthLayout } from "../../components/layout/AuthLayout";
import { Button } from "../../components/ui/Button";
import { TextField } from "../../components/ui/Field";
import { Alert } from "../../components/ui/Feedback";

const COPY: Record<Role, { title: string; subtitle: string; placeholder: string }> = {
  student: {
    title: "Student sign in",
    subtitle: "View your assignments, submit work and track your submissions.",
    placeholder: "name@university.edu",
  },
  teacher: {
    title: "Teacher sign in",
    subtitle: "Manage assignments, review submissions and see your students.",
    placeholder: "name@faculty.university.edu",
  },
};

/** Lets the user pick the Student or Teacher portal. Each option is a real route. */
export function PortalSwitch({ portal, mode = "signin" }: { portal: Role; mode?: "signin" | "register" }) {
  const opts = [
    { role: "student" as const, to: mode === "signin" ? "/login" : "/register", label: "Student", icon: <GraduationCap size={15} /> },
    { role: "teacher" as const, to: mode === "signin" ? "/teacher/login" : "/teacher/register", label: "Teacher", icon: <Presentation size={15} /> },
  ];
  return (
    <div className="mb-6 grid grid-cols-2 rounded-lg border border-line bg-subtle p-1" role="tablist" aria-label={mode === "signin" ? "Sign in as" : "Register as"}>
      {opts.map((o) => (
        <NavLink
          key={o.role}
          to={o.to}
          replace
          role="tab"
          aria-selected={portal === o.role}
          className={cn(
            "flex h-9 items-center justify-center gap-2 rounded-md text-sm font-medium transition-colors",
            portal === o.role ? "bg-surface text-ink shadow-xs ring-1 ring-line" : "text-ink-2 hover:text-ink",
          )}
        >
          <span className={portal === o.role ? "text-accent" : "text-ink-3"}>{o.icon}</span>
          {o.label}
        </NavLink>
      ))}
    </div>
  );
}

export default function Login({ portal = "student" }: { portal?: Role }) {
  const { login } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const [params] = useSearchParams();
  const state = (location.state ?? {}) as { expired?: boolean; signedOut?: boolean; reset?: boolean };
  const copy = COPY[portal];

  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [errors, setErrors] = useState<{ email?: string; password?: string }>({});
  const [formError, setFormError] = useState("");
  const [wrongPortal, setWrongPortal] = useState(false);
  const [loading, setLoading] = useState(false);

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    const errs = { email: validateEmail(email), password: password ? "" : "Password is required." };
    setErrors(errs);
    setFormError("");
    setWrongPortal(false);
    if (errs.email || errs.password) return;
    setLoading(true);
    try {
      // The server checks the account's real role against this portal; the role is never taken from here.
      const user = await login(email.trim(), password, portal);
      const next = params.get("next");
      const allowed = next && next.startsWith(`/${user.role}`) && !next.includes("/login") ? next : homeFor(user);
      navigate(allowed, { replace: true });
    } catch (err) {
      if (err instanceof ApiError && err.status === 403) setWrongPortal(true);
      setFormError(err instanceof ApiError ? err.message : "Sign in failed. Please try again.");
      setPassword("");
    } finally {
      setLoading(false);
    }
  };

  const other = portal === "teacher" ? { to: "/login", label: "Go to Student sign in" } : { to: "/teacher/login", label: "Go to Teacher sign in" };

  return (
    <AuthLayout
      top={<PortalSwitch portal={portal} />}
      title={copy.title}
      subtitle={copy.subtitle}
      footer={
        portal === "student" ? (
          <>
            New student?{" "}
            <Link to="/register" className="font-medium text-accent hover:underline">
              Create an account
            </Link>
          </>
        ) : (
          <>
            New teacher?{" "}
            <Link to="/teacher/register" className="font-medium text-accent hover:underline">
              Register as Teacher
            </Link>
          </>
        )
      }
    >
      <form onSubmit={submit} noValidate className="space-y-4">
        {state.expired && !formError && <Alert tone="warning">Your session has expired. Please sign in again.</Alert>}
        {state.signedOut && !formError && <Alert tone="success">You've been signed out.</Alert>}
        {state.reset && !formError && <Alert tone="success">Your password has been reset. Sign in with your new password.</Alert>}
        {formError && (
          <Alert tone="error">
            {formError}
            {wrongPortal && (
              <>
                {" "}
                <Link to={other.to} replace className="font-medium underline">
                  {other.label}
                </Link>
              </>
            )}
          </Alert>
        )}
        <TextField
          label="Email"
          type="email"
          autoComplete="email"
          autoFocus
          value={email}
          onChange={(e) => setEmail(e.target.value)}
          error={errors.email}
          placeholder={copy.placeholder}
        />
        <TextField
          label="Password"
          type="password"
          autoComplete="current-password"
          value={password}
          onChange={(e) => setPassword(e.target.value)}
          error={errors.password}
          trailing={
            <Link to={portal === "teacher" ? "/forgot-password?portal=teacher" : "/forgot-password"} className="text-sm text-accent hover:underline">
              Forgot password?
            </Link>
          }
        />
        <Button type="submit" variant="primary" className="w-full" loading={loading}>
          {portal === "teacher" ? "Sign in as teacher" : "Sign in"}
        </Button>
      </form>
    </AuthLayout>
  );
}
