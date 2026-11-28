import { useEffect, useState, type FormEvent } from "react";
import { api, ApiError } from "../lib/api";
import type { Course } from "../lib/types";
import { Button } from "./ui/Button";
import { Dialog } from "./ui/Dialog";
import { TextArea, TextField } from "./ui/Field";
import { Alert } from "./ui/Feedback";
import { Switch } from "./ui/Switch";
import { KeyRound } from "lucide-react";

export function CourseFormDialog({ open, course, onClose, onSaved }: { open: boolean; course?: Course | null; onClose: () => void; onSaved: (c: Course) => void }) {
  const [code, setCode] = useState("");
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [enrollOpen, setEnrollOpen] = useState(true);
  const [requireCode, setRequireCode] = useState(false);
  const [enrollCode, setEnrollCode] = useState("");
  const [errors, setErrors] = useState<{ code?: string; name?: string; description?: string; enrollment_code?: string }>({});
  // When editing a course that already has a code, a blank field keeps it.
  const hasCode = !!course?.requires_code;
  const [formError, setFormError] = useState("");
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    if (!open) return;
    setCode(course?.code ?? "");
    setName(course?.name ?? "");
    setDescription(course?.description ?? "");
    setEnrollOpen(course ? course.enrollment_open : true);
    setRequireCode(course?.requires_code ?? false);
    setEnrollCode("");
    setErrors({});
    setFormError("");
  }, [open, course]);

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    const errs = {
      code: !/^[A-Za-z0-9][A-Za-z0-9 _-]{1,19}$/.test(code.trim()) ? "Use 2 to 20 letters, numbers, spaces or dashes, e.g. CS-471." : "",
      name: name.trim().length < 3 ? "Course name must be at least 3 characters." : "",
      enrollment_code:
        enrollOpen && requireCode && !enrollCode.trim() && !hasCode
          ? "Enter an enrollment code, or turn off Require enrollment code."
          : enrollCode.trim() && !/^[A-Za-z0-9_-]{4,32}$/.test(enrollCode.trim())
            ? "Use 4 to 32 letters, numbers, dashes or underscores, e.g. DSA2026."
            : "",
    };
    setErrors(errs);
    if (errs.code || errs.name || errs.enrollment_code) return;
    setSaving(true);
    setFormError("");
    try {
      const body = {
        code: code.trim(),
        name: name.trim(),
        description: description.trim() || null,
        enrollment_open: enrollOpen,
        require_code: requireCode,
        enrollment_code: requireCode ? enrollCode.trim() || null : null,
      };
      onSaved(course ? await api.teacher.updateCourse(course.id, body) : await api.teacher.createCourse(body));
    } catch (err) {
      if (err instanceof ApiError && err.status === 409) setErrors({ code: err.message });
      else if (err instanceof ApiError && Object.keys(err.fieldErrors).length) setErrors(err.fieldErrors);
      else setFormError(err instanceof Error ? err.message : "Could not save the course.");
    } finally {
      setSaving(false);
    }
  };

  return (
    <Dialog open={open} onClose={saving ? () => undefined : onClose} labelledBy="course-form-title">
      <form onSubmit={submit} noValidate>
        <div className="space-y-4 p-5">
          <h2 id="course-form-title" className="text-md font-semibold">{course ? "Edit course" : "New course"}</h2>
          {formError && <Alert tone="error">{formError}</Alert>}
          <div className="grid gap-4 sm:grid-cols-[140px_1fr]">
            <TextField label="Code" value={code} onChange={(e) => setCode(e.target.value)} error={errors.code} placeholder="CS-471" maxLength={20} />
            <TextField label="Name" value={name} onChange={(e) => setName(e.target.value)} error={errors.name} placeholder="Deep Learning" maxLength={150} />
          </div>
          <TextArea label="Description" optional rows={3} value={description} onChange={(e) => setDescription(e.target.value)} error={errors.description} placeholder="What students will learn. Shown in Explore Courses." maxLength={2000} />
          <fieldset className="rounded-lg border border-line">
            <legend className="sr-only">Enrollment settings</legend>
            <div className="border-b border-line px-3.5 py-2.5">
              <p className="text-sm font-semibold">Enrollment Settings</p>
              <p className="text-xs text-ink-3">Choose how students join this course. You can also add students by email from the course page.</p>
            </div>
            <div className="space-y-4 p-3.5">
              <Switch
                label="Allow students to enroll"
                description={enrollOpen ? "Listed in Explore Courses. Students can join it themselves." : "Hidden from Explore Courses. Only students you add can join."}
                checked={enrollOpen}
                onChange={setEnrollOpen}
              />
              <Switch
                label="Require enrollment code"
                description={requireCode ? "Students must enter your code to enroll." : "Students can enroll without a code."}
                checked={requireCode}
                onChange={(v) => { setRequireCode(v); setErrors((x) => ({ ...x, enrollment_code: "" })); }}
                disabled={!enrollOpen}
              />
              {requireCode && enrollOpen && (
                <TextField
                  label={hasCode ? "New enrollment code" : "Enrollment code"}
                  optional={hasCode}
                  value={enrollCode}
                  onChange={(e) => { setEnrollCode(e.target.value.toUpperCase()); setErrors((x) => ({ ...x, enrollment_code: "" })); }}
                  error={errors.enrollment_code}
                  placeholder={hasCode ? "Leave blank to keep the current code" : "e.g. DSA2026"}
                  maxLength={32}
                  autoComplete="off"
                  spellCheck={false}
                  hint={
                    <span className="inline-flex items-center gap-1">
                      <KeyRound size={12} />
                      {hasCode
                        ? "The current code is stored securely and can't be shown. Enter a new one to replace it."
                        : "Share it with your students. It's stored securely and can't be shown again, so note it down."}
                    </span>
                  }
                />
              )}
            </div>
          </fieldset>
        </div>
        <div className="flex justify-end gap-2 border-t border-line bg-canvas/60 px-5 py-3">
          <Button type="button" onClick={onClose} disabled={saving}>Cancel</Button>
          <Button type="submit" variant="primary" loading={saving}>{course ? "Save changes" : "Create course"}</Button>
        </div>
      </form>
    </Dialog>
  );
}
