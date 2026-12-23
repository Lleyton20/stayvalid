import { useState } from "react";
import { api } from "../lib/api";
import { accountPanelState, canDeleteAccount } from "../lib/account";

/**
 * Dashboard control for account data ownership (Phase C step 5
 * follow-up): export everything StayValid holds, or delete the
 * account completely — both were API-only until now.
 *
 * Export is one click and downloads a single JSON file. The backend
 * builds it without credential material (no password hash, no
 * session hashes), and there are no document numbers in it by
 * design — StayValid never collected any.
 *
 * Deletion mirrors the backend's guard in the UI: it is a two-step
 * action (open the confirm form, then re-enter the account
 * password) because it is destructive and irreversible — a stolen
 * access token alone must not be able to erase an account, and
 * neither should one stray click. The password lives only in this
 * component's memory while the form is open and is cleared when
 * the form closes or the request settles. On success the parent
 * signs the student out locally: the account, its dates, and its
 * sessions no longer exist, and the offline snapshot on this
 * device is erased with them.
 */
export default function AccountData({
  onDeleted,
}: {
  onDeleted: () => void;
}) {
  const [confirmOpen, setConfirmOpen] = useState(false);
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const state = accountPanelState(confirmOpen);

  async function exportData() {
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      await api.exportAccount();
      setNotice(
        "Your export downloaded — it has your account settings, every tracked date, and every reminder. It never includes passwords or document numbers.",
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : "Export failed.");
    } finally {
      setBusy(false);
    }
  }

  function openConfirm() {
    setConfirmOpen(true);
    setPassword("");
    setError(null);
    setNotice(null);
  }

  function cancelDelete() {
    setConfirmOpen(false);
    setPassword("");
    setError(null);
  }

  async function deleteAccount(event: React.FormEvent) {
    event.preventDefault();
    if (!canDeleteAccount(state, password, busy)) return;
    setBusy(true);
    setError(null);
    try {
      await api.deleteAccount(password);
      setPassword("");
      onDeleted();
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "That password did not match.",
      );
      setBusy(false);
    }
  }

  return (
    <section aria-label="Your data">
      <h2>Your data</h2>
      <p className="hint">
        Everything StayValid holds about you is yours: download it all
        as one file, or delete your account and everything in it.
      </p>
      <div className="form-actions">
        <button type="button" onClick={exportData} disabled={busy}>
          Download my data
        </button>
      </div>
      {state === "confirming" ? (
        <form onSubmit={deleteAccount}>
          <p className="hint">
            Deleting is permanent: your account, every tracked date,
            and every reminder are erased and cannot be brought back.
            Enter your account password to confirm — this is required
            so a signed-in session alone cannot erase your account.
          </p>
          <label>
            Account password
            <input
              type="password"
              autoComplete="current-password"
              required
              maxLength={128}
              value={password}
              onChange={(e) => setPassword(e.target.value)}
            />
          </label>
          <div className="form-actions">
            <button
              type="submit"
              className="secondary"
              disabled={!canDeleteAccount(state, password, busy)}
            >
              Permanently delete my account
            </button>
            <button
              type="button"
              className="secondary"
              onClick={cancelDelete}
              disabled={busy}
            >
              Keep my account
            </button>
          </div>
        </form>
      ) : (
        <div className="form-actions">
          <button
            type="button"
            className="secondary"
            onClick={openConfirm}
            disabled={busy}
          >
            Delete my account…
          </button>
        </div>
      )}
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
