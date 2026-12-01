/**
 * Central API client. Every request goes through `request`, which sends the session cookie,
 * attaches the anti-CSRF header the backend requires, and normalises errors into ApiError.
 */
import type {
  CatalogCourse,
  Attachment,
  Course,
  CourseInput,
  CourseStudent,
  Grade,
  GradeInput,
  RosterRow,
  SimilarityCheck,
  SimilarityReport,
  SimilaritySummary,
  StudentGradeRow,
  StudentPerformance,
  AssignmentInput,
  ForgotPasswordResult,
  PublicConfig,
  Role,
  StudentAssignment,
  StudentDashboard,
  StudentRow,
  Submission,
  TeacherAssignment,
  TeacherDashboard,
  TeacherSubmission,
  User,
} from "./types";

const BASE = (import.meta.env.VITE_API_BASE_URL as string | undefined)?.replace(/\/$/, "") ?? "";

export class ApiError extends Error {
  status: number;
  fieldErrors: Record<string, string>;
  constructor(status: number, message: string, fieldErrors: Record<string, string> = {}) {
    super(message);
    this.status = status;
    this.fieldErrors = fieldErrors;
  }
}

type UnauthorizedHandler = () => void;
let onUnauthorized: UnauthorizedHandler | null = null;
export function setUnauthorizedHandler(fn: UnauthorizedHandler | null) {
  onUnauthorized = fn;
}

interface Options {
  method?: "GET" | "POST" | "PUT" | "DELETE";
  json?: unknown;
  body?: FormData;
  query?: Record<string, string | number | boolean | undefined | null>;
  /** Don't trigger the global "session expired" handler on 401 (used by auth endpoints). */
  silent401?: boolean;
}

function buildUrl(path: string, query?: Options["query"]) {
  const qs = new URLSearchParams();
  for (const [k, v] of Object.entries(query ?? {})) {
    if (v !== undefined && v !== null && v !== "") qs.set(k, String(v));
  }
  const s = qs.toString();
  return `${BASE}/api${path}${s ? `?${s}` : ""}`;
}

async function request<T>(path: string, opts: Options = {}): Promise<T> {
  const headers: Record<string, string> = { "X-Requested-With": "XMLHttpRequest", Accept: "application/json" };
  let body: BodyInit | undefined;
  if (opts.json !== undefined) {
    headers["Content-Type"] = "application/json";
    body = JSON.stringify(opts.json);
  } else if (opts.body) {
    body = opts.body;
  }

  let res: Response;
  try {
    res = await fetch(buildUrl(path, opts.query), {
      method: opts.method ?? "GET",
      headers,
      body,
      credentials: "include",
    });
  } catch {
    throw new ApiError(0, "Can't reach the server. Check that the backend is running and try again.");
  }

  if (res.status === 204) return undefined as T;
  const data = await res.json().catch(() => null);

  if (!res.ok) {
    if (res.status === 401 && !opts.silent401) onUnauthorized?.();
    const detail =
      typeof data?.detail === "string"
        ? data.detail
        : res.status >= 500
          ? "Something went wrong on our side. Please try again."
          : "The request could not be completed.";
    throw new ApiError(res.status, detail, data?.errors ?? {});
  }
  return data as T;
}


