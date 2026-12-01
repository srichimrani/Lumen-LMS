import { act, renderHook } from "@testing-library/react";
import { expect, test, vi } from "vitest";
import { assignment, count, delayed, fail, fakeServer, student, summary } from "../test/setup";
import {
  assignmentName,
  formatPercent,
  formatScore,
  otherWorkLabel,
  parseSource,
  studentName,
  useSimilarityCheck,
} from "./similarity";

test.each([
  [0, "0.0%"], // a real result, so it isn't shown as missing
  [33.3, "33.3%"],
  [100, "100.0%"],
  [null, "—"],
  [undefined, "—"],
])("percentage %s is shown as %s", (value, expected) => {
  expect(formatPercent(value)).toBe(expected);
});

test.each([
  [0.7399, "0.739"], // must not look like it reached 0.74
  [0.799999, "0.799"], // must not look like it reached 0.80
  [0.74, "0.740"],
  [0.8, "0.800"],
  [0.57, "0.570"], // numbers like these can't be stored exactly, but mustn't lose a thousandth
  [0.29, "0.290"],
  [0, "0.000"],
  [1, "1.000"],
])("score %s is shown as %s, without rounding up", (score, expected) => {
  expect(formatScore(score)).toBe(expected);
});

test("every score with three decimal places is shown exactly", () => {
  for (let i = 0; i <= 1000; i++) expect(formatScore(i / 1000)).toBe((i / 1000).toFixed(3));
});

test("a source is split into its student and assignment IDs", () => {
  expect(parseSource("12:5")).toEqual({ student: "12", assignment: "5" });
  expect(parseSource("12")).toEqual({ student: "12", assignment: null });
  expect(parseSource("12:")).toEqual({ student: "12", assignment: null });
});

test("names are found by their whole ID, and missing names are never guessed", () => {
  const students = [student(1, "Wrong Student"), student(12, "Bilal Test")];
  expect(studentName(students, "12")).toBe("Bilal Test");
  expect(studentName(students, "2")).toBe("Student ID 2");
  const assignments = [assignment(5, "Essay")];
  expect(assignmentName(assignments, "5")).toBe("Essay");
  expect(assignmentName(assignments, "6")).toBe("Assignment ID 6");
  expect(assignmentName(assignments, null)).toBe("Unknown assignment");
  expect(assignmentName(assignments, undefined)).toBe("Unknown assignment");
});

test("other work is only Yes or No if there was text to compare", () => {
  expect(otherWorkLabel(summary(1, { has_comparisons: true }))).toBe("Yes");
  expect(otherWorkLabel(summary(1, { has_comparisons: false }))).toBe("No");
  expect(otherWorkLabel(summary(1, { has_comparisons: false, sentence_count: 0 }))).toBe("Not known");
  expect(otherWorkLabel(undefined)).toBe("Not known");
});

test("a second check can't start before React updates the page", async () => {
  const response = delayed<unknown>();
  const calls = fakeServer({ "POST /api/check/7": () => response.promise, "POST /api/check/8": {} });
  const onDone = vi.fn();
  const { result } = renderHook(() => useSimilarityCheck(onDone));

  let checks: Promise<void>[] = [];
  act(() => {
    const { check } = result.current; // the same function for all three, as with very quick clicks
    checks = [check(7), check(7), check(8)];
  });
  expect(result.current.checking).toBe(7);
  expect(calls.map((call) => call.route)).toEqual(["POST /api/check/7"]);
  expect(onDone).not.toHaveBeenCalled();

  await act(async () => {
    response.send({});
    await Promise.all(checks);
  });
  expect(onDone).toHaveBeenCalledOnce();
  expect(result.current).toMatchObject({ checking: null, error: null });

  await act(() => result.current.check(8)); // another check can start now
  expect(count(calls, "POST /api/check/8")).toBe(1);
});

test("a new check clears the previous result before the server replies", async () => {
  const server: Record<string, unknown> = { "POST /api/check/7": {} };
  fakeServer(server);
  const { result } = renderHook(() => useSimilarityCheck(() => {}));
  expect(result.current).toMatchObject({ checking: null, error: null, finished: false });

  await act(() => result.current.check(7));
  expect(result.current).toMatchObject({ checking: null, error: null, finished: true });

  const failing = delayed<unknown>();
  server["POST /api/check/7"] = () => failing.promise;
  let check!: Promise<void>;
  act(() => { check = result.current.check(7); });
  expect(result.current).toMatchObject({ checking: 7, error: null, finished: false });
  await act(async () => {
    failing.send(fail(409, "Busy."));
    await check;
  });
  expect(result.current).toMatchObject({ checking: null, error: "Busy.", finished: false });

  const working = delayed<unknown>();
  server["POST /api/check/7"] = () => working.promise;
  act(() => { check = result.current.check(7); });
  expect(result.current).toMatchObject({ checking: 7, error: null, finished: false });
  await act(async () => {
    working.send({});
    await check;
  });
  expect(result.current).toMatchObject({ checking: null, error: null, finished: true });
});
