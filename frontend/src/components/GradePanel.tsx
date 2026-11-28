import { useEffect, useState, type FormEvent } from "react";
import { api, ApiError } from "../lib/api";
import { formatDateTime } from "../lib/format";
import type { Grade, GradeStatus } from "../lib/types";
import { cn } from "../lib/cn";
import { Button } from "./ui/Button";
import { TextArea } from "./ui/Field";
import { Alert } from "./ui/Feedback";
import { inputClass } from "./ui/Field";
import { useToast } from "./ui/Toast";

/** Marks + feedback form for one student's work on one assignment. */
export function GradePanel({
  assignmentId,
  studentId,
  maxMarks,
  grade,
  hasSubmission,
  onSaved,
  onCancel,
}: {
  assignmentId: number;
  studentId: number;
  maxMarks: number;
  grade: Grade | null;
  hasSubmission: boolean;
  onSaved: (g: Grade) => void;
  onCancel?: () => void;
}) {
  const toast = useToast();
  const [marks, setMarks] = useState(grade?.marks?.toString() ?? "");
  const [feedback, setFeedback] = useState(grade?.feedback ?? "");
  const [error, setError] = useState("");
  const [marksError, setMarksError] = useState("");
  const [saving, setSaving] = useState<GradeStatus | null>(null);

  useEffect(() => {
    setMarks(grade?.marks?.toString() ?? "");
    setFeedback(grade?.feedback ?? "");
  }, [grade]);

  const save = async (status: GradeStatus, e?: FormEvent) => {
    e?.preventDefault();
    setError("");
    const m = marks.trim() === "" ? null : Number(marks);
    if (m !== null && (Number.isNaN(m) || m < 0)) return setMarksError("Enter a number of 0 or more.");
    if (m !== null && m > maxMarks) return setMarksError(`Marks can't be more than ${maxMarks}.`);
    if (status === "graded" && m === null) return setMarksError("Enter marks before releasing the grade.");
    setMarksError("");
    setSaving(status);
    try {
      const g = await api.teacher.setGrade(assignmentId, studentId, { marks: m, feedback: feedback.trim() || null, status });
      toast("success", status === "graded" ? "Grade released to the student." : "Saved as in review. The student can't see it yet.");
      onSaved(g);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not save the grade.");
    } finally {
      setSaving(null);
    }
  };

  return (
    <form onSubmit={(e) => save("graded", e)} noValidate className="space-y-4">
      {error && <Alert tone="error">{error}</Alert>}
      {!hasSubmission && <Alert tone="warning">No file was submitted. You can still record marks, for example 0 for a missing submission.</Alert>}
      <div className="space-y-1.5">
        <label htmlFor="marks" className="text-sm font-medium">Marks</label>
        <div className="flex items-center gap-2">
          <input
            id="marks"
            inputMode="decimal"
            className={cn(inputClass, "w-28 tabular", marksError && "border-danger")}
            value={marks}
            onChange={(e) => { setMarks(e.target.value); setMarksError(""); }}
            placeholder="0"
            aria-invalid={!!marksError}
          />
          <span className="text-sm text-ink-3">out of {maxMarks}</span>
        </div>
        {marksError && <p className="text-sm text-danger">{marksError}</p>}
      </div>
      <TextArea label="Feedback" optional rows={5} value={feedback} onChange={(e) => setFeedback(e.target.value)} placeholder="What went well, and what to improve. The student sees this with the grade." maxLength={5000} />
      {grade && (
        <p className="text-xs text-ink-3">
          {grade.status === "graded" && grade.released_at ? `Released ${formatDateTime(grade.released_at)}` : `Saved as in review ${formatDateTime(grade.graded_at)}`}
        </p>
      )}
      <div className="flex flex-col-reverse gap-2 border-t border-line pt-4 sm:flex-row sm:justify-end">
        {onCancel && <Button type="button" onClick={onCancel} disabled={!!saving}>Cancel</Button>}
        <Button type="button" onClick={() => save("in_review")} loading={saving === "in_review"} disabled={!!saving}>
          Save as in review
        </Button>
        <Button type="submit" variant="primary" loading={saving === "graded"} disabled={!!saving}>
          {grade?.status === "graded" ? "Update released grade" : "Release grade"}
        </Button>
      </div>
    </form>
  );
}

export function gradeLabel(g: Grade | null, max: number) {
  if (!g || g.marks === null) return null;
  return `${Number.isInteger(g.marks) ? g.marks : g.marks.toFixed(1)}/${max}`;
}
