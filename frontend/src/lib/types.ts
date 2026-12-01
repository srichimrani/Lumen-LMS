export type Role = "student" | "teacher";
export type SubmissionStatus = "submitted" | "late";
export type GradeStatus = "in_review" | "graded";
export type WorkState = "pending" | "submitted" | "late" | "missing" | "graded";
export type FileType = "pdf" | "docx";

export interface User {
  id: number;
  full_name: string;
  email: string;
  role: Role;
  department: string | null;
  created_at: string;
  updated_at: string;
}

export interface TeacherRef { id: number; full_name: string }
export interface CourseRef { id: number; code: string; name: string }

export interface Attachment {
  id: number;
  file_name: string;
  file_size: number;
  content_type: string;
  uploaded_at: string;
}

export interface Grade {
  marks: number | null;
  feedback: string | null;
  status: GradeStatus;
  submission_id: number | null;
  graded_at: string;
  released_at: string | null;
}

export interface Course {
  id: number;
  code: string;
  name: string;
  description: string | null;
  student_count: number;
  assignment_count: number;
  enrollment_open: boolean;
  /** Whether students need a code. The code itself is never sent to the browser. */
  requires_code: boolean;
  created_at: string;
}

/** A course as a student sees it in Explore Courses and My Courses. */
export interface CatalogCourse {
  id: number;
  code: string;
  name: string;
  description: string | null;
  instructor: { full_name: string; department: string | null };
  student_count: number;
  assignment_count: number;
  enrollment_open: boolean;
  requires_code: boolean;
  is_enrolled: boolean;
  enrolled_at: string | null;
  open_assignments: number;
  created_at: string;
}

export type EnrollmentState = "active" | "left" | "removed";
export interface CourseStudent { id: number; full_name: string; email: string; enrolled_at: string; status: EnrollmentState; ended_at: string | null }

export interface AssignmentStats {
  enrolled: number;
  submitted: number;
  late: number;
  missing: number;
  graded: number;
  needs_grading: number;
  average_marks: number | null;
}

export interface RosterRow {
  student: { id: number; full_name: string; email: string };
  state: WorkState;
  attempts: number;
  latest_submission: LatestSubmission | null;
  grade: Grade | null;
  enrolled: boolean;
}

export interface StudentGradeRow {
  assignment_id: number;
  title: string;
  course: CourseRef;
  max_marks: number;
  marks: number | null;
  feedback: string | null;
  released_at: string | null;
}

export interface StudentPerformance {
  student: StudentRow;
  rows: {
    assignment_id: number;
    title: string;
    course: CourseRef;
    deadline: string;
    max_marks: number;
    state: WorkState;
    attempts: number;
    grade: Grade | null;
  }[];
  average_percentage: number | null;
  completed: number;
  total: number;
}

export interface LatestSubmission {
  id: number;
  attempt: number;
  file_name: string;
  status: SubmissionStatus;
  submitted_at: string;
}

export interface Assignment {
  id: number;
  title: string;
  description: string;
  instructions: string | null;
  deadline: string;
  max_marks: number;
  allowed_file_types: FileType[];
  allow_late_submissions: boolean;
  is_published: boolean;
  published_at: string | null;
  course: CourseRef;
  teacher: TeacherRef;
  attachments: Attachment[];
  created_at: string;
  updated_at: string;
}

export interface StudentAssignment extends Assignment {
  latest_submission: LatestSubmission | null;
  attempts: number;
  can_submit: boolean;
  state: WorkState;
  grade: Grade | null;
  /** False when the student left the course and is viewing their own past work. */
  course_enrolled: boolean;
}

export interface TeacherAssignment extends Assignment {
  submission_count: number;
  stats: AssignmentStats;
  is_owner: boolean;
}

export interface Submission {
  id: number;
  attempt: number;
  file_name: string;
  file_size: number;
  content_type: string;
  status: SubmissionStatus;
  submitted_at: string;
  assignment: { id: number; title: string; deadline: string; max_marks: number };
  is_latest: boolean;
}

export interface TeacherSubmission extends Submission {
  student: { id: number; full_name: string; email: string };
  sha256: string;
  grade: Grade | null;
}

/** "pending_module_c" means the check was saved without a report, so it needs to be run again. */
export type SimilarityReportStatus = "ready" | "pending_module_c";
export type SimilarityLabel = "Exact" | "Paraphrase" | "Original";

export interface SimilarityCheck {
  submission_id: number;
  checked_at: string;
  sentence_count: number;
  report_status: SimilarityReportStatus;
}

/** One saved check in the class overview. The percentages are null if there's no report. */
export interface SimilaritySummary extends SimilarityCheck {
  has_comparisons: boolean;
  similar_pct: number | null;
  new_pct: number | null;
}

/** How much of the work matches one student's submission to one assignment. The IDs are text. */
export interface SimilaritySource {
  student: string;
  percent: number;
  assignment_id?: string | null;
  sentences?: number | null;
}

export interface SimilaritySentence {
  text: string;
  label: SimilarityLabel;
  /** "student_id:assignment_id", or null for Original. */
  source: string | null;
  /** Exact uses a wording score. The others use a meaning score, so the two can't be compared. */
  score: number;
}

export interface SimilarityReport {
  similar_pct: number;
  new_pct: number;
  by_source: SimilaritySource[];
  sentences: SimilaritySentence[];
}

export interface StudentRow {
  id: number;
  full_name: string;
  email: string;
  created_at: string;
  submission_count: number;
  last_submission_at: string | null;
  courses: CourseRef[];
}

export interface StudentDashboard {
  total_assignments: number;
  pending: number;
  submitted: number;
  overdue: number;
  course_count: number;
  upcoming: StudentAssignment[];
  recent_submissions: Submission[];
  recent_grades: StudentGradeRow[];
}

export interface TeacherDashboard {
  total_students: number;
  total_assignments: number;
  total_submissions: number;
  needs_grading: number;
  course_count: number;
  draft_count: number;
  upcoming: TeacherAssignment[];
  recent_submissions: TeacherSubmission[];
}

export interface PublicConfig {
  app_name: string;
  max_upload_mb: number;
  allowed_extensions: string[];
  email_configured: boolean;
  reset_token_minutes: number;
  max_attempts: number;
  attachment_extensions: string[];
}

export interface AssignmentInput {
  course_id: number;
  title: string;
  description: string;
  instructions: string | null;
  deadline: string; // ISO 8601 with timezone
  max_marks: number;
  allowed_file_types: FileType[];
  allow_late_submissions: boolean;
  is_published: boolean;
}

export interface CourseInput {
  code: string;
  name: string;
  description: string | null;
  enrollment_open: boolean;
  require_code: boolean;
  /** Only sent when setting or changing the code; null keeps the current one. */
  enrollment_code: string | null;
}
export interface GradeInput { marks: number | null; feedback: string | null; status: GradeStatus }

export interface ForgotPasswordResult {
  delivery: "email" | "console" | "unavailable";
  message: string;
}
