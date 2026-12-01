import { useRef, useState } from "react";
import { api, ApiError } from "./api";
import type { SimilaritySummary, StudentRow, TeacherAssignment } from "./types";

/** Missing percentages are shown as a dash and not 0%, because 0% is a real result. */
export const formatPercent = (value: number | null | undefined) =>
  value === null || value === undefined ? "—" : `${value.toFixed(1)}%`;

/** Rounds down, so a score just below a threshold doesn't look like it reached it. */
export const formatScore = (score: number) => (Math.floor(score * 1000) / 1000).toFixed(3);

/** Splits "12:5" into the student and assignment IDs. IDs can't contain ":". */
export function parseSource(source: string): { student: string; assignment: string | null } {
  const [student, assignment] = source.split(":");
  return { student, assignment: assignment || null };
}

/** The similarity API only returns IDs. If a name can't be found, show the ID and don't guess. */
export const studentName = (students: StudentRow[], id: string) =>
  students.find((s) => String(s.id) === id)?.full_name ?? `Student ID ${id}`;

export function assignmentName(assignments: TeacherAssignment[], id: string | null | undefined) {
  if (!id) return "Unknown assignment";
  return assignments.find((a) => String(a.id) === id)?.title ?? `Assignment ID ${id}`;
}

/** Whether another student's work was available. If there was no text to compare, we can't tell. */
export function otherWorkLabel(summary: SimilaritySummary | undefined) {
  if (!summary || summary.sentence_count === 0) return "Not known";
  return summary.has_comparisons ? "Yes" : "No";
}

/**
 * Runs one check at a time. `checking` is the ID of the submission being checked. Starting a check
 * clears the last one's result, so `finished` and `error` always describe the latest check.
 */
export function useSimilarityCheck(onDone: () => void) {
  const [checking, setChecking] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [finished, setFinished] = useState(false);
  // Unlike state, a ref changes straight away, so a quick second click can't start another check.
  const running = useRef(false);

  const check = async (submissionId: number) => {
    if (running.current) return;
    running.current = true;
    setChecking(submissionId);
    setError(null);
    setFinished(false);
    try {
      await api.teacher.checkSimilarity(submissionId);
      setFinished(true);
      onDone();
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Could not run the similarity check.");
    } finally {
      running.current = false;
      setChecking(null);
    }
  };

  return { checking, error, finished, check };
}