export const api = {
  config: () => request<PublicConfig>("/config"),

  auth: {
    me: () => request<User>("/auth/me", { silent401: true }),
    login: (email: string, password: string, portal?: Role) =>
      request<User>("/auth/login", { method: "POST", json: { email, password, portal }, silent401: true }),
    register: (b: { full_name: string; email: string; password: string; confirm_password: string }) =>
      request<User>("/auth/register", { method: "POST", json: b }),
    registerTeacher: (b: { full_name: string; email: string; password: string; confirm_password: string; department: string | null }) =>
      request<User>("/auth/register/teacher", { method: "POST", json: b }),
    logout: () => request<{ message: string }>("/auth/logout", { method: "POST", silent401: true }),
    forgotPassword: (email: string) =>
      request<ForgotPasswordResult>("/auth/forgot-password", { method: "POST", json: { email } }),
    validateResetToken: (token: string) =>
      request<{ message: string }>("/auth/reset-password/validate", { query: { token } }),
    resetPassword: (token: string, new_password: string, confirm_password: string) =>
      request<{ message: string; role: Role }>("/auth/reset-password", {
        method: "POST",
        json: { token, new_password, confirm_password },
      }),
  },

  profile: {
    update: (b: { full_name: string; email: string; department?: string | null }) => request<User>("/users/me", { method: "PUT", json: b }),
    changePassword: (b: { current_password: string; new_password: string; confirm_password: string }) =>
      request<{ message: string }>("/users/me/password", { method: "POST", json: b }),
  },

  student: {
    dashboard: () => request<StudentDashboard>("/student/dashboard"),
    assignments: () => request<StudentAssignment[]>("/student/assignments"),
    assignment: (id: number) => request<StudentAssignment>(`/student/assignments/${id}`),
    assignmentSubmissions: (id: number) => request<Submission[]>(`/student/assignments/${id}/submissions`),
    submit: (id: number, file: File) => {
      const fd = new FormData();
      fd.append("file", file);
      return request<Submission>(`/student/assignments/${id}/submissions`, { method: "POST", body: fd });
    },
    submissions: () => request<Submission[]>("/student/submissions"),
    fileUrl: (submissionId: number, inline = false) =>
      buildUrl(`/student/submissions/${submissionId}/file`, { inline: inline || undefined }),
    attachmentUrl: (assignmentId: number, attachmentId: number, inline = false) =>
      buildUrl(`/student/assignments/${assignmentId}/attachments/${attachmentId}`, { inline: inline || undefined }),
    grades: () => request<StudentGradeRow[]>("/student/grades"),
    exploreCourses: (q?: string) => request<CatalogCourse[]>(`/student/courses${q ? `?q=${encodeURIComponent(q)}` : ""}`),
    myCourses: () => request<CatalogCourse[]>("/student/courses/mine"),
    course: (id: number) => request<CatalogCourse>(`/student/courses/${id}`),
    courseAssignments: (id: number) => request<StudentAssignment[]>(`/student/courses/${id}/assignments`),
    enroll: (id: number, code?: string) =>
      request<CatalogCourse>(`/student/courses/${id}/enroll`, { method: "POST", json: { code: code || null } }),
    unenroll: (id: number) => request<{ message: string }>(`/student/courses/${id}/enroll`, { method: "DELETE" }),
  },

  teacher: {
    dashboard: () => request<TeacherDashboard>("/teacher/dashboard"),
    assignments: (course_id?: number) => request<TeacherAssignment[]>("/teacher/assignments", { query: { course_id } }),
    assignment: (id: number) => request<TeacherAssignment>(`/teacher/assignments/${id}`),
    createAssignment: (b: AssignmentInput) =>
      request<TeacherAssignment>("/teacher/assignments", { method: "POST", json: b }),
    updateAssignment: (id: number, b: AssignmentInput) =>
      request<TeacherAssignment>(`/teacher/assignments/${id}`, { method: "PUT", json: b }),
    deleteAssignment: (id: number) =>
      request<{ message: string }>(`/teacher/assignments/${id}`, { method: "DELETE" }),
    submissions: (q: { assignment_id?: number; student_id?: number; latest_only?: boolean } = {}) =>
      request<TeacherSubmission[]>("/teacher/submissions", { query: q }),
    submission: (id: number) => request<TeacherSubmission>(`/teacher/submissions/${id}`),
    /** Saved checks for this assignment, including earlier attempts. Unchecked work isn't included. */
    similarity: (assignmentId: number) => request<SimilaritySummary[]>(`/teacher/assignments/${assignmentId}/similarity`),
    similarityReport: (submissionId: number) => request<SimilarityReport>(`/report/${submissionId}`),
    /** This can be slow. The server runs one check at a time and returns 409 if it's busy. */
    checkSimilarity: (submissionId: number) => request<SimilarityCheck>(`/check/${submissionId}`, { method: "POST" }),
    students: () => request<StudentRow[]>("/teacher/students"),
    student: (id: number) => request<StudentPerformance>(`/teacher/students/${id}`),
    fileUrl: (submissionId: number, inline = false) =>
      buildUrl(`/teacher/submissions/${submissionId}/file`, { inline: inline || undefined }),
    publish: (id: number) => request<TeacherAssignment>(`/teacher/assignments/${id}/publish`, { method: "POST" }),
    unpublish: (id: number) => request<TeacherAssignment>(`/teacher/assignments/${id}/unpublish`, { method: "POST" }),
    roster: (id: number) => request<RosterRow[]>(`/teacher/assignments/${id}/roster`),
    setGrade: (assignmentId: number, studentId: number, b: GradeInput) =>
      request<Grade>(`/teacher/assignments/${assignmentId}/grades/${studentId}`, { method: "PUT", json: b }),
    addAttachment: (assignmentId: number, file: File) => {
      const fd = new FormData();
      fd.append("file", file);
      return request<Attachment>(`/teacher/assignments/${assignmentId}/attachments`, { method: "POST", body: fd });
    },
    deleteAttachment: (assignmentId: number, attachmentId: number) =>
      request<{ message: string }>(`/teacher/assignments/${assignmentId}/attachments/${attachmentId}`, { method: "DELETE" }),
    attachmentUrl: (assignmentId: number, attachmentId: number, inline = false) =>
      buildUrl(`/teacher/assignments/${assignmentId}/attachments/${attachmentId}`, { inline: inline || undefined }),
    courses: () => request<Course[]>("/teacher/courses"),
    course: (id: number) => request<Course>(`/teacher/courses/${id}`),
    createCourse: (b: CourseInput) => request<Course>("/teacher/courses", { method: "POST", json: b }),
    updateCourse: (id: number, b: CourseInput) => request<Course>(`/teacher/courses/${id}`, { method: "PUT", json: b }),
    deleteCourse: (id: number) => request<{ message: string }>(`/teacher/courses/${id}`, { method: "DELETE" }),
    courseStudents: (id: number, status: "active" | "former" = "active") =>
      request<CourseStudent[]>(`/teacher/courses/${id}/students${status === "former" ? "?status=former" : ""}`),
    /** Add by email (any registered student) or by id (students already in one of your classes). */
    enroll: (id: number, who: { emails?: string[]; student_ids?: number[] }) =>
      request<{ message: string; enrolled: number; not_found: string[] }>(`/teacher/courses/${id}/students`, { method: "POST", json: who }),
    unenroll: (id: number, studentId: number) =>
      request<{ message: string }>(`/teacher/courses/${id}/students/${studentId}`, { method: "DELETE" }),
  },
};
