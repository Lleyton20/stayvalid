import { useCallback, useEffect, useRef, useState } from "react";
import AgentChat from "./components/AgentChat";
import AuthForm from "./components/AuthForm";
import PasswordReset from "./components/PasswordReset";
import { resetTokenFromHash } from "./lib/reset";
import Onboarding from "./components/Onboarding";
import { shouldShowOnboarding } from "./lib/onboarding";
import TrustPage from "./components/TrustPage";
import {
  friendlyError,
  loadFailedMessage,
  noDocumentsMessage,
  noRemindersMessage,
} from "./lib/feedback";
import type { TrustPageId } from "./lib/trust";
import {
  clearSnapshot,
  loadSnapshot,
  offlineBanner,
  saveSnapshot,
} from "./lib/pwa";
import DocumentCard from "./components/DocumentCard";
import DocumentForm from "./components/DocumentForm";
import MfaSettings from "./components/MfaSettings";
import AccountData from "./components/AccountData";
import ReminderSettings from "./components/ReminderSettings";
import FeedbackPanel from "./components/FeedbackPanel";
import { canAcknowledge, canSnooze } from "./lib/reminders";
import {
  api,
  tokenStore,
  type Dashboard,
  type DocumentInput,
  type DocumentType,
  type Guidance,
  type Reminder,
  type TrackedDocument,
  type User,
} from "./lib/api";

const ALL_OFFSETS = [180, 120, 90, 60, 45, 30, 21, 14, 7, 3, 1, 0];

/**
 * Keyboard and screen-reader shortcut past the header actions to the
 * main content (ROADMAP Phase D accessibility pass). Visually hidden
 * until focused; every top-level view renders it first and gives its
 * <main> id="main-content" tabIndex={-1} so the link can move focus.
 */
function SkipLink() {
  return (
    <a className="skip-link" href="#main-content">
      Skip to main content
    </a>
  );
}

