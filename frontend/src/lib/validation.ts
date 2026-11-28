// Mirrors backend rules in app/schemas/common.py so users get instant feedback.
export const EMAIL_RE = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

export function validateEmail(v: string) {
  if (!v.trim()) return "Email is required.";
  if (!EMAIL_RE.test(v.trim())) return "Enter a valid email address.";
  return "";
}

export function validateName(v: string) {
  const s = v.trim().replace(/\s+/g, " ");
  if (!s) return "Full name is required.";
  if (s.length < 2) return "Full name must be at least 2 characters.";
  if (s.length > 120) return "Full name must be at most 120 characters.";
  return "";
}

export function validatePassword(v: string) {
  if (!v) return "Password is required.";
  if (v.length < 8) return "Password must be at least 8 characters.";
  if (v.length > 128) return "Password must be at most 128 characters.";
  if (!/[A-Za-z]/.test(v) || !/\d/.test(v)) return "Password must contain at least one letter and one number.";
  return "";
}

export function passwordChecks(v: string) {
  return [
    { label: "At least 8 characters", ok: v.length >= 8 },
    { label: "A letter", ok: /[A-Za-z]/.test(v) },
    { label: "A number", ok: /\d/.test(v) },
  ];
}

export type Errors<K extends string> = Partial<Record<K, string>>;
export const hasErrors = (e: Record<string, string | undefined>) => Object.values(e).some(Boolean);
