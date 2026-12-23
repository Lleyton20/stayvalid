import { useState } from "react";
import { api, type MfaSetup, type User } from "../lib/api";
import {
  canConfirm,
  canDisable,
  groupSecret,
  normaliseTotpCode,
  panelState,
} from "../lib/mfa";

/**
 * Dashboard control for authenticator MFA (Phase C step 6 follow-up).
 *
 * Enrolment stays a proof, not a toggle, exactly as the backend
 * enforces it: setup issues a secret, and MFA activates only when
 * the student confirms with a valid code from their authenticator
 * app (that code is then spent). The secret is held only in this
 * component's memory while setup is in progress — never stored in
 * localStorage, a cookie, or the offline snapshot — and is cleared
 * on confirm, cancel, and disable. No QR-code library is used: the
 * student copies the grouped secret, or opens the otpauth:// link
 * on the device that holds their authenticator app.
 */
export default function MfaSettings({
  user,
  onUserChange,
}: {
  user: User;
  onUserChange: (user: User) => void;
}) {
  const [pending, setPending] = useState<MfaSetup | null>(null);
  const [code, setCode] = useState("");
  const [disableCode, setDisableCode] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const state = panelState(Boolean(user.mfa_enabled), pending !== null);

  async function startSetup() {
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      setPending(await api.mfaSetup());
      setCode("");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Setup failed.");
    } finally {
      setBusy(false);
    }
  }

  function cancelSetup() {
    // The unconfirmed secret on the server never activates MFA;
    // dropping our copy ends the enrolment attempt on this device.
    setPending(null);
    setCode("");
    setError(null);
  }

  async function confirm(event: React.FormEvent) {
    event.preventDefault();
    if (!canConfirm(state, code, busy)) return;
    setBusy(true);
    setError(null);
    try {
      await api.mfaConfirm(normaliseTotpCode(code));
      setPending(null);
      setCode("");
      setNotice(
        "Authenticator app sign-in is on. Next time you log in, you will be asked for a code after your password.",
      );
      onUserChange({ ...user, mfa_enabled: true });
    } catch (err) {
      setError(err instanceof Error ? err.message : "That code did not match.");
    } finally {
      setBusy(false);
    }
  }

  async function disable(event: React.FormEvent) {
    event.preventDefault();
    if (!canDisable(state, disableCode, busy)) return;
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      await api.mfaDisable(normaliseTotpCode(disableCode));
      setDisableCode("");
      setNotice("Authenticator app sign-in is off.");
      onUserChange({ ...user, mfa_enabled: false });
    } catch (err) {
      setError(err instanceof Error ? err.message : "That code did not match.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <section aria-label="Account security">
      <h2>Account security</h2>
      {state === "on" ? (
        <>
          <p className="hint">
            Authenticator app sign-in is <strong>on</strong>. After your
            password, logging in asks for a 6-digit code from your
            authenticator app.
          </p>
          <form onSubmit={disable}>
            <label>
              Current authenticator code (required to turn this off)
              <input
                inputMode="numeric"
                autoComplete="one-time-code"
                required
                minLength={6}
                maxLength={6}
                value={disableCode}
                onChange={(e) => setDisableCode(e.target.value)}
              />
            </label>
            <div className="form-actions">
              <button
                type="submit"
                className="secondary"
                disabled={!canDisable(state, disableCode, busy)}
              >
                Turn off authenticator sign-in
              </button>
            </div>
          </form>
        </>
      ) : state === "setup" && pending ? (
        <>
          <p className="hint">
            Add this secret to your authenticator app (for example Google
            Authenticator, Microsoft Authenticator, or Authy), then enter
            the 6-digit code it shows to finish turning this on. The
            secret is shown only during setup and is not stored on this
            device.
          </p>
          <p>
            Secret: <code>{groupSecret(pending.secret)}</code>
          </p>
          <p className="hint">
            On the device with your authenticator app, you can instead
            open this link: <code>{pending.otpauth_uri}</code>
          </p>
          <form onSubmit={confirm}>
            <label>
              Authenticator code
              <input
                inputMode="numeric"
                autoComplete="one-time-code"
                required
                minLength={6}
                maxLength={6}
                value={code}
                onChange={(e) => setCode(e.target.value)}
              />
            </label>
            <div className="form-actions">
              <button type="submit" disabled={!canConfirm(state, code, busy)}>
                Confirm and turn on
              </button>
              <button type="button" className="secondary" onClick={cancelSetup}>
                Cancel setup
              </button>
            </div>
          </form>
        </>
      ) : (
        <>
          <p className="hint">
            Add a second step to signing in: after your password, a
            6-digit code from an authenticator app on your phone. This
            protects your account even if your password is guessed.
          </p>
          <div className="form-actions">
            <button type="button" onClick={startSetup} disabled={busy}>
              Set up authenticator app
            </button>
          </div>
        </>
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
