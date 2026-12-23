/**
 * Pure logic for the dashboard "Your data" panel (Phase C step 5
 * follow-up: account export + deletion move from API-only into the
 * dashboard).
 *
 * Kept separate from the React component so the safety rules — when
 * deletion is even offered, and what must be true before the delete
 * request can fire — are unit-testable without a DOM. Deletion is
 * destructive and irreversible, so the panel mirrors the backend's
 * own guard: the student must re-enter their account password (the
 * backend verifies it; a stolen access token alone cannot erase an
 * account). Nothing here stores the password — it lives only in the
 * component's memory while the confirm form is open and is dropped
 * as soon as the form closes or the request settles.
 */

/** Panel states: idle (export + a delete button) and confirming
 * (the password form is open). There is deliberately no third
 * "deleted" state — a successful delete signs the student out and
 * the dashboard unmounts. */
export type AccountPanelState = "idle" | "confirming";

export function accountPanelState(confirmOpen: boolean): AccountPanelState {
  return confirmOpen ? "confirming" : "idle";
}

/**
 * A delete password is submittable when it is non-empty. The panel
 * never trims or otherwise rewrites it — passwords can legitimately
 * contain leading/trailing spaces, and the backend compares exactly
 * what was typed. (The backend schema accepts 1–128 characters.)
 */
export function isSubmittableDeletePassword(password: string): boolean {
  return password.length >= 1 && password.length <= 128;
}

/** Delete fires only from the confirming state, with a submittable
 * password, and no request already in flight. */
export function canDeleteAccount(
  state: AccountPanelState,
  password: string,
  busy: boolean,
): boolean {
  return state === "confirming" && !busy && isSubmittableDeletePassword(password);
}

/** The export download name — matches the backend's
 * Content-Disposition filename for GET /account/export. */
export const EXPORT_FILENAME = "stayvalid-export.json";
