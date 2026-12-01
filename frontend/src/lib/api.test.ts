import { afterEach, expect, test, vi } from "vitest";
import { fail, fakeServer, report, summary } from "../test/setup";
import { api, ApiError, setUnauthorizedHandler } from "./api";

afterEach(() => setUnauthorizedHandler(null));

const checkResult = {
  submission_id: 7, checked_at: "2026-11-25T09:30:00Z", sentence_count: 4, report_status: "ready",
};

const REQUESTS = [
  { route: "GET /api/teacher/assignments/5/similarity", call: () => api.teacher.similarity(5), response: [summary(7)] },
  { route: "GET /api/report/7", call: () => api.teacher.similarityReport(7), response: report },
  { route: "POST /api/check/7", call: () => api.teacher.checkSimilarity(7), response: checkResult },
];

test.each(REQUESTS)("$route uses the right address, cookie and protection header", async ({ route, call, response }) => {
  const calls = fakeServer({ [route]: response });
  expect(await call()).toEqual(response);
  expect(calls).toHaveLength(1);
  expect(calls[0].route).toBe(route);
  expect(calls[0].init.credentials).toBe("include");
  expect(calls[0].init.headers).toMatchObject({ "X-Requested-With": "XMLHttpRequest" });
  expect(calls[0].init.body).toBeUndefined();
});

const ERRORS = REQUESTS.flatMap((r) => [403, 404, 409, 422, 500, 503].map((status) => ({ ...r, status })));

test.each(ERRORS)("$route passes on a $status error and the server's message", async ({ route, call, status }) => {
  fakeServer({ [route]: fail(status, "The server's message.") });
  const error = await call().catch((e: unknown) => e);
  expect(error).toBeInstanceOf(ApiError);
  expect(error).toMatchObject({ status, message: "The server's message." });
});

test.each(REQUESTS)("$route ends the session after a 401 error", async ({ route, call }) => {
  fakeServer({ [route]: fail(401, "Your session has expired. Please sign in again.") });
  const signedOut = vi.fn();
  setUnauthorizedHandler(signedOut);
  await expect(call()).rejects.toMatchObject({ status: 401 });
  expect(signedOut).toHaveBeenCalledOnce();
});

test.each(REQUESTS)("$route explains when the server can't be reached", async ({ route, call }) => {
  fakeServer({ [route]: () => { throw new TypeError("Failed to fetch"); } });
  await expect(call()).rejects.toMatchObject({ status: 0, message: expect.stringContaining("Can't reach the server") });
});
