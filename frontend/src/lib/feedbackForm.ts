/**
 * Pure logic for the pilot feedback panel (Phase E step 2).
 *
 * Rules mirror the backend (`schemas.FeedbackIn` +
 * `services/feedback.py`): a known category, a message of 5–1000
 * characters after trimming, and never a document number — the
 * backend runs the agent's date-aware detector and refuses (without
 * storing or echoing) anything that looks like one, so the panel
 * warns about numbers up front instead of letting a student paste
 * one. Dates are fine to mention; the backend re-checks everything.
 */

export type FeedbackCategory = "confused" | "bug" | "idea" | "other";

export interface FeedbackItem {
  id: number;
  category: FeedbackCategory;
  message: string;
  created_at: string | null;
}

export const FEEDBACK_CATEGORIES: { value: FeedbackCategory; label: string }[] = [
  { value: "confused", label: "Something confused me" },
  { value: "bug", label: "Something broke" },
  { value: "idea", label: "I have an idea" },
  { value: "other", label: "Something else" },
];

export const FEEDBACK_MIN_LENGTH = 5;
export const FEEDBACK_MAX_LENGTH = 1000;

export function isFeedbackCategory(value: string): value is FeedbackCategory {
  return FEEDBACK_CATEGORIES.some((c) => c.value === value);
}

/** Plain-English form error, or null when the form can be sent. */
export function feedbackError(category: string, message: string): string | null {
  if (!isFeedbackCategory(category)) return "Choose what kind of feedback this is.";
  const text = message.trim();
  if (text.length < FEEDBACK_MIN_LENGTH)
    return "Tell us what happened in a few words.";
  if (text.length > FEEDBACK_MAX_LENGTH)
    return `Please keep feedback under ${FEEDBACK_MAX_LENGTH} characters.`;
  return null;
}

export function canSubmitFeedback(
  category: string,
  message: string,
  busy: boolean,
): boolean {
  return !busy && feedbackError(category, message) === null;
}

/** The exact payload sent to POST /feedback (message trimmed). */
export function feedbackPayload(category: FeedbackCategory, message: string) {
  return { category, message: message.trim() };
}

export function categoryLabel(category: string): string {
  return FEEDBACK_CATEGORIES.find((c) => c.value === category)?.label ?? "Something else";
}
