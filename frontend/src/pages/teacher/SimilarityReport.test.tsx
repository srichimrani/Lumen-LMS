import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { expect, test } from "vitest";
import type { SimilarityReport } from "../../lib/types";
import {
  assignment, count, currentPage, delayed, fail, openApp, report, student, submission, summary,
} from "../../test/setup";
import { formatDateTime } from "../../lib/format";

const URL = "/teacher/submissions/70/similarity";
const REPORT = "GET /api/report/70";
const SUMMARIES = "GET /api/teacher/assignments/5/similarity";

function routes(changes: Record<string, unknown> = {}) {
  return {
    "GET /api/teacher/submissions/70": submission(70),
    [REPORT]: report,
    [SUMMARIES]: [summary(69, { checked_at: "2026-01-01T00:00:00Z" }), summary(70)], // 69 is an earlier attempt
    "GET /api/teacher/students": [student(11, "Amna Test"), student(12, "Bilal Test"), student(13, "Sana Test")],
    "GET /api/teacher/assignments": [assignment(5, "Essay"), assignment(6, "Report")],
    ...changes,
  } as Record<string, unknown>;
}

const heading = () => screen.findByRole("heading", { name: "Similarity report" });
const section = (title: string) => screen.getByRole("heading", { name: title }).closest("section")!;
const sentences = () => within(within(section("Sentences")).getByRole("list")).getAllByRole("listitem");
const button = (name: string) => screen.getByRole("button", { name }) as HTMLButtonElement;
/** The number shown under a heading at the top of the report, such as "Similar". */
const stat = (label: string) => screen.getByText(label, { selector: "p" }).nextElementSibling!.textContent;

// ---------- What it shows ----------

test("shows a loading message, then the student, date and overall results", async () => {
  const response = delayed<SimilarityReport>();
  openApp(URL, routes({ [REPORT]: () => response.promise }));
  expect(await screen.findByText(/Loading similarity report/)).toBeTruthy();

  response.send({ ...report, similar_pct: 66.7, new_pct: 33.3 });
  await heading();
  expect(screen.getByText("Amna Test · Essay · Attempt 2")).toBeTruthy();
  expect(screen.getByText(`Last checked: ${formatDateTime("2026-11-25T09:30:00Z")}`)).toBeTruthy();
  expect([stat("Similar"), stat("New"), stat("Sentences"), stat("Other work to compare")]).toEqual([
    "66.7%", "33.3%", "4", "Yes",
  ]);
  const back = screen.getByRole("link", { name: "Similarity overview" });
  expect(back.getAttribute("href")).toBe("/teacher/assignments/5/similarity");
});

test("shows every sentence in order with its label, colour, score and source", async () => {
  openApp(URL, routes());
  await heading();
  const shown = sentences().map((item) => [...item.querySelectorAll("p")].map((p) => p.textContent));
  expect(shown).toEqual([
    ["First sentence.", "Matched with Bilal Test · Essay"],
    ["Second sentence.", "No matching source found"],
    ["Third sentence.", "Similar to Sana Test · Report"],
    ["Fourth sentence.", "No matching source found"],
  ]);
  const [exact, original, paraphrase, unmatched] = sentences();
  const has = (item: HTMLElement, ...text: string[]) => text.forEach((t) => expect(within(item).getByText(t)).toBeTruthy());
  has(exact, "Exact", "Wording score: 0.950");
  has(original, "Original", "Highest meaning score: 0.739"); // not rounded up to the 0.74 threshold
  has(paraphrase, "Paraphrase", "Meaning score: 0.825");
  has(unmatched, "Original", "Highest meaning score: 0.000");

  // Red, yellow and green. The browser check confirms how these look.
  const colours = (item: HTMLElement) => ["danger", "yellow", "ok"].filter((c) => item.className.includes(c));
  expect([exact, paraphrase, original, unmatched].map(colours)).toEqual([["danger"], ["yellow"], ["ok"], ["ok"]]);
  expect(within(paraphrase).getByText("Paraphrase").className).toContain("bg-yellow-100");

  expect(within(exact).getByRole("link").getAttribute("href")).toBe("/teacher/submissions?assignment=5&student=12");
  expect(within(original).queryByRole("link")).toBeNull();
});

test("shows how much of the work matches each source", async () => {
  openApp(URL, routes({
    [REPORT]: {
      ...report,
      by_source: [
        { student: "12", assignment_id: "5", sentences: 3, percent: 37.5 },
        { student: "13", percent: 12.5 }, // the API allows a missing assignment and sentence count
      ],
    },
  }));
  await heading();
  const items = within(section("Similar work by source")).getAllByRole("listitem");
  expect(items.map((item) => item.textContent)).toEqual([
    "Bilal Test · Essay37.5%3 sentences",
    "Sana Test · Unknown assignment12.5%",
  ]);
  expect(within(items[0]).getByRole("link").getAttribute("href")).toBe("/teacher/submissions?assignment=5&student=12");
  expect(within(items[1]).queryByRole("link")).toBeNull();
});