export default function App() {
  const [user, setUser] = useState<User | null>(null);
  const [dashboard, setDashboard] = useState<Dashboard | null>(null);
  const [reminders, setReminders] = useState<Reminder[]>([]);
  const [editing, setEditing] = useState<TrackedDocument | "new" | null>(null);
  const [presetType, setPresetType] = useState<DocumentType | undefined>(
    undefined,
  );
  const [guidance, setGuidance] = useState<Guidance | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [trustPage, setTrustPage] = useState<TrustPageId | null>(null);
  // Password reset (Phase C step 6): a reset link lands on
  // `/#reset=<token>`; "Forgot password?" opens the same card without
  // a token. `undefined` = card closed, `null` token = request mode.
  const [resetToken, setResetToken] = useState<string | null | undefined>(
    () =>
      typeof window === "undefined"
        ? undefined
        : (resetTokenFromHash(window.location.hash) ?? undefined),
  );

  function closeReset() {
    setResetToken(undefined);
    // Drop the fragment so the spent token does not linger in the URL.
    if (window.location.hash.startsWith("#reset=")) {
      window.history.replaceState(null, "", window.location.pathname);
    }
  }

  // PWA offline view (Phase D step 3): the last successfully loaded
  // dashboard is snapshotted to this device (lib/pwa.ts states the
  // privacy contract); if a load fails before anything live has been
  // shown, the snapshot stands in — clearly labelled with its age.
  const [offlineSavedAt, setOfflineSavedAt] = useState<string | null>(null);
  const liveLoaded = useRef(false);

  const refresh = useCallback(async () => {
    try {
      const [dash, rems] = await Promise.all([api.dashboard(), api.reminders()]);
      setDashboard(dash);
      setReminders(rems);
      setError(null);
      setOfflineSavedAt(null);
      liveLoaded.current = true;
      saveSnapshot(window.localStorage, dash, rems);
    } catch (err) {
      if (!liveLoaded.current) {
        const snap = loadSnapshot(window.localStorage);
        if (snap) {
          setDashboard(snap.dashboard);
          setReminders(snap.reminders);
          setOfflineSavedAt(snap.savedAt);
          setError(null);
          return;
        }
      }
      setError(friendlyError(err, "load"));
    }
  }, []);

  useEffect(() => {
    api
      .bootstrap()
      .then(async (me) => {
        if (me) {
          setUser(me);
          await refresh();
        }
      })
      .finally(() => setLoading(false));
  }, [refresh]);

  async function handleAuthenticated(me: User) {
    setUser(me);
    await refresh();
  }

  async function logout() {
    try {
      await api.logout();
    } catch (err) {
      // api.logout clears the local token in a finally block, so the
      // student is signed out on this device either way.
      setError(friendlyError(err, "logout"));
    }
    // Logging out erases the offline snapshot from this device.
    clearSnapshot(window.localStorage);
    liveLoaded.current = false;
    setOfflineSavedAt(null);
    setUser(null);
    setDashboard(null);
  }

  function handleAccountDeleted() {
    // The account no longer exists server-side (the delete removed
    // the user row and every session with it, and cleared the
    // refresh cookie), so there is nothing to log out from — just
    // clear this device: the in-memory access token and the offline
    // snapshot go with the account.
    tokenStore.clear();
    clearSnapshot(window.localStorage);
    liveLoaded.current = false;
    setOfflineSavedAt(null);
    setUser(null);
    setDashboard(null);
  }

  async function saveDocument(input: DocumentInput) {
    try {
      if (editing === "new") await api.createDocument(input);
      else if (editing) await api.updateDocument(editing.id, input);
    } catch (err) {
      // Keep the form open with the student's entries intact.
      setError(friendlyError(err, "save"));
      return;
    }
    setEditing(null);
    setPresetType(undefined);
    await refresh();
  }

  function startOnboardingAdd(type: DocumentType) {
    setPresetType(type);
    setEditing("new");
  }

  async function deleteDocument(doc: TrackedDocument) {
    if (!window.confirm(`Stop tracking ${doc.label || doc.type}?`)) return;
    try {
      await api.deleteDocument(doc.id);
    } catch (err) {
      setError(friendlyError(err, "delete"));
      return;
    }
    await refresh();
  }

  async function showGuidance(type: DocumentType) {
    try {
      setGuidance(await api.guidance(type));
    } catch (err) {
      setError(friendlyError(err, "guidance"));
    }
  }

  const [reminderBusy, setReminderBusy] = useState(false);

  async function snoozeReminder(r: Reminder) {
    if (!canSnooze(r.status, 7, reminderBusy)) return;
    setReminderBusy(true);
    try {
      await api.snoozeReminder(r.id, 7);
      await refresh();
    } catch (err) {
      setError(friendlyError(err, "reminders"));
    } finally {
      setReminderBusy(false);
    }
  }

  async function acknowledgeReminder(r: Reminder) {
    if (!canAcknowledge(r.status, reminderBusy)) return;
    if (
      !window.confirm(
        `Mark ${r.document_label} as renewed? This stops its open reminders. If you have a new expiry date, edit the date instead so a fresh schedule is built.`,
      )
    )
      return;
    setReminderBusy(true);
    try {
      await api.acknowledgeReminder(r.id, null);
      await refresh();
    } catch (err) {
      setError(friendlyError(err, "reminders"));
    } finally {
      setReminderBusy(false);
    }
  }

  async function toggleOffset(offset: number) {
    if (!user) return;
    const next = user.reminder_offsets.includes(offset)
      ? user.reminder_offsets.filter((o) => o !== offset)
      : [...user.reminder_offsets, offset].sort((a, b) => b - a);
    if (next.length === 0) {
      setError("Keep at least one reminder.");
      return;
    }
    try {
      setUser(await api.updateReminderSettings(next));
      await refresh();
    } catch (err) {
      setError(friendlyError(err, "reminders"));
    }
  }

  if (loading)
    return (
      <>
        <SkipLink />
        <main id="main-content" tabIndex={-1} className="centered">
          <p role="status">Loading StayValid…</p>
        </main>
      </>
    );
  if (trustPage) {
    return (
      <>
        <SkipLink />
        <main id="main-content" tabIndex={-1} className="layout">
          <TrustPage
            pageId={trustPage}
            onBack={() => setTrustPage(null)}
            onNavigate={setTrustPage}
          />
        </main>
      </>
    );
  }
  if (!user) {
    return (
      <>
        <SkipLink />
        <main id="main-content" tabIndex={-1} className="centered">
          {resetToken !== undefined ? (
            <PasswordReset token={resetToken} onDone={closeReset} />
          ) : (
            <AuthForm
              onAuthenticated={handleAuthenticated}
              onShowTrust={setTrustPage}
              onForgotPassword={() => setResetToken(null)}
            />
          )}
        </main>
      </>
    );
  }

  const summary = dashboard?.summary;
  const upcoming = reminders.filter(
    (r) => r.status === "pending" || r.status === "due",
  );

  return (
    <>
      <SkipLink />
      <main id="main-content" tabIndex={-1} className="layout">
      <header className="app-header">
        <div>
          <h1>StayValid</h1>
          <p className="tagline">
            Dates, not documents — {user.display_name || user.email}
          </p>
        </div>
        <div className="header-actions">
          <button
            type="button"
            className="secondary"
            onClick={() =>
              api
                .downloadIcal()
                .catch((e) => setError(friendlyError(e, "export")))
            }
          >
            Export calendar (.ics)
          </button>
          <button type="button" className="secondary" onClick={logout}>
            Log out
          </button>
        </div>
      </header>

      {offlineSavedAt && (
        <p className="privacy-note" role="status">
          {offlineBanner(offlineSavedAt)}
        </p>
      )}

      {error && (
        <p className="error" role="alert">
          {error}{" "}
          <button type="button" className="link" onClick={() => setError(null)}>
            Dismiss
          </button>
        </p>
      )}

      {user && !dashboard && (
        <section className="guidance-panel" aria-label="Could not load">
          <h2>Your dates did not load</h2>
          <p>{loadFailedMessage()}</p>
          <div className="form-actions">
            <button type="button" onClick={() => void refresh()}>
              Try again
            </button>
          </div>
        </section>
      )}

      {summary && (
        <section className="summary-grid" aria-label="Status summary">
          <div className="summary-card status-expired">
            <strong>{summary.expired}</strong> expired
          </div>
          <div className="summary-card status-urgent">
            <strong>{summary.urgent}</strong> urgent (≤30 days)
          </div>
          <div className="summary-card status-expiring_soon">
            <strong>{summary.expiring_soon}</strong> expiring soon (≤90 days)
          </div>
          <div className="summary-card status-valid">
            <strong>{summary.valid}</strong> valid
          </div>
        </section>
      )}

      {dashboard && shouldShowOnboarding(dashboard.documents) && (
        <Onboarding documents={dashboard.documents} onAdd={startOnboardingAdd} />
      )}

      <section>
        <div className="section-heading">
          <h2>Your dates, by urgency</h2>
          {editing === null && (
            <button
              type="button"
              onClick={() => {
                setPresetType(undefined);
                setEditing("new");
              }}
            >
              + Track a document
            </button>
          )}
        </div>
        {editing !== null && (
          <DocumentForm
            key={presetType ?? "default"}
            initial={editing === "new" ? null : editing}
            initialType={presetType}
            onSave={saveDocument}
            onCancel={() => {
              setEditing(null);
              setPresetType(undefined);
            }}
          />
        )}
        {dashboard?.documents.length === 0 && editing === null && (
          <p className="empty">{noDocumentsMessage()}</p>
        )}
        <div className="document-list">
          {dashboard?.documents.map((doc) => (
            <DocumentCard
              key={doc.id}
              doc={doc}
              onEdit={() => setEditing(doc)}
              onDelete={() => deleteDocument(doc)}
              onGuidance={() => showGuidance(doc.type)}
            />
          ))}
        </div>
      </section>

      <AgentChat />

      {guidance && (
        <section className="guidance-panel" aria-label="Renewal guidance">
          <div className="section-heading">
            <h2>{guidance.title} — renewal guidance</h2>
            <button type="button" className="link" onClick={() => setGuidance(null)}>
              Close
            </button>
          </div>
          <p>{guidance.summary}</p>
          <ol>
            {guidance.steps.map((step) => (
              <li key={step}>{step}</li>
            ))}
          </ol>
          <p className="disclaimer">{guidance.disclaimer}</p>
        </section>
      )}

      <section>
        <h2>Reminders</h2>
        <p className="hint">
          Remind me this many days before each expiry:
        </p>
        <div className="offset-grid">
          {ALL_OFFSETS.map((offset) => (
            <label key={offset} className="checkbox">
              <input
                type="checkbox"
                checked={user.reminder_offsets.includes(offset)}
                onChange={() => toggleOffset(offset)}
              />
              {offset === 0 ? "day of" : `${offset}d`}
            </label>
          ))}
        </div>
        {upcoming.length > 0 ? (
          <ul className="reminder-list">
            {upcoming.slice(0, 10).map((r) => (
              <li key={r.id}>
                {r.remind_on} — {r.document_label} (
                {r.offset_days === 0
                  ? "expires that day"
                  : `${r.offset_days} days before expiry`}
                ){r.status === "due" ? " · due now" : ""}{" "}
                <button
                  type="button"
                  className="secondary"
                  disabled={!canSnooze(r.status, 7, reminderBusy)}
                  onClick={() => void snoozeReminder(r)}
                >
                  Snooze 7 days
                </button>{" "}
                <button
                  type="button"
                  className="secondary"
                  disabled={!canAcknowledge(r.status, reminderBusy)}
                  onClick={() => void acknowledgeReminder(r)}
                >
                  I renewed it
                </button>
              </li>
            ))}
          </ul>
        ) : (
          <p className="empty">
            {noRemindersMessage((dashboard?.documents.length ?? 0) > 0)}
          </p>
        )}
      </section>

      <ReminderSettings user={user} onUserChange={setUser} />

      <MfaSettings user={user} onUserChange={setUser} />

      <FeedbackPanel />

      <AccountData onDeleted={handleAccountDeleted} />

      <footer className="app-footer">
        StayValid stores dates, not documents — no passport numbers, SEVIS
        IDs, or photos, ever. Guidance is general information, not legal or
        immigration advice; confirm with your DSO.{" "}
        <button type="button" className="link" onClick={() => setTrustPage("privacy")}>
          Privacy Policy
        </button>
        {" · "}
        <button type="button" className="link" onClick={() => setTrustPage("terms")}>
          Terms of Use
        </button>
        {" · "}
        <button type="button" className="link" onClick={() => setTrustPage("disclaimer")}>
          DSO Disclaimer
        </button>
      </footer>
      </main>
    </>
  );
}
