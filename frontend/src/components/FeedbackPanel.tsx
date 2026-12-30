import { useEffect, useState } from "react";
import { api } from "../lib/api";
import {
  FEEDBACK_CATEGORIES,
  canSubmitFeedback,
  categoryLabel,
  feedbackError,
  feedbackPayload,
  type FeedbackCategory,
  type FeedbackItem,
} from "../lib/feedbackForm";

/**
 * Pilot feedback panel (Phase E step 2): a student can say what
 * confused them, what broke, or what they wish StayValid did —
 * without leaving the app or emailing anyone. Their own past
 * feedback is listed back to them (newest first); nobody else's is
 * ever shown. Feedback is stored under their account, is part of
 * their account export, and is deleted when they delete the account.
 *
 * The warning under the box matters: feedback is free text, and the
 * backend refuses — without storing or echoing — any message that
 * looks like it contains a document number.
 */
export default function FeedbackPanel() {
  const [category, setCategory] = useState<FeedbackCategory>("confused");
  const [message, setMessage] = useState("");
  const [items, setItems] = useState<FeedbackItem[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    let live = true;
    api
      .listFeedback()
      .then((rows) => {
        if (live) setItems(rows);
      })
      .catch(() => {
        /* the list is a nicety; a failed load must not block sending */
      });
    return () => {
      live = false;
    };
  }, []);

  const formError = feedbackError(category, message);

  async function submit(event: React.FormEvent) {
    event.preventDefault();
    if (!canSubmitFeedback(category, message, busy)) return;
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const created = await api.submitFeedback(feedbackPayload(category, message));
      setItems((prev) => [created, ...prev]);
      setMessage("");
      setNotice("Thanks — your feedback was saved. It is reviewed weekly during the pilot.");
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Your feedback was not saved.",
      );
    } finally {
      setBusy(false);
    }
  }

  return (
    <section aria-label="Pilot feedback">
      <h2>Tell us how StayValid is doing</h2>
      <p className="hint">
        Confused by something, hit a problem, or have an idea? Send it
        here — feedback is reviewed weekly during the pilot, and fixes
        ship from what students actually report.
      </p>
      <form onSubmit={submit}>
        <label>
          Kind of feedback
          <select
            value={category}
            onChange={(e) => setCategory(e.target.value as FeedbackCategory)}
          >
            {FEEDBACK_CATEGORIES.map((c) => (
              <option key={c.value} value={c.value}>
                {c.label}
              </option>
            ))}
          </select>
        </label>
        <label>
          What happened?
          <textarea
            value={message}
            onChange={(e) => setMessage(e.target.value)}
            maxLength={1000}
            rows={4}
          />
        </label>
        <p className="hint">
          Please never include a passport, SEVIS, or other document
          number — StayValid stores dates, not documents, and feedback
          with a number in it is refused and not saved. Dates are fine
          to mention.
        </p>
        {formError && message !== "" && (
          <p className="error" role="alert">
            {formError}
          </p>
        )}
        <div className="form-actions">
          <button
            type="submit"
            disabled={!canSubmitFeedback(category, message, busy)}
          >
            Send feedback
          </button>
        </div>
      </form>
      {notice && (
        <p className="privacy-note" role="status">
          {notice}
        </p>
      )}
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      {items.length > 0 && (
        <>
          <h3>Your feedback</h3>
          <ul>
            {items.map((item) => (
              <li key={item.id}>
                {categoryLabel(item.category)} — {item.message}
              </li>
            ))}
          </ul>
        </>
      )}
    </section>
  );
}
