import { Compass } from "lucide-react";
import { useAuth, homeFor } from "../lib/auth";
import { ButtonLink } from "../components/ui/Button";

export function NotFound({ inApp = false }: { inApp?: boolean }) {
  const { user } = useAuth();
  return (
    <div className={inApp ? "py-16" : "flex min-h-screen items-center justify-center px-4"}>
      <div className="mx-auto max-w-sm text-center">
        <div className="mx-auto mb-4 flex h-11 w-11 items-center justify-center rounded-lg border border-line bg-surface text-ink-3">
          <Compass size={20} />
        </div>
        <h1 className="text-xl font-semibold">Page not found</h1>
        <p className="mt-1.5 text-sm text-ink-2">The page you're looking for doesn't exist, or it may have been removed.</p>
        <ButtonLink to={user ? homeFor(user) : "/login"} variant="primary" className="mt-5">
          {user ? "Go to dashboard" : "Go to sign in"}
        </ButtonLink>
      </div>
    </div>
  );
}

export default function NotFoundPage() {
  return <NotFound />;
}
