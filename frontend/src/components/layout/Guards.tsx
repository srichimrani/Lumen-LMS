import type { ReactNode } from "react";
import { Navigate, useLocation } from "react-router-dom";
import { homeFor, loginPathFor, useAuth } from "../../lib/auth";
import type { Role } from "../../lib/types";
import { PageLoader } from "../ui/Spinner";

/** Client-side guard for UX only; every API call is also checked on the server. */
export function RequireRole({ role, children }: { role: Role; children: ReactNode }) {
  const { user, status, sessionExpired } = useAuth();
  const location = useLocation();
  if (status === "loading") return <PageLoader label="Checking your session" />;
  if (!user) {
    return (
      <Navigate
        to={`${loginPathFor(role)}?next=${encodeURIComponent(location.pathname + location.search)}`}
        replace
        state={{ expired: sessionExpired }}
      />
    );
  }
  if (user.role !== role) return <Navigate to={homeFor(user)} replace />;
  return <>{children}</>;
}

/** For login/register pages: signed-in users go straight to their dashboard. */
export function GuestOnly({ children }: { children: ReactNode }) {
  const { user, status } = useAuth();
  if (status === "loading") return <PageLoader label="Checking your session" />;
  if (user) return <Navigate to={homeFor(user)} replace />;
  return <>{children}</>;
}

export function RootRedirect() {
  const { user, status } = useAuth();
  if (status === "loading") return <PageLoader label="Checking your session" />;
  return <Navigate to={user ? homeFor(user) : "/login"} replace />;
}
