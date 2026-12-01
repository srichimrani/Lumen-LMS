import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { expect, test } from "vitest";
import type { SimilaritySummary } from "../../lib/types";
import { assignment, count, currentPage, delayed, fail, openApp, rosterRow, summary } from "../../test/setup";
import { formatDateTime } from "../../lib/format";

const URL = "/teacher/assignments/5/similarity";
const SUMMARIES = "GET /api/teacher/assignments/5/similarity";

function routes(roster = [rosterRow(11, "Amna Test", { id: 70 })], summaries: SimilaritySummary[] = []) {
  return {
    "GET /api/teacher/assignments": [assignment(5, "Essay"), assignment(6, "Report")],
    "GET /api/teacher/assignments/5/roster": roster,
    [SUMMARIES]: summaries,
  } as Record<string, unknown>;
}

const heading = () => screen.findByRole("heading", { name: "Similarity overview" });
const row = (name: string) => screen.getByText(name).closest("tr")!;
/** The row's status, similar %, new %, sentences, other work and check date. */
const cells = (name: string) =>
  within(row(name)).getAllByRole("cell").slice(1, 7).map((cell) => cell.textContent);
const button = (name: string) => screen.getByRole("button", { name }) as HTMLButtonElement;

// ---------- What it shows ----------

test("shows a loading message, then each student's result for their latest attempt", async () => {
  const response = delayed<SimilaritySummary[]>();
  const checked = "2026-11-26T10:15:00Z";
  openApp(URL, {
    ...routes([
      rosterRow(11, "Amna Test", { id: 70, attempt: 2 }),
      rosterRow(12, "Bilal Test", { id: 71 }),
      rosterRow(13, "Zero Result", { id: 72 }),
      rosterRow(14, "Earlier Attempt", { id: 74, attempt: 2 }),
      rosterRow(15, "Not Checked", { id: 75 }),
      rosterRow(16, "No Submission", null),
      rosterRow(17, "No Text", { id: 77 }),
      rosterRow(18, "Old Check", { id: 78 }),
    ]),
    [SUMMARIES]: () => response.promise,
  });
  expect(await screen.findByText(/Loading similarity results/)).toBeTruthy();

  const date = formatDateTime(checked);
  response.send([
    summary(69, { similar_pct: 99, new_pct: 1 }), // Amna's first attempt
    summary(70, { similar_pct: 66.7, new_pct: 33.3, sentence_count: 3, checked_at: checked }),
    summary(71, { similar_pct: 12.5, new_pct: 87.5, sentence_count: 8, checked_at: checked }),
    summary(72, { similar_pct: 0, new_pct: 100, has_comparisons: false, checked_at: checked }),
    summary(73, { similar_pct: 60, new_pct: 40 }), // Earlier Attempt's first attempt
    summary(77, { similar_pct: 0, new_pct: 0, sentence_count: 0, has_comparisons: false, checked_at: checked }),
    summary(78, { similar_pct: null, new_pct: null, report_status: "pending_module_c", checked_at: checked }),
  ]);
  await heading();

  expect(cells("Amna Test")).toEqual(["Report ready", "66.7%", "33.3%", "3", "Yes", date]);
  expect(within(row("Amna Test")).getByText("Attempt 2")).toBeTruthy();
  expect(cells("Bilal Test")).toEqual(["Report ready", "12.5%", "87.5%", "8", "Yes", date]);
  expect(cells("Zero Result")).toEqual(["Report ready", "0.0%", "100.0%", "4", "No", date]);
  expect(cells("Earlier Attempt")).toEqual(["Not checked", "—", "—", "—", "—", "—"]);
  expect(cells("Not Checked")).toEqual(["Not checked", "—", "—", "—", "—", "—"]);
  expect(cells("No Submission")).toEqual(["No submission", "—", "—", "—", "—", "—"]);
  expect(cells("No Text")).toEqual(["No text to compare", "—", "—", "0", "Not known", date]);
  expect(cells("Old Check")).toEqual(["Check again needed", "—", "—", "4", "Yes", date]);
  expect(screen.queryByText(/99\.0%|60\.0%|pending_module_c/)).toBeNull();

  // Each row only has the actions that make sense for it.
  const actions = (name: string) =>
    [...within(row(name)).queryAllByRole("link"), ...within(row(name)).queryAllByRole("button")].map((e) => e.textContent);
  expect(actions("Amna Test")).toEqual(["Open report", "Check again"]);
  expect(actions("Earlier Attempt")).toEqual(["Check"]);
  expect(actions("No Submission")).toEqual([]);
  expect(actions("Old Check")).toEqual(["Check again"]);
  const link = screen.getByRole("link", { name: "Open report: Amna Test" });
  expect(link.getAttribute("href")).toBe("/teacher/submissions/70/similarity");
});

