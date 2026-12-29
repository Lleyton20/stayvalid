import { useState } from "react";
import { api, type User } from "../lib/api";
import {
  canSavePreferences,
  preferencesError,
  preferencesPayload,
  preferencesSummary,
  type ReminderChannel,
} from "../lib/reminders";

/**
 * Dashboard controls for reminder preferences (Phase B step 4
 * follow-up): channel choice and quiet hours were API-only until
 * now. The form mirrors the backend's rules through lib/reminders
 * (both-or-neither quiet hours, HH:MM, no zero-length window) so a
 * student is never offered a save the API would reject — and the
 * backend re-checks everything regardless.
 *
 * Choosing "dashboard only" is a real privacy/respect choice: the
 * backend then never emails the student, in any delivery path.
 * Quiet hours are wall-clock times in the student's own timezone;
 * email due inside the window waits for the first scheduler tick
 * after it ends.
 */
export default function ReminderSettings({
  user,
  onUserChange,
}: {
  user: User;
  onUserChange: (user: User) => void;
}) {
  const [channel, setChannel] = useState<ReminderChannel>(
    user.reminder_channel ?? "email",
  );
  const [quietStart, setQuietStart] = useState(user.quiet_start ?? "");
  const [quietEnd, setQuietEnd] = useState(user.quiet_end ?? "");
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const formError = preferencesError(channel, quietStart, quietEnd);

  async function save(event: React.FormEvent) {
    event.preventDefault();
    if (!canSavePreferences(channel, quietStart, quietEnd, busy)) return;
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const updated = await api.updateReminderPreferences(
        preferencesPayload(channel, quietStart, quietEnd),
      );
      onUserChange(updated);
      setNotice(
        preferencesSummary({
          channel: updated.reminder_channel ?? channel,
          quiet_start: updated.quiet_start ?? null,
          quiet_end: updated.quiet_end ?? null,
        }),
      );
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Your preferences were not saved.",
      );
    } finally {
      setBusy(false);
    }
  }

  return (
    <section aria-label="Reminder preferences">
      <h2>How reminders reach you</h2>
      <p className="hint">
        {preferencesSummary({
          channel: user.reminder_channel ?? "email",
          quiet_start: user.quiet_start ?? null,
          quiet_end: user.quiet_end ?? null,
        })}
      </p>
      <form onSubmit={save}>
        <label>
          Reminder channel
          <select
            value={channel}
            onChange={(e) => setChannel(e.target.value as ReminderChannel)}
          >
            <option value="email">Email</option>
            <option value="in_app">Dashboard only — never email me</option>
          </select>
        </label>
        <label>
          Quiet hours start (your timezone, optional)
          <input
            type="time"
            value={quietStart}
            onChange={(e) => setQuietStart(e.target.value)}
          />
        </label>
        <label>
          Quiet hours end (your timezone, optional)
          <input
            type="time"
            value={quietEnd}
            onChange={(e) => setQuietEnd(e.target.value)}
          />
        </label>
        <p className="hint">
          Set both quiet times to pause email overnight — for example
          22:00 to 07:00. Clear both for no quiet hours.
        </p>
        {formError && quietStart + quietEnd !== "" && (
          <p className="error" role="alert">
            {formError}
          </p>
        )}
        <div className="form-actions">
          <button
            type="submit"
            disabled={!canSavePreferences(channel, quietStart, quietEnd, busy)}
          >
            Save reminder preferences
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
    </section>
  );
}
