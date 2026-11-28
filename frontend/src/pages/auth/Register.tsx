import { useState, type FormEvent } from "react";
import { Link, useNavigate } from "react-router-dom";
import type { Role } from "../../lib/types";
import { PortalSwitch } from "./Login";
import { ApiError } from "../../lib/api";
import { useAuth } from "../../lib/auth";
import { hasErrors, validateEmail, validateName, validatePassword } from "../../lib/validation";
import { AuthLayout } from "../../components/layout/AuthLayout";
import { Button } from "../../components/ui/Button";
import { TextField } from "../../components/ui/Field";
import { Alert } from "../../components/ui/Feedback";
import { PasswordChecklist } from "../../components/ui/PasswordChecklist";
import { useToast } from "../../components/ui/Toast";

type Fields = "full_name" | "email" | "password" | "confirm_password" | "department";

const COPY: Record<Role, { title: string; subtitle: string; placeholder: string; namePlaceholder: string; welcome: string }> = {
  student: {
    title: "Create your student account",
    subtitle: "Submit your work, track deadlines and see your grades.",
    placeholder: "name@university.edu",
    namePlaceholder: "e.g. Ayesha Siddiqui",
    welcome: "Welcome to Lumen. Your account is ready.",
  },
  teacher: {
    title: "Create your teacher account",
    subtitle: "Set up courses, publish assignments, and grade your students' work.",
    placeholder: "name@faculty.university.edu",
    namePlaceholder: "e.g. Dr. Sana Rehman",
    welcome: "Welcome to Lumen. Start by creating your first course.",
  },
};

export default function Register({ portal = "student" }: { portal?: Role }) {
  const { register, registerTeacher } = useAuth();
  const copy = COPY[portal];
  const navigate = useNavigate();
  const toast = useToast();
  const [form, setForm] = useState({ full_name: "", email: "", password: "", confirm_password: "", department: "" });
  const [errors, setErrors] = useState<Partial<Record<Fields, string>>>({});
  const [formError, setFormError] = useState("");
  const [loading, setLoading] = useState(false);

  const set = (k: Fields) => (e: React.ChangeEvent<HTMLInputElement>) => {
    setForm((f) => ({ ...f, [k]: e.target.value }));
    if (errors[k]) setErrors((x) => ({ ...x, [k]: "" }));
  };

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    const errs = {
      full_name: validateName(form.full_name),
      email: validateEmail(form.email),
      password: validatePassword(form.password),
      confirm_password: !form.confirm_password
        ? "Please confirm your password."
        : form.confirm_password !== form.password
          ? "Passwords do not match."
          : "",
      department: form.department.trim().length > 120 ? "Department must be 120 characters or fewer." : "",
    };
    setErrors(errs);
    setFormError("");
    if (hasErrors(errs)) return;
    setLoading(true);
    try {
      // The role comes from which endpoint is called; the server never reads a role from the form.
      const { department, ...account } = { ...form, email: form.email.trim() };
      if (portal === "teacher") await registerTeacher({ ...account, department: department.trim() || null });
      else await register(account);
      toast("success", copy.welcome);
      navigate(portal === "teacher" ? "/teacher" : "/student", { replace: true });
    } catch (err) {
      if (err instanceof ApiError) {
        if (err.status === 409) setErrors((x) => ({ ...x, email: err.message }));
        else if (Object.keys(err.fieldErrors).length) setErrors(err.fieldErrors as typeof errors);
        else setFormError(err.message);
      } else setFormError("Registration failed. Please try again.");
    } finally {
      setLoading(false);
    }
  };

  return (
    <AuthLayout
      top={<PortalSwitch portal={portal} mode="register" />}
      title={copy.title}
      subtitle={copy.subtitle}
      footer={
        <>
          Already have an account?{" "}
          <Link to={portal === "teacher" ? "/teacher/login" : "/login"} className="font-medium text-accent hover:underline">
            Sign in
          </Link>
        </>
      }
    >
      <form onSubmit={submit} noValidate className="space-y-4">
        {formError && <Alert tone="error">{formError}</Alert>}
        <TextField label="Full name" autoComplete="name" autoFocus value={form.full_name} onChange={set("full_name")} error={errors.full_name} placeholder={copy.namePlaceholder} />
        <TextField label={portal === "teacher" ? "Email address" : "University email"} type="email" autoComplete="email" value={form.email} onChange={set("email")} error={errors.email} placeholder={copy.placeholder} />
        {portal === "teacher" && (
          <TextField label="Department" optional autoComplete="organization" value={form.department} onChange={set("department")} error={errors.department} placeholder="e.g. Computer Science" maxLength={120} />
        )}
        <TextField
          label="Password"
          type="password"
          autoComplete="new-password"
          value={form.password}
          onChange={set("password")}
          error={errors.password}
          hint={<PasswordChecklist value={form.password} />}
        />
        <TextField label="Confirm password" type="password" autoComplete="new-password" value={form.confirm_password} onChange={set("confirm_password")} error={errors.confirm_password} />
        <Button type="submit" variant="primary" className="w-full" loading={loading}>
          {portal === "teacher" ? "Create teacher account" : "Create account"}
        </Button>
      </form>
    </AuthLayout>
  );
}
