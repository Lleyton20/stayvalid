import { useState } from "react";
import { api } from "../lib/api";

/**
 * Password reset (Phase C step 6), two modes in one card:
 *
 * - No token: "Forgot password?" — ask for the account email. The
 *   backend answers identically whether or not the account exists, so
 *   this form always lands on the same "check your email" message and
 *   can never be used to probe which emails are registered.
 * - With a token (from the emailed `/#reset=<token>` link): set a new
 *   password. The backend spends the token, so the link works once;
 *   an invalid/expired link surfaces the backend's generic error.
 */
export default function PasswordReset({
  token,
  onDone,
}: {
  token: string | null;
  onDone: () => void;
}) {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [confirmation, setConfirmation] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function submitRequest(event: React.FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const result = await api.requestPasswordReset(email);
      setNotice(result.detail);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Something went wrong.");
    } finally {
      setBusy(false);
    }
  }

  async function submitConfirm(event: React.FormEvent) {
    event.preventDefault();
    setError(null);
    if (password !== confirmation) {
      setError("The two passwords do not match.");
      return;
    }
    if (!token) return;
    setBusy(true);
    try {
      await api.confirmPasswordReset(token, password);
      setNotice(
        "Your password has been reset. Every device has been signed " +
          "out — log in with your new password.",
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : "Something went wrong.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="auth-card">
      <h1>StayValid</h1>
      <p className="tagline">
        {token ? "Set a new password" : "Reset your password"}
      </p>
      {notice ? (
        <>
          <p role="status">{notice}</p>
          <button type="button" onClick={onDone}>
            Back to log in
          </button>
        </>
      ) : token ? (
        <form onSubmit={submitConfirm}>
          <label>
            New password
            <input
              type="password"
              required
              minLength={10}
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              autoComplete="new-password"
            />
          </label>
          <label>
            New password again
            <input
              type="password"
              required
              minLength={10}
              value={confirmation}
              onChange={(e) => setConfirmation(e.target.value)}
              autoComplete="new-password"
            />
          </label>
          {error && (
            <p className="error" role="alert">
              {error}
            </p>
          )}
          <button type="submit" disabled={busy}>
            Reset password
          </button>
        </form>
      ) : (
        <form onSubmit={submitRequest}>
          <label>
            Email
            <input
              type="email"
              required
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              autoComplete="email"
            />
          </label>
          {error && (
            <p className="error" role="alert">
              {error}
            </p>
          )}
          <button type="submit" disabled={busy}>
            Email me a reset link
          </button>
        </form>
      )}
      {!notice && (
        <p className="switch-mode">
          <button type="button" className="link" onClick={onDone}>
            Back to log in
          </button>
        </p>
      )}
    </div>
  );
}