test("says the results are for teacher review and the thresholds are provisional", async () => {
  openApp(URL, routes());
  await heading();
  expect(screen.getByText(/indicators for teacher review\. They don't show that a student copied/)).toBeTruthy();
  expect(screen.getByText(/thresholds are provisional/)).toBeTruthy();
  expect(document.body.textContent).not.toMatch(/plagiari|cheat|guilty/i);
});

test("explains when there are no students", async () => {
  openApp(URL, routes([]));
  expect(await screen.findByText("No students yet")).toBeTruthy();
  expect(screen.queryByRole("table")).toBeNull();
});

test("changing the assignment never shows the previous one's results", async () => {
  const response = delayed<SimilaritySummary[]>();
  openApp(URL, {
    ...routes(undefined, [summary(70, { similar_pct: 66.7, new_pct: 33.3 })]),
    "GET /api/teacher/assignments/6/roster": [rosterRow(12, "Bilal Test", { id: 80 })],
    "GET /api/teacher/assignments/6/similarity": () => response.promise,
  });
  await heading();
  fireEvent.change(screen.getByLabelText("Choose an assignment"), { target: { value: "6" } });

  expect(currentPage()).toBe("/teacher/assignments/6/similarity");
  expect(screen.getByText(/Loading similarity results/)).toBeTruthy();
  expect(screen.queryByText("Amna Test")).toBeNull();

  response.send([summary(80, { similar_pct: 25, new_pct: 75 })]);
  await screen.findByText("Bilal Test");
  expect(cells("Bilal Test").slice(1, 3)).toEqual(["25.0%", "75.0%"]);
  expect(screen.queryByText("66.7%")).toBeNull();
});

test("the assignment page links to its overview", async () => {
  openApp("/teacher/assignments/5", { ...routes(), "GET /api/teacher/assignments/5": assignment(5, "Essay") });
  fireEvent.click(await screen.findByRole("link", { name: "Similarity" }));
  await heading();
  expect(currentPage()).toBe(URL);
});

// ---------- Checks ----------

test("a check shows its progress, blocks other checks and then updates the results", async () => {
  const check = delayed<unknown>();
  const server: Record<string, unknown> = {
    ...routes(
      [rosterRow(11, "Amna Test", { id: 70 }), rosterRow(12, "Bilal Test", { id: 71 })],
      [summary(71, { similar_pct: 10, new_pct: 90 })],
    ),
    "POST /api/check/70": () => check.promise,
  };
  const calls = openApp(URL, server);
  await heading();

  const start = button("Check: Amna Test");
  fireEvent.click(start);
  fireEvent.click(start);
  expect(await screen.findByText("Checking for similar work…")).toBeTruthy();
  expect(button("Check: Amna Test").disabled).toBe(true);
  expect(button("Check again: Bilal Test").disabled).toBe(true);
  expect((screen.getByLabelText("Choose an assignment") as HTMLSelectElement).disabled).toBe(true);
  expect(cells("Bilal Test")[1]).toBe("10.0%"); // earlier results stay on the page
  fireEvent.click(button("Check again: Bilal Test"));
  expect(calls.filter((call) => call.route.startsWith("POST")).map((call) => call.route)).toEqual(["POST /api/check/70"]);
  expect(count(calls, SUMMARIES)).toBe(1);

  server[SUMMARIES] = [summary(70, { similar_pct: 75, new_pct: 25 }), summary(71, { similar_pct: 10, new_pct: 90 })];
  check.send({});
  await waitFor(() => expect(cells("Amna Test").slice(0, 3)).toEqual(["Report ready", "75.0%", "25.0%"]));
  expect(screen.getByText("The similarity check is finished.")).toBeTruthy();
  expect(screen.queryByText("Checking for similar work…")).toBeNull();
  expect(button("Check again: Amna Test").disabled).toBe(false);
  expect((screen.getByLabelText("Choose an assignment") as HTMLSelectElement).disabled).toBe(false);
});

test.each([
  [409, "A similarity check or assignment deletion is in progress. Please try again shortly."],
  [422, "This submission can't be read. The file may be damaged, scanned or have too little text."],
  [500, "The similarity report couldn't be created, so nothing was saved. Please try again."],
  [503, "Similarity checking isn't available right now. Please contact the administrator."],
])("a %s error during a check shows its message and keeps the earlier result", async (status, message) => {
  const server: Record<string, unknown> = {
    ...routes(undefined, [summary(70)]), "POST /api/check/70": fail(status, message),
  };
  openApp(URL, server);
  await heading();
  fireEvent.click(button("Check again: Amna Test"));

  expect((await screen.findByRole("alert")).textContent).toContain(message);
  expect(screen.queryByText("The similarity check is finished.")).toBeNull();
  expect(cells("Amna Test")[1]).toBe("50.0%");

  server["POST /api/check/70"] = {}; // trying again works and removes the error
  fireEvent.click(button("Check again: Amna Test"));
  await screen.findByText("The similarity check is finished.");
  expect(screen.queryByRole("alert")).toBeNull();
});

test("explains if the server can't be reached during a check", async () => {
  openApp(URL, { ...routes(), "POST /api/check/70": () => { throw new TypeError("Failed to fetch"); } });
  await heading();
  fireEvent.click(button("Check: Amna Test"));
  expect((await screen.findByRole("alert")).textContent).toContain("Can't reach the server");
  expect(button("Check: Amna Test").disabled).toBe(false);
});

test("a new check replaces the previous message, so success and errors never appear together", async () => {
  const server: Record<string, unknown> = { ...routes(undefined, [summary(70)]), "POST /api/check/70": {} };
  openApp(URL, server);
  await heading();
  const run = () => fireEvent.click(button("Check again: Amna Test"));
  const success = () => screen.queryByText("The similarity check is finished.");
  const progress = () => screen.queryByText("Checking for similar work…");
  const error = () => screen.queryByRole("alert");

  run();
  await waitFor(() => expect(success()).toBeTruthy());

  // The success message goes as soon as a new check starts, and doesn't come back if it fails.
  const failing = delayed<unknown>();
  server["POST /api/check/70"] = () => failing.promise;
  run();
  await waitFor(() => expect(progress()).toBeTruthy());
  expect(success()).toBeNull();
  failing.send(fail(503, "Similarity checking isn't available right now."));
  await waitFor(() => expect(error()?.textContent).toContain("isn't available right now"));
  expect(success()).toBeNull();
  expect(progress()).toBeNull();

  // The error also goes as soon as a new check starts, and only the success message is left.
  const working = delayed<unknown>();
  server["POST /api/check/70"] = () => working.promise;
  run();
  await waitFor(() => expect(progress()).toBeTruthy());
  expect(error()).toBeNull();
  working.send({});
  await waitFor(() => expect(success()).toBeTruthy());
  expect(error()).toBeNull();
  expect(progress()).toBeNull();
});

// ---------- Errors and access ----------

test.each([
  [403, "You don't have permission to access this."],
  [500, "Something broke."],
  [503, "Please try later."],
])("a %s error while loading can be retried", async (status, message) => {
  const server = { ...routes(), [SUMMARIES]: fail(status, message) as unknown };
  openApp(URL, server);
  expect(await screen.findByText(message)).toBeTruthy();
  expect(screen.queryByRole("table")).toBeNull();

  server[SUMMARIES] = [];
  fireEvent.click(screen.getByRole("button", { name: "Try again" }));
  await heading();
  expect(screen.queryByText(message)).toBeNull();
});

test("an assignment that isn't the teacher's shows 'Page not found'", async () => {
  openApp(URL, {
    ...routes(),
    "GET /api/teacher/assignments/5/roster": fail(404, "Assignment not found."),
    [SUMMARIES]: fail(404, "Assignment not found."),
  });
  expect(await screen.findByText("Page not found")).toBeTruthy();
});

test("an expired session goes to the teacher sign-in page and remembers this page", async () => {
  openApp(URL, { ...routes(), [SUMMARIES]: fail(401, "Your session has expired. Please sign in again.") });
  expect(await screen.findByText("Teacher sign in")).toBeTruthy();
  expect(currentPage()).toBe(`/teacher/login?next=${encodeURIComponent(URL)}`);
});

test("a user who isn't signed in goes to the teacher sign-in page, and nothing is loaded", async () => {
  const calls = openApp(URL, {}, null);
  expect(await screen.findByText("Teacher sign in")).toBeTruthy();
  expect(currentPage()).toBe(`/teacher/login?next=${encodeURIComponent(URL)}`);
  expect(calls.some((call) => call.route.includes("/teacher/"))).toBe(false);
});

test("a student goes to their own dashboard, and no teacher data is loaded", async () => {
  const calls = openApp(URL, {
    "GET /api/student/dashboard": fail(500, "The dashboard isn't part of this test."),
    "GET /api/student/courses/mine": [],
  }, "student");
  await waitFor(() => expect(currentPage()).toBe("/student"));
  await screen.findByText("The dashboard isn't part of this test.");
  expect(screen.queryByText("Similarity overview")).toBeNull();
  expect(calls.some((call) => call.route.includes("/teacher/"))).toBe(false);
});
