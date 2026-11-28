import { useState, type FormEvent } from "react";
import { api, ApiError } from "../../lib/api";
import { useAuth } from "../../lib/auth";
import { formatDate } from "../../lib/format";
import { validateEmail, validateName } from "../../lib/validation";
import { Button } from "../../components/ui/Button";
import { TextField } from "../../components/ui/Field";
import { Alert } from "../../components/ui/Feedback";
import { Avatar, DetailList, PageHeader, Section } from "../../components/ui/Layout";
import { Badge } from "../../components/ui/Badge";
import { useToast } from "../../components/ui/Toast";

export default function Profile() {
  const { user, setUser } = useAuth();
  const toast = useToast();
  const [form, setForm] = useState({ full_name: user!.full_name, email: user!.email, department: user!.department ?? "" });
  const [errors, setErrors] = useState<{ full_name?: string; email?: string }>({});
  const [formError, setFormError] = useState("");
  const [saving, setSaving] = useState(false);
  if (!user) return null;

  const isTeacher = user.role === "teacher";
  const dirty = form.full_name.trim() !== user.full_name || form.email.trim().toLowerCase() !== user.email || (isTeacher && form.department.trim() !== (user.department ?? ""));

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    const errs = { full_name: validateName(form.full_name), email: validateEmail(form.email) };
    setErrors(errs);
    setFormError("");
    if (errs.full_name || errs.email) return;
    setSaving(true);
    try {
      const u = await api.profile.update({ full_name: form.full_name.trim(), email: form.email.trim(), ...(isTeacher ? { department: form.department.trim() || null } : {}) });
      setUser(u);
      setForm({ full_name: u.full_name, email: u.email, department: u.department ?? "" });
      toast("success", "Profile updated.");
    } catch (err) {
      if (err instanceof ApiError && err.status === 409) setErrors({ email: err.message });
      else if (err instanceof ApiError && Object.keys(err.fieldErrors).length) setErrors(err.fieldErrors);
      else setFormError(err instanceof Error ? err.message : "Could not save your profile.");
    } finally {
      setSaving(false);
    }
  };

  return (
    <>
      <PageHeader title="Profile" description="Your account details as they appear to others in Lumen." />
      <div className="grid grid-cols-1 items-start gap-6 lg:grid-cols-[1fr_300px]">
        <Section title="Personal information">
          <form onSubmit={submit} noValidate className="space-y-4 p-4 sm:p-5">
            {formError && <Alert tone="error">{formError}</Alert>}
            <TextField label="Full name" autoComplete="name" value={form.full_name} onChange={(e) => setForm({ ...form, full_name: e.target.value })} error={errors.full_name} />
            <TextField
              label="Email"
              type="email"
              autoComplete="email"
              value={form.email}
              onChange={(e) => setForm({ ...form, email: e.target.value })}
              error={errors.email}
              hint="You'll use this email to sign in."
            />
            {isTeacher && (
              <TextField label="Department" optional autoComplete="organization" maxLength={120} value={form.department} onChange={(e) => setForm({ ...form, department: e.target.value })} placeholder="e.g. Computer Science" />
            )}
            <div className="flex justify-end gap-2 border-t border-line pt-4">
              <Button type="button" disabled={!dirty || saving} onClick={() => { setForm({ full_name: user.full_name, email: user.email, department: user.department ?? "" }); setErrors({}); }}>
                Discard
              </Button>
              <Button type="submit" variant="primary" loading={saving} disabled={!dirty}>
                Save changes
              </Button>
            </div>
          </form>
        </Section>
        <Section>
          <div className="flex items-center gap-3 border-b border-line p-4">
            <Avatar name={user.full_name} size={44} />
            <div className="min-w-0">
              <p className="truncate font-medium">{user.full_name}</p>
              <p className="truncate text-sm text-ink-3">{user.email}</p>
            </div>
          </div>
          <DetailList
            items={[
              { label: "Role", value: <Badge tone={user.role === "teacher" ? "accent" : "neutral"}>{user.role === "teacher" ? "Teacher" : "Student"}</Badge> },
              ...(isTeacher ? [{ label: "Department", value: user.department || "Not set" }] : []),
              { label: "Member since", value: formatDate(user.created_at) },
              { label: "Last updated", value: formatDate(user.updated_at) },
            ]}
          />
        </Section>
      </div>
    </>
  );
}
