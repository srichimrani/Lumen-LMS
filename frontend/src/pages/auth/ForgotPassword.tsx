import { useState, type FormEvent } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { MailCheck, ServerCog, Terminal } from "lucide-react";
import { api, ApiError } from "../../lib/api";
import type { ForgotPasswordResult } from "../../lib/types";
import { validateEmail } from "../../lib/validation";
import { useConfig } from "../../lib/config";
import { AuthLayout } from "../../components/layout/AuthLayout";
import { Button } from "../../components/ui/Button";
import { TextField } from "../../components/ui/Field";
import { Alert } from "../../components/ui/Feedback";

const RESULT_UI = {
  email: { Icon: MailCheck, title: "Check your inbox", tone: "text-ok bg-ok-soft" },
  console: { Icon: Terminal, title: "Reset link printed in server console", tone: "text-warn bg-warn-soft" },
  unavailable: { Icon: ServerCog, title: "Email isn't set up yet", tone: "text-warn bg-warn-soft" },
} as const;

export default function ForgotPassword() {
  const minutes = useConfig().reset_token_minutes;
  const teacher = useSearchParams()[0].get("portal") === "teacher";
  const back = teacher ? "/teacher/login" : "/login";
  const [email, setEmail] = useState("");
  const [error, setError] = useState("");
  const [formError, setFormError] = useState("");
  const [loading, setLoading] = useState(false);
  const [result, setResult] = useState<ForgotPasswordResult | null>(null);

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    const err = validateEmail(email);
    setError(err);
    setFormError("");
    if (err) return;
    setLoading(true);
    try {
      setResult(await api.auth.forgotPassword(email.trim()));
    } catch (e) {
      setFormError(e instanceof ApiError ? e.message : "Something went wrong. Please try again.");
    } finally {
      setLoading(false);
    }
  };

  if (result) {
    const ui = RESULT_UI[result.delivery];
    return (
      <AuthLayout title="Reset your password" footer={<Link to={back} className="font-medium text-accent hover:underline">{teacher ? "Back to Teacher sign in" : "Back to sign in"}</Link>}>
        <div className="flex flex-col items-start gap-3">
          <span className={`flex h-9 w-9 items-center justify-center rounded-lg ${ui.tone}`}>
            <ui.Icon size={18} />
          </span>
          <div>
            <p className="font-medium">{ui.title}</p>
            <p className="mt-1 text-sm text-ink-2">{result.message}</p>
          </div>
          {result.delivery === "email" && (
            <p className="text-sm text-ink-3">The link expires in {minutes} minutes. Didn't get it? Check your spam folder, or{" "}
              <button className="text-accent hover:underline" onClick={() => setResult(null)}>try again</button>.
            </p>
          )}
        </div>
      </AuthLayout>
    );
  }

  return (
    <AuthLayout
      title="Reset your password"
      subtitle="Enter the email you use to sign in and we'll send you a link to choose a new password."
      footer={<Link to={back} className="font-medium text-accent hover:underline">{teacher ? "Back to Teacher sign in" : "Back to sign in"}</Link>}
    >
      <form onSubmit={submit} noValidate className="space-y-4">
        {formError && <Alert tone="error">{formError}</Alert>}
        <TextField label="Email" type="email" autoComplete="email" autoFocus value={email} onChange={(e) => setEmail(e.target.value)} error={error} placeholder="name@university.edu" />
        <Button type="submit" variant="primary" className="w-full" loading={loading}>
          Send reset link
        </Button>
      </form>
    </AuthLayout>
  );
}
