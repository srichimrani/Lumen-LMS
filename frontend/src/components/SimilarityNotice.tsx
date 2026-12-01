import { Alert } from "./ui/Feedback";

/** Shown on both similarity pages, because the results aren't proof of plagiarism. */
export function SimilarityNotice() {
  return (
    <Alert tone="info" title="For teacher review">
      <p>
        These results are indicators for teacher review. They don't show that a student copied. Please review the work
        before making a decision.
      </p>
      <p>
        The thresholds are provisional and can give incorrect results. Results may not include newer work or files that
        couldn't be read.
      </p>
    </Alert>
  );
}

/** Shows whether the latest check is running, failed or finished. Only one message is shown at a time. */
export function SimilarityCheckStatus({
  checking,
  error,
  finished,
}: {
  checking: boolean;
  error: string | null;
  finished: boolean;
}) {
  if (checking) {
    return (
      <Alert tone="info" title="Checking for similar work…">
        This can take a while. Any earlier result stays the same until the check finishes.
      </Alert>
    );
  }
  if (error) return <Alert tone="error" title="The check didn't finish">{error}</Alert>;
  return finished ? <Alert tone="success" title="The similarity check is finished." /> : null;
}
