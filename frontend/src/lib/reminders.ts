/**
 * Pure logic for the dashboard reminder-preferences controls
 * (Phase B step 4 follow-up: channel choice, quiet hours, snooze,
 * and acknowledge move from API-only into the dashboard).
 *
 * Every rule here mirrors a backend rule in
 * `backend/app/schemas.py` / `services/reminders.py`, so the panel
 * never offers an action the API would reject — and the backend
 * still re-checks everything, because client validation is a
 * convenience, never the enforcement. Kept separate from the React
 * components so the rules are unit-testable without a DOM.
 */

export type ReminderChannel = "email" | "in_app";

export interface ReminderPreferences {
  channel: ReminderChannel;
  quiet_start: string | null;
  quiet_end: string | null;
}

const HHMM = /^([01]\d|2[0-3]):[0-5]\d$/;

/** A quiet-hours value is "HH:MM" in 24-hour time (mirrors the
 * backend's ReminderPreferencesIn validator). */
export function isValidHHMM(value: string): boolean {
  return HHMM.test(value.trim());
}

/**
 * Validate a preferences form exactly as the backend would:
 * the channel must be one of the two known values, quiet hours are
 * both-or-neither (an empty field means "not set"), each set value
 * must be HH:MM, and start and end must differ — a zero-length
 * window would silently mean "never email me".
 * Returns a plain-English error, or null when the form is valid.
 */
export function preferencesError(
  channel: string,
  quietStart: string,
  quietEnd: string,
): string | null {
  if (channel !== "email" && channel !== "in_app") {
    return "Choose how reminders should reach you.";
  }
  const start = quietStart.trim();
  const end = quietEnd.trim();
  if ((start === "") !== (end === "")) {
    return "Quiet hours need both a start and an end — or clear both for no quiet hours.";
  }
  if (start !== "" && !isValidHHMM(start)) {
    return "Quiet-hours start must be a time like 22:00.";
  }
  if (end !== "" && !isValidHHMM(end)) {
    return "Quiet-hours end must be a time like 07:00.";
  }
  if (start !== "" && start === end) {
    return "Quiet-hours start and end must be different times.";
  }
  return null;
}

/** Build the API payload: empty quiet fields become null (no quiet
 * hours), set values are trimmed. Only call when preferencesError
 * returned null. */
export function preferencesPayload(
  channel: ReminderChannel,
  quietStart: string,
  quietEnd: string,
): ReminderPreferences {
  const start = quietStart.trim();
  const end = quietEnd.trim();
  return {
    channel,
    quiet_start: start === "" ? null : start,
    quiet_end: end === "" ? null : end,
  };
}

/** Saving is allowed only with a valid form and no request in flight. */
export function canSavePreferences(
  channel: string,
  quietStart: string,
  quietEnd: string,
  busy: boolean,
): boolean {
  return !busy && preferencesError(channel, quietStart, quietEnd) === null;
}

/** One plain-English line describing the saved preferences. */
export function preferencesSummary(prefs: ReminderPreferences): string {
  const channel =
    prefs.channel === "in_app"
      ? "Reminders stay in this dashboard — no email is sent."
      : "Reminders are sent by email.";
  if (prefs.quiet_start && prefs.quiet_end) {
    return `${channel} Quiet hours: ${prefs.quiet_start}–${prefs.quiet_end} — email waits until they end.`;
  }
  return `${channel} No quiet hours set.`;
}

/** Snooze length must be a whole number of days, 1–30 (mirrors the
 * backend's SnoozeIn bounds). */
export function isValidSnoozeDays(days: number): boolean {
  return Number.isInteger(days) && days >= 1 && days <= 30;
}

/** The snooze choices the dashboard offers, in days. */
export const SNOOZE_CHOICES = [1, 7, 14, 30] as const;

/** Only an open reminder (pending or due) can be snoozed or
 * acknowledged — sent/acknowledged rows are history (mirrors the
 * backend services, which raise for anything else). */
export function isOpenReminder(status: string): boolean {
  return status === "pending" || status === "due";
}

export function canSnooze(status: string, days: number, busy: boolean): boolean {
  return !busy && isOpenReminder(status) && isValidSnoozeDays(days);
}

export function canAcknowledge(status: string, busy: boolean): boolean {
  return !busy && isOpenReminder(status);
}

/**
 * A renewal date for acknowledge must be a real YYYY-MM-DD date in
 * the future (the backend requires new_expiry_date > today, because
 * acknowledging with an already-past date would instantly re-expire
 * the document). `today` is passed in as YYYY-MM-DD so the rule is
 * deterministic in tests; ISO dates compare correctly as strings.
 */
export function isValidRenewalDate(value: string, today: string): boolean {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(value)) return false;
  const parsed = new Date(`${value}T00:00:00Z`);
  if (Number.isNaN(parsed.getTime())) return false;
  if (parsed.toISOString().slice(0, 10) !== value) return false;
  return value > today;
}

export function canAcknowledgeWithRenewal(
  status: string,
  newExpiryDate: string,
  today: string,
  busy: boolean,
): boolean {
  return (
    canAcknowledge(status, busy) && isValidRenewalDate(newExpiryDate, today)
  );
}
