/**
 * Empty- and error-state feedback (ROADMAP Phase D step 6).
 *
 * Two rules for every surface:
 *  1. An empty state answers "what do I do next?" — it never just
 *     reports that nothing is there.
 *  2. An error a student sees is a plain sentence with a next step,
 *     never raw technical text (a fetch TypeError, a stringified
 *     object, or a bare "Request failed (500)").
 *
 * Backend `detail` strings are written for students already, so a
 * short, plain detail is passed through unchanged. Anything that
 * looks technical is replaced by the action's fallback, which names
 * what did not happen and what to try next.
 */

export type FeedbackAction =
  | "load"
  | "save"
  | "delete"
  | "guidance"
  | "reminders"
  | "export"
  | "logout";

const FALLBACKS: Record<FeedbackAction, string> = {
  load: "Could not load your dates. Check your connection, then try again.",
  save: "Your date was not saved. Check the dates and try again — nothing was changed.",
  delete:
    "That date was not removed. It is still tracked — try again in a moment.",
  guidance:
    "Renewal guidance could not load. Try again in a moment, or ask your DSO.",
  reminders:
    "Reminder settings were not updated. Your previous settings still apply — try again.",
  export:
    "The calendar export did not download. Try again in a moment.",
  logout: "Logging out ran into a problem. You have been signed out on this device.",
};

/** Substrings that mark a message as technical, not student-facing. */
const TECHNICAL_MARKERS = [
  "TypeError",
  "SyntaxError",
  "Failed to fetch",
  "NetworkError",
  "Request failed (",
  "[object",
  "undefined is not",
  "Cannot read properties",
  "JSON",
  "stack",
];

function looksTechnical(message: string): boolean {
  return TECHNICAL_MARKERS.some((marker) => message.includes(marker));
}

/**
 * Turn an unknown thrown value into a student-facing sentence for
 * `action`. Plain backend details pass through; technical or empty
 * messages become the action's fallback (which always carries a
 * next step).
 */
export function friendlyError(err: unknown, action: FeedbackAction): string {
  if (err instanceof Error) {
    const message = err.message.trim();
    if (
      message.length > 0 &&
      message.length <= 200 &&
      !looksTechnical(message)
    ) {
      return message;
    }
  }
  return FALLBACKS[action];
}

/** Empty state for the tracked-dates list (the onboarding panel sits
 * above it, so this stays short and points at the add button). */
export function noDocumentsMessage(): string {
  return (
    "Nothing tracked yet. Use “+ Track a document” above to add your " +
    "first date — dates only, never document numbers."
  );
}

/**
 * Empty state for the reminders list. The right next step depends on
 * whether any date is tracked at all: with no dates there is nothing
 * to remind about; with dates, reminders exist but none is upcoming.
 */
export function noRemindersMessage(hasDocuments: boolean): string {
  if (!hasDocuments) {
    return (
      "No reminders yet. Reminders are created automatically when you " +
      "track a date — add one above and they will appear here."
    );
  }
  return (
    "No upcoming reminders. New reminders appear here as a tracked " +
    "date gets closer; you can also turn on earlier offsets above."
  );
}

/** Shown when the dashboard itself failed to load after sign-in. */
export function loadFailedMessage(): string {
  return (
    "Your dates could not be loaded. Nothing was changed — check " +
    "your connection and try again."
  );
}
