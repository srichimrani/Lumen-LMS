import { useEffect, useState, type FormEvent } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { LinkIcon } from "lucide-react";
import { api, ApiError } from "../../lib/api";
import { useAuth } from "../../lib/auth";
import { validatePassword } from "../../lib/validation";
import { useConfig } from "../../lib/config";
import { AuthLayout } from "../../components/layout/AuthLayout";
import { Button, ButtonLink } from "../../components/ui/Button";
import { TextField } from "../../components/ui/Field";
import { Alert } from "../../components/ui/Feedback";
import { PasswordChecklist } from "../../components/ui/PasswordChecklist";
import { PageLoader } from "../../components/ui/Spinner";

export default function ResetPassword() {
  const [params] = useSearchParams();
  const token = params.get("token") ?? "";
  const minutes = useConfig().reset_token_minutes;
  const navigate = useNavigate();
  const { user, logout } = useAuth();
  const [check, setCheck] = useState<"checking" | "valid" | "invalid">(token ? "checking" : "invalid");
  const [invalidMsg, setInvalidMsg] = useState("This reset link is missing its token. Please use the link from your email.");
  const [pw, setPw] = useState("");
  const [confirm, setConfirm] = useState("");
  const [errors, setErrors] = useState<{ pw?: string; confirm?: string }>({});
  const [formError, setFormError] = useState("");
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    if (!token) return;
    api.auth
      .validateResetToken(token)
      .then(() => setCheck("valid"))
      .catch((e) => {
        setInvalidMsg(e instanceof ApiError ? e.message : "This reset link could not be verified.");
        setCheck("invalid");
      });
  }, [token]);

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    const errs = { pw: validatePassword(pw), confirm: confirm !== pw ? "Passwords do not match." : "" };
    setErrors(errs);
    setFormError("");
    if (errs.pw || errs.confirm) return;
    setLoading(true);
    try {
      const r = await api.auth.resetPassword(token, pw, confirm);
      if (user) await logout();
      navigate(r.role === "teacher" ? "/teacher/login" : "/login", { replace: true, state: { reset: true } });
    } catch (e) {
      if (e instanceof ApiError && e.status === 400 && !Object.keys(e.fieldErrors).length) {
        setInvalidMsg(e.message);
        setCheck("invalid");
      } else setFormError(e instanceof ApiError ? e.message : "Something went wrong. Please try again.");
    } finally {
      setLoading(false);
    }
  };

  if (check === "checking") return <PageLoader label="Verifying your reset link" />;

  if (check === "invalid") {
    return (
      <AuthLayout title="Link no longer valid" footer={<Link to="/login" className="font-medium text-accent hover:underline">Back to sign in</Link>}>
        <div className="space-y-4">
          <div className="flex gap-3">
            <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-warn-soft text-warn">
              <LinkIcon size={17} />
            </span>
            <p className="text-sm text-ink-2">{invalidMsg} Reset links expire after {minutes} minutes and can only be used once.</p>
          </div>
          <ButtonLink to="/forgot-password" variant="primary" className="w-full">
            Request a new link
          </ButtonLink>
        </div>
      </AuthLayout>
    );
  }

  return (
    <AuthLayout title="Choose a new password" subtitle="After resetting, you'll be signed out on all devices.">
      <form onSubmit={submit} noValidate className="space-y-4">
        {formError && <Alert tone="error">{formError}</Alert>}
        <TextField label="New password" type="password" autoComplete="new-password" autoFocus value={pw} onChange={(e) => setPw(e.target.value)} error={errors.pw} hint={<PasswordChecklist value={pw} />} />
        <TextField label="Confirm new password" type="password" autoComplete="new-password" value={confirm} onChange={(e) => setConfirm(e.target.value)} error={errors.confirm} />
        <Button type="submit" variant="primary" className="w-full" loading={loading}>
          Reset password
        </Button>
      </form>
    </AuthLayout>
  );
}