test("shows IDs when names can't be found", async () => {
  openApp(URL, routes({ "GET /api/teacher/students": [], "GET /api/teacher/assignments": [] }));
  await heading();
  expect(screen.getAllByText("Student ID 12 · Assignment ID 5")).toHaveLength(2); // the source list and the sentence
});

test("says the results are for teacher review and explains each label", async () => {
  openApp(URL, routes());
  await heading();
  expect(screen.getByText(/indicators for teacher review\. They don't show that a student copied/)).toBeTruthy();
  expect(screen.getByText(/thresholds are provisional/)).toBeTruthy();
  expect(screen.getByText(/One changed word can still change the meaning/)).toBeTruthy();
  expect(screen.getByText(/doesn't show that the sentence is original/)).toBeTruthy();
  expect(screen.getByText(/don't compare them/)).toBeTruthy();
  expect(document.body.textContent).not.toMatch(/plagiari|cheat|guilty/i);
});

test("shows students' text as plain text and never as HTML", async () => {
  const text = '<img src="x" onerror="window.hacked = true"><b>Bold</b>';
  openApp(URL, routes({ [REPORT]: { ...report, sentences: [{ ...report.sentences[0], text }] } }));
  await heading();
  expect(within(sentences()[0]).getByText(text)).toBeTruthy();
  expect(sentences()[0].querySelector("img, b")).toBeNull();
  expect("hacked" in window).toBe(false);
});

test("no text to compare isn't shown as a result", async () => {
  openApp(URL, routes({
    [REPORT]: { similar_pct: 0, new_pct: 0, by_source: [], sentences: [] },
    [SUMMARIES]: [summary(70, { sentence_count: 0, has_comparisons: false, similar_pct: 0, new_pct: 0 })],
  }));
  expect(await screen.findByText("No text to compare")).toBeTruthy();
  expect(screen.queryByText("0.0%")).toBeNull();
  expect(screen.queryByText("No other work to compare with")).toBeNull();
  expect(button("Check again").disabled).toBe(false);
});

test("warns that 0% doesn't mean original if there was no other work", async () => {
  const original = [{ text: "Only sentence.", label: "Original", source: null, score: 0 }];
  openApp(URL, routes({
    [REPORT]: { similar_pct: 0, new_pct: 100, by_source: [], sentences: original },
    [SUMMARIES]: [summary(70, { sentence_count: 1, has_comparisons: false, similar_pct: 0, new_pct: 100 })],
  }));
  expect(await screen.findByText("No other work to compare with")).toBeTruthy();
  expect(screen.getByText(/0% similar doesn't show that this work is original/)).toBeTruthy();
  expect([stat("Similar"), stat("New"), stat("Other work to compare")]).toEqual(["0.0%", "100.0%", "No"]);
  expect(screen.getByText("No matching sources were found.")).toBeTruthy();
});

test("the warning isn't shown if there was other work", async () => {
  openApp(URL, routes());
  await heading();
  expect(screen.queryByText("No other work to compare with")).toBeNull();
});

test("the submission page links to its report", async () => {
  openApp("/teacher/submissions/70", routes({
    "GET /api/teacher/submissions?assignment_id=5&student_id=11": [submission(70)],
  }));
  fireEvent.click(await screen.findByRole("link", { name: "Similarity report" }));
  await heading();
  expect(currentPage()).toBe(URL);
});

test("opening another report never shows the previous student's report", async () => {
  const response = delayed<SimilarityReport>();
  openApp(URL, routes({
    "GET /api/teacher/submissions/71": submission(71, {
      student: { id: 12, full_name: "Bilal Test", email: "student12@example.com" },
    }),
    "GET /api/report/71": () => response.promise,
  }));
  await heading();
  window.history.pushState(null, "", "/teacher/submissions/71/similarity");
  fireEvent.popState(window);

  expect(await screen.findByText(/Loading similarity report/)).toBeTruthy();
  expect(screen.queryByText(/Amna Test|First sentence/)).toBeNull();
  response.send({ ...report, sentences: [{ ...report.sentences[1], text: "Bilal's sentence." }] });
  expect(await screen.findByText("Bilal's sentence.")).toBeTruthy();
  expect(screen.getByText("Bilal Test · Essay · Attempt 2")).toBeTruthy();
});

// ---------- Missing reports and checks ----------

test("an unchecked submission can be checked, and its new report is shown", async () => {
  const check = delayed<unknown>();
  const server = routes({
    [REPORT]: fail(404, "This submission hasn't been checked yet."),
    [SUMMARIES]: [summary(69)], // only the earlier attempt has been checked
    "POST /api/check/70": () => check.promise,
  });
  const calls = openApp(URL, server);
  expect(await screen.findByText("Not checked yet")).toBeTruthy();
  expect(screen.getByText("This submission hasn't been checked yet.")).toBeTruthy();
  expect(screen.queryByText(/Last checked/)).toBeNull();
  expect(screen.queryByText(/%/)).toBeNull();

  const start = button("Check");
  fireEvent.click(start);
  fireEvent.click(start);
  expect(await screen.findByText("Checking for similar work…")).toBeTruthy();
  expect(button("Check").disabled).toBe(true);
  expect(count(calls, "POST /api/check/70")).toBe(1);

  server[REPORT] = report;
  server[SUMMARIES] = [summary(70)];
  check.send({});
  expect(await screen.findByText("First sentence.")).toBeTruthy();
  expect(screen.getByText("The similarity check is finished.")).toBeTruthy();
  expect(screen.queryByText("Checking for similar work…")).toBeNull();
  expect(button("Check again").disabled).toBe(false);
});

test.each([
  "This check doesn't have a report. Check the submission again to create one.",
  "The saved report can't be used. Check the submission again to replace it.",
])("an unavailable report shows the server's message and can be checked again: %s", async (message) => {
  const server = routes({ [REPORT]: fail(409, message), "POST /api/check/70": {} });
  openApp(URL, server);
  expect(await screen.findByText("Report not available")).toBeTruthy();
  expect(screen.getByText(message)).toBeTruthy();
  expect(screen.queryByText(/%/)).toBeNull();

  server[REPORT] = report;
  fireEvent.click(button("Check again"));
  expect(await screen.findByText("First sentence.")).toBeTruthy();
  expect(screen.queryByText("Report not available")).toBeNull();
});

test.each([
  [409, "A similarity check or assignment deletion is in progress. Please try again shortly."],
  [422, "This submission can't be read. The file may be damaged, scanned or have too little text."],
  [500, "The similarity report couldn't be created, so nothing was saved. Please try again."],
  [503, "Similarity checking isn't available right now. Please contact the administrator."],
])("a %s error during a check shows its message and keeps the earlier report", async (status, message) => {
  const calls = openApp(URL, routes({ "POST /api/check/70": fail(status, message) }));
  await heading();
  fireEvent.click(button("Check again"));
  expect((await screen.findByRole("alert")).textContent).toContain(message);
  expect(sentences()).toHaveLength(4);
  expect(count(calls, REPORT)).toBe(1);
  expect(button("Check again").disabled).toBe(false);
});

test("a new check replaces the previous message, so success and errors never appear together", async () => {
  const server: Record<string, unknown> = routes({ "POST /api/check/70": {} });
  openApp(URL, server);
  await heading();
  const run = () => fireEvent.click(button("Check again"));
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

test("a submission that doesn't exist isn't shown as 'Not checked yet'", async () => {
  const calls = openApp(URL, routes({
    "GET /api/teacher/submissions/70": fail(404, "Submission not found."),
    [REPORT]: fail(404, "Submission not found."),
  }));
  expect(await screen.findByText("Page not found")).toBeTruthy();
  expect(screen.queryByText("Not checked yet")).toBeNull();
  expect(count(calls, REPORT)).toBe(0);
});

test.each([
  [403, "You don't have permission to access this."],
  [500, "Something broke."],
  [503, "Please try later."],
])("a %s error while loading can be retried", async (status, message) => {
  const server = routes({ [REPORT]: fail(status, message) });
  openApp(URL, server);
  expect(await screen.findByText(message)).toBeTruthy();
  expect(screen.queryByText("Not checked yet")).toBeNull();

  server[REPORT] = report;
  fireEvent.click(screen.getByRole("button", { name: "Try again" }));
  expect(await screen.findByText("First sentence.")).toBeTruthy();
});

test("explains if the server can't be reached", async () => {
  openApp(URL, routes({ [REPORT]: () => { throw new TypeError("Failed to fetch"); } }));
  expect(await screen.findByText(/Can't reach the server/)).toBeTruthy();
});

test("an expired session goes to the teacher sign-in page and remembers this page", async () => {
  openApp(URL, routes({ [REPORT]: fail(401, "Your session has expired. Please sign in again.") }));
  expect(await screen.findByText("Teacher sign in")).toBeTruthy();
  expect(currentPage()).toBe(`/teacher/login?next=${encodeURIComponent(URL)}`);
});

test("a user who isn't signed in goes to the teacher sign-in page, and nothing is loaded", async () => {
  const calls = openApp(URL, {}, null);
  expect(await screen.findByText("Teacher sign in")).toBeTruthy();
  expect(calls.some((call) => /teacher|report/.test(call.route))).toBe(false);
});

test("a student goes to their own dashboard, and the report isn't loaded", async () => {
  const calls = openApp(URL, {
    "GET /api/student/dashboard": fail(500, "The dashboard isn't part of this test."),
    "GET /api/student/courses/mine": [],
  }, "student");
  await waitFor(() => expect(currentPage()).toBe("/student"));
  await screen.findByText("The dashboard isn't part of this test.");
  expect(screen.queryByText("Similarity report")).toBeNull();
  expect(calls.some((call) => /teacher|report/.test(call.route))).toBe(false);
});
