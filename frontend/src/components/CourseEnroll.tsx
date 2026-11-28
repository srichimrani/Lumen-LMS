import { useState, type FormEvent } from "react";
import { BookOpen, Check, KeyRound, Users } from "lucide-react";
import { api, ApiError } from "../lib/api";
import { pluralize } from "../lib/format";
import type { CatalogCourse } from "../lib/types";
import { cn } from "../lib/cn";
import { Button } from "./ui/Button";
import { ConfirmDialog, Dialog } from "./ui/Dialog";
import { TextField } from "./ui/Field";
import { Badge } from "./ui/Badge";
import { useToast } from "./ui/Toast";

export function CourseCodeTile({ code, size = "md" }: { code: string; size?: "md" | "lg" }) {
  return (
    <span
      className={cn(
        "flex shrink-0 items-center justify-center rounded border border-line bg-subtle px-2 font-semibold text-ink-2",
        size === "lg" ? "h-12 min-w-[76px] text-sm" : "h-10 min-w-[64px] text-xs",
      )}
    >
      {code}
    </span>
  );
}

export function CourseFacts({ c }: { c: CatalogCourse }) {
  return (
    <span className="inline-flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-ink-3">
      <span className="inline-flex items-center gap-1"><Users size={12} />{pluralize(c.student_count, "student")}</span>
      <span className="inline-flex items-center gap-1"><BookOpen size={12} />{pluralize(c.assignment_count, "assignment")}</span>
      {c.requires_code && !c.is_enrolled && <span className="inline-flex items-center gap-1"><KeyRound size={12} />Code required</span>}
    </span>
  );
}

/**
 * Enroll button. Open courses enroll on click; code-protected courses ask for the code first.
 * The server checks everything again (open enrollment, the code, duplicates), so this is only a convenience.
 */
export function EnrollButton({ course, onEnrolled, size = "md", className }: { course: CatalogCourse; onEnrolled: (c: CatalogCourse) => void; size?: "sm" | "md"; className?: string }) {
  const toast = useToast();
  const [busy, setBusy] = useState(false);
  const [asking, setAsking] = useState(false);

  if (course.is_enrolled) return <Badge tone="success" className={className}><Check size={12} />Enrolled</Badge>;
  if (!course.enrollment_open) return <Badge tone="neutral" className={className}>Enrollment closed</Badge>;

  const direct = async () => {
    setBusy(true);
    try {
      const c = await api.student.enroll(course.id);
      toast("success", `You're enrolled in ${c.code}.`);
      onEnrolled(c);
    } catch (e) {
      toast("error", e instanceof ApiError ? e.message : "Could not enroll. Please try again.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <>
      <Button
        size={size}
        variant="primary"
        loading={busy}
        icon={course.requires_code ? <KeyRound size={14} /> : undefined}
        className={className}
        onClick={() => (course.requires_code ? setAsking(true) : direct())}
        aria-label={`Enroll in ${course.code}`}
      >
        {course.requires_code ? "Enroll with code" : "Enroll"}
      </Button>
      <EnrollCodeDialog open={asking} course={course} onClose={() => setAsking(false)} onEnrolled={(c) => { setAsking(false); toast("success", `You're enrolled in ${c.code}.`); onEnrolled(c); }} />
    </>
  );
}

function EnrollCodeDialog({ open, course, onClose, onEnrolled }: { open: boolean; course: CatalogCourse; onClose: () => void; onEnrolled: (c: CatalogCourse) => void }) {
  const [code, setCode] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    if (!code.trim()) return setError("Enter the enrollment code from your instructor.");
    setBusy(true);
    setError("");
    try {
      const c = await api.student.enroll(course.id, code.trim());
      setCode("");
      onEnrolled(c);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not enroll. Please try again.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <Dialog open={open} onClose={busy ? () => undefined : () => { setError(""); setCode(""); onClose(); }} labelledBy="enroll-code-title">
      <form onSubmit={submit} noValidate>
        <div className="space-y-4 p-5">
          <div>
            <h2 id="enroll-code-title" className="text-md font-semibold">Enroll in {course.code}</h2>
            <p className="mt-1 text-sm text-ink-3">{course.name} needs an enrollment code. {course.instructor.full_name} shares it with the class.</p>
          </div>
          <TextField
            label="Enrollment code"
            value={code}
            onChange={(e) => { setCode(e.target.value.toUpperCase()); setError(""); }}
            error={error}
            placeholder="e.g. DSA2026"
            autoComplete="off"
            spellCheck={false}
            maxLength={64}
          />
        </div>
        <div className="flex justify-end gap-2 border-t border-line bg-canvas/60 px-5 py-3">
          <Button type="button" onClick={onClose} disabled={busy}>Cancel</Button>
          <Button type="submit" variant="primary" loading={busy}>Enroll</Button>
        </div>
      </form>
    </Dialog>
  );
}


/**
 * Confirms and performs leaving a course. The server only ever changes the signed-in student's own enrollment
 * and keeps their submissions, grades and feedback.
 */
export function UnenrollDialog({ course, onClose, onDone }: { course: CatalogCourse | null; onClose: () => void; onDone: (c: CatalogCourse) => void }) {
  const toast = useToast();
  const [busy, setBusy] = useState(false);
  const confirm = async () => {
    if (!course) return;
    setBusy(true);
    try {
      const r = await api.student.unenroll(course.id);
      toast("success", r.message);
      onDone(course);
    } catch (e) {
      toast("error", e instanceof ApiError ? e.message : "Could not unenroll. Please try again.");
    } finally {
      setBusy(false);
    }
  };
  return (
    <ConfirmDialog open={!!course} title="Unenroll from course?" confirmLabel="Confirm Unenrollment" loading={busy} onConfirm={confirm} onClose={onClose}>
      <p>
        Are you sure you want to unenroll from <span className="font-medium text-ink">{course?.name}</span>?
      </p>
      <ul className="mt-3 list-disc space-y-1 pl-5 text-ink-3">
        <li>Its assignments will no longer appear on your dashboard, and you can't submit new work.</li>
        <li>Your past submissions, grades and feedback are kept.</li>
        <li>
          {course && !course.enrollment_open
            ? "Enrollment for this course is closed, so you'd need your instructor to add you back."
            : course?.requires_code
              ? "You can enroll again later with the course's enrollment code."
              : "You can enroll again later from Explore courses."}
        </li>
      </ul>
    </ConfirmDialog>
  );
}
