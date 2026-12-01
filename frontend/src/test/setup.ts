import { createElement } from "react";
import { cleanup, render } from "@testing-library/react";
import { afterEach, beforeEach, expect, vi } from "vitest";
import App from "../App";
import type {
  Role,
  RosterRow,
  SimilarityReport,
  SimilaritySummary,
  StudentRow,
  TeacherAssignment,
  TeacherSubmission,
  User,
} from "../lib/types";

/**
 * These tests run the real app, including its routes, sign-in checks and API client. Only the
 * server's responses are fake. They match the backend's schemas, and all the data is made up.
 */

// ---------- Fake server ----------

export interface Reply { status: number; body: unknown }
type Route = unknown;
export interface Call { route: string; init: RequestInit }

/** Use this for an error, for example fail(409, "Busy"). */
export const fail = (status: number, detail: string): Reply => ({ status, body: { detail } });
const isReply = (value: unknown): value is Reply =>
  typeof value === "object" && value !== null && "status" in value && "body" in value;

let unexpected: string[] = [];

/**
 * Replaces fetch. Each key is a method and path, such as "GET /api/config". A value can be data, an
 * error from fail(), or a function that returns either one, or a promise. To act as if the server
 * can't be reached, throw an error. Routes are read for each request, so tests can change them.
 * Requests to other routes fail the test.
 */
export function fakeServer(routes: Record<string, Route>): Call[] {
  const calls: Call[] = [];
  vi.stubGlobal("fetch", async (url: string, init: RequestInit = {}) => {
    const route = `${init.method ?? "GET"} ${url}`;
    calls.push({ route, init });
    if (!(route in routes)) {
      unexpected.push(route);
      return new Response(JSON.stringify({ detail: `Unexpected request: ${route}` }), { status: 500 });
    }
    const value = routes[route];
    const result: unknown = await (typeof value === "function" ? value() : value);
    const { status, body } = isReply(result) ? result : { status: 200, body: result };
    return new Response(JSON.stringify(body), { status });
  });
  return calls;
}

/** A response that only arrives when the test calls send(). */
export function delayed<T>() {
  let send!: (value: T) => void;
  const promise = new Promise<T>((resolve) => (send = resolve));
  return { promise, send };
}

export const count = (calls: Call[], route: string) => calls.filter((call) => call.route === route).length;

// ---------- Made-up data ----------

export const teacher: User = {
  id: 1, full_name: "Dr. Test Teacher", email: "teacher@example.com", role: "teacher", department: null,
  created_at: "2026-11-01T08:00:00Z", updated_at: "2026-11-01T08:00:00Z",
};

export function assignment(id: number, title: string): TeacherAssignment {
  return {
    id, title, description: "Made-up assignment.", instructions: null, deadline: "2026-12-20T08:00:00Z", max_marks: 10,
    allowed_file_types: ["pdf", "docx"], allow_late_submissions: false, is_published: true,
    published_at: "2026-11-01T08:00:00Z", course: { id: 1, code: "CS-471", name: "Deep Learning" },
    teacher: { id: 1, full_name: teacher.full_name }, attachments: [], created_at: "2026-11-01T08:00:00Z",
    updated_at: "2026-11-01T08:00:00Z", submission_count: 2, is_owner: true,
    stats: { enrolled: 2, submitted: 2, late: 0, missing: 0, graded: 0, needs_grading: 2, average_marks: null },
  };
}

export function student(id: number, full_name: string): StudentRow {
  return {
    id, full_name, email: `student${id}@example.com`, created_at: "2026-11-01T08:00:00Z", submission_count: 1,
    last_submission_at: "2026-11-20T08:00:00Z", courses: [],
  };
}

/** A student's row in the class. `submission` is their latest attempt, or null if there isn't one. */
export function rosterRow(id: number, full_name: string, submission: { id: number; attempt?: number } | null): RosterRow {
  return {
    student: { id, full_name, email: `student${id}@example.com` },
    state: submission ? "submitted" : "pending",
    attempts: submission ? (submission.attempt ?? 1) : 0,
    latest_submission: submission && {
      id: submission.id, attempt: submission.attempt ?? 1, file_name: "work.docx", status: "submitted",
      submitted_at: "2026-11-20T08:00:00Z",
    },
    grade: null,
    enrolled: true,
  };
}

export function submission(id: number, changes: Partial<TeacherSubmission> = {}): TeacherSubmission {
  return {
    id, attempt: 2, file_name: "work.docx", file_size: 1200, status: "submitted", submitted_at: "2026-11-20T08:00:00Z",
    content_type: "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    assignment: { id: 5, title: "Essay", deadline: "2026-12-20T08:00:00Z", max_marks: 10 }, is_latest: true,
    student: { id: 11, full_name: "Amna Test", email: "student11@example.com" }, sha256: "abc", grade: null, ...changes,
  };
}

export function summary(submission_id: number, changes: Partial<SimilaritySummary> = {}): SimilaritySummary {
  return {
    submission_id, checked_at: "2026-11-25T09:30:00Z", report_status: "ready", sentence_count: 4,
    has_comparisons: true, similar_pct: 50, new_pct: 50, ...changes,
  };
}

/** Student 12's work for assignment 5 and student 13's for assignment 6 match this submission. */
export const report: SimilarityReport = {
  similar_pct: 50,
  new_pct: 50,
  by_source: [
    { student: "12", assignment_id: "5", sentences: 1, percent: 25 },
    { student: "13", assignment_id: "6", sentences: 1, percent: 25 },
  ],
  sentences: [
    { text: "First sentence.", label: "Exact", source: "12:5", score: 0.95 },
    { text: "Second sentence.", label: "Original", source: null, score: 0.7399 },
    { text: "Third sentence.", label: "Paraphrase", source: "13:6", score: 0.82557 },
    { text: "Fourth sentence.", label: "Original", source: null, score: 0 },
  ],
};

// ---------- Opening pages ----------

/** Open a page in the real app. `role` is the signed-in user's role, or null if nobody is signed in. */
export function openApp(path: string, routes: Record<string, Route>, role: Role | null = "teacher") {
  const user = role === "student" ? { ...teacher, id: 11, full_name: "Amna Test", role } : teacher;
  routes["GET /api/config"] = {
    app_name: "Lumen LMS", max_upload_mb: 10, allowed_extensions: ["pdf", "docx"], email_configured: false,
    reset_token_minutes: 30, max_attempts: 5, attachment_extensions: ["pdf"],
  };
  routes["GET /api/auth/me"] = role ? user : fail(401, "You need to sign in to continue.");
  const calls = fakeServer(routes);
  window.history.pushState(null, "", path);
  render(createElement(App));
  return calls;
}

export const currentPage = () => window.location.pathname + window.location.search;

beforeEach(() => {
  unexpected = [];
  vi.spyOn(window, "scrollTo").mockImplementation(() => {}); // jsdom can't scroll
});

afterEach(() => {
  cleanup();
  expect(unexpected, "requests the test didn't expect").toEqual([]);
});
