import { useState } from "react";
import { api, tokenStore, type User } from "../lib/api";
import type { TrustPageId } from "../lib/trust";

export default function AuthForm({
  onAuthenticated,
  onShowTrust,
  onForgotPassword,
}: {
  onAuthenticated: (user: User) => void;
  onShowTrust: (id: TrustPageId) => void;
  onForgotPassword: () => void;
}) {
  const [mode, setMode] = useState<"login" | "register">("login");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [displayName, setDisplayName] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit(event: React.FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const result =
        mode === "register"
          ? await api.register(email, password, displayName)
          : await api.login(email, password);
      tokenStore.set(result.access_token);
      onAuthenticated(result.user);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Something went wrong.");
    } finally {
      setBusy(false);
    }
  }

  async function tryDemo() {
    setBusy(true);
    setError(null);
    try {
      const result = await api.demo();
      tokenStore.set(result.access_token);
      onAuthenticated(result.user);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Demo unavailable.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="auth-card">
      <h1>StayValid</h1>
      <p className="tagline">
        Never lose status over a missed date.
        <br />
        <strong>Dates, not documents</strong> — we never ask for passport
        numbers, SEVIS IDs, or photos.
      </p>
      <form onSubmit={submit}>
        {mode === "register" && (
          <label>
            Name
            <input
              value={displayName}
              onChange={(e) => setDisplayName(e.target.value)}
              autoComplete="name"
            />
          </label>
        )}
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
        <label>
          Password
          <input
            type="password"
            required
            minLength={8}
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            autoComplete={mode === "register" ? "new-password" : "current-password"}
          />
        </label>
        {error && <p className="error" role="alert">{error}</p>}
        <button type="submit" disabled={busy}>
          {mode === "register" ? "Create account" : "Log in"}
        </button>
      </form>
      <button type="button" className="secondary" onClick={tryDemo} disabled={busy}>
        Try the demo account
      </button>
      {mode === "login" && (
        <p className="switch-mode">
          <button type="button" className="link" onClick={onForgotPassword}>
            Forgot password?
          </button>
        </p>
      )}
      <p className="switch-mode">
        {mode === "login" ? (
          <>
            New here?{" "}
            <button type="button" className="link" onClick={() => setMode("register")}>
              Create an account
            </button>
          </>
        ) : (
          <>
            Already have an account?{" "}
            <button type="button" className="link" onClick={() => setMode("login")}>
              Log in
            </button>
          </>
        )}
      </p>
      <p className="switch-mode">
        <button type="button" className="link" onClick={() => onShowTrust("privacy")}>
          Privacy Policy
        </button>
        {" · "}
        <button type="button" className="link" onClick={() => onShowTrust("terms")}>
          Terms of Use
        </button>
        {" · "}
        <button type="button" className="link" onClick={() => onShowTrust("disclaimer")}>
          DSO Disclaimer
        </button>
      </p>
    </div>
  );
}
