import { useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { ShieldCheck } from "lucide-react";
import { api, ApiError } from "../../lib/api";
import { validatePassword } from "../../lib/validation";
import { Button } from "../../components/ui/Button";
import { TextField } from "../../components/ui/Field";
import { Alert } from "../../components/ui/Feedback";
import { PageHeader, Section } from "../../components/ui/Layout";
import { PasswordChecklist } from "../../components/ui/PasswordChecklist";
import { useToast } from "../../components/ui/Toast";

type K = "current_password" | "new_password" | "confirm_password";
const EMPTY = { current_password: "", new_password: "", confirm_password: "" };

export default function ChangePassword() {
  const toast = useToast();
  const [form, setForm] = useState(EMPTY);
  const [errors, setErrors] = useState<Partial<Record<K, string>>>({});
  const [formError, setFormError] = useState("");
  const [saving, setSaving] = useState(false);

  const set = (k: K) => (e: React.ChangeEvent<HTMLInputElement>) => {
    setForm((f) => ({ ...f, [k]: e.target.value }));
    if (errors[k]) setErrors((x) => ({ ...x, [k]: "" }));
  };

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    const errs: Partial<Record<K, string>> = {
      current_password: form.current_password ? "" : "Enter your current password.",
      new_password:
        validatePassword(form.new_password) ||
        (form.new_password && form.new_password === form.current_password ? "New password must be different from the current password." : ""),
      confirm_password: form.confirm_password !== form.new_password ? "Passwords do not match." : "",
    };
    setErrors(errs);
    setFormError("");
    if (Object.values(errs).some(Boolean)) return;
    setSaving(true);
    try {
      const r = await api.profile.changePassword(form);
      setForm(EMPTY);
      toast("success", r.message);
    } catch (err) {
      if (err instanceof ApiError && err.message.toLowerCase().includes("current password")) setErrors({ current_password: err.message });
      else if (err instanceof ApiError && Object.keys(err.fieldErrors).length) setErrors(err.fieldErrors);
      else setFormError(err instanceof Error ? err.message : "Could not update your password.");
    } finally {
      setSaving(false);
    }
  };

  return (
    <>
      <PageHeader title="Password" description="Change the password you use to sign in." />
      <div className="grid grid-cols-1 items-start gap-6 lg:grid-cols-[1fr_300px]">
        <Section title="Change password">
          <form onSubmit={submit} noValidate className="space-y-4 p-4 sm:p-5">
            {formError && <Alert tone="error">{formError}</Alert>}
            <TextField label="Current password" type="password" autoComplete="current-password" value={form.current_password} onChange={set("current_password")} error={errors.current_password} />
            <TextField label="New password" type="password" autoComplete="new-password" value={form.new_password} onChange={set("new_password")} error={errors.new_password} hint={<PasswordChecklist value={form.new_password} />} />
            <TextField label="Confirm new password" type="password" autoComplete="new-password" value={form.confirm_password} onChange={set("confirm_password")} error={errors.confirm_password} />
            <div className="flex justify-end border-t border-line pt-4">
              <Button type="submit" variant="primary" loading={saving}>
                Update password
              </Button>
            </div>
          </form>
        </Section>
        <aside className="space-y-3 text-sm text-ink-2">
          <div className="panel p-4">
            <ShieldCheck size={18} className="mb-2 text-ok" />
            <p className="font-medium text-ink">Signed out elsewhere</p>
            <p className="mt-1">When you change your password, any other devices signed in to your account are signed out. This device stays signed in.</p>
          </div>
          <p className="px-1 text-ink-3">
            Forgot your current password?{" "}
            <Link to="/forgot-password" className="text-accent hover:underline">
              Reset it by email
            </Link>
            .
          </p>
        </aside>
      </div>
    </>
  );
}
