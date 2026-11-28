import type { StudentAssignment, SubmissionStatus, WorkState } from "../../lib/types";
import { hoursUntil } from "../../lib/format";
import { Badge } from "./Badge";

export type StudentState = "graded" | "submitted" | "late" | "due-soon" | "open" | "closed" | "overdue-open";

export function studentState(a: StudentAssignment): StudentState {
  if (a.state === "graded") return "graded";
  if (a.state === "submitted" || a.state === "late") return a.state;
  const h = hoursUntil(a.deadline);
  if (h < 0) return a.can_submit ? "overdue-open" : "closed";
  return h <= 48 ? "due-soon" : "open";
}

export function AssignmentStateBadge({ a }: { a: StudentAssignment }) {
  switch (studentState(a)) {
    case "graded":
      return <Badge tone="accent" dot>Graded</Badge>;
    case "submitted":
      return <Badge tone="success" dot>Submitted</Badge>;
    case "late":
      return <Badge tone="warning" dot>Submitted late</Badge>;
    case "due-soon":
      return <Badge tone="warning" dot>Due soon</Badge>;
    case "open":
      return <Badge tone="neutral" dot>To do</Badge>;
    case "overdue-open":
      return <Badge tone="danger" dot>Overdue</Badge>;
    case "closed":
      return <Badge tone="danger" dot>Missed</Badge>;
  }
}

/** Teacher-facing state of one student's work on one assignment. */
export function WorkStateBadge({ state, inReview }: { state: WorkState; inReview?: boolean }) {
  switch (state) {
    case "graded":
      return <Badge tone="accent" dot>Graded</Badge>;
    case "submitted":
      return inReview ? <Badge tone="success" dot>In review</Badge> : <Badge tone="success" dot>Submitted</Badge>;
    case "late":
      return <Badge tone="warning" dot>{inReview ? "Late · in review" : "Late"}</Badge>;
    case "missing":
      return <Badge tone="danger" dot>Missing</Badge>;
    case "pending":
      return <Badge tone="neutral" dot>Not submitted</Badge>;
  }
}

export function SubmissionStatusBadge({ status }: { status: SubmissionStatus }) {
  return status === "late" ? <Badge tone="warning">Late</Badge> : <Badge tone="success">On time</Badge>;
}

export function PublishBadge({ published }: { published: boolean }) {
  return published ? <Badge tone="success">Published</Badge> : <Badge tone="neutral">Draft</Badge>;
}

export function DeadlineBadge({ deadline }: { deadline: string }) {
  const h = hoursUntil(deadline);
  if (h < 0) return <Badge tone="neutral">Closed</Badge>;
  if (h <= 48) return <Badge tone="warning">Due soon</Badge>;
  return <Badge tone="accent">Open</Badge>;
}


/** How students can join a course. Never shows the code itself. */
export function EnrollmentBadge({ open, requiresCode }: { open: boolean; requiresCode: boolean }) {
  if (!open) return <Badge tone="neutral">Enrollment closed</Badge>;
  return requiresCode ? <Badge tone="warning">Code required</Badge> : <Badge tone="success">Open enrollment</Badge>;
}
