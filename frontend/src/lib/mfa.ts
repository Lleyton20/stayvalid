/**
 * Pure logic for the dashboard MFA settings panel (Phase C step 6
 * follow-up: enrolment moves from API-only into the dashboard).
 *
 * Kept separate from the React component so the rules — what counts
 * as a code, how the enrolment secret is shown, when each action is
 * allowed — are unit-testable without a DOM. The enrolment secret
 * lives only in the component's memory while setup is in progress:
 * nothing here persists it to localStorage, a cookie, or anywhere
 * else, and the panel clears it as soon as enrolment is confirmed
 * or cancelled.
 */

/** A TOTP code is exactly six digits (mirrors the backend's
 * MfaCodeIn validator, which rejects anything else with a 422). */
export function isValidTotpCode(code: string): boolean {
  return /^\d{6}$/.test(code.trim());
}

/** Normalise a typed code the way the panel submits it: trimmed. */
export function normaliseTotpCode(code: string): string {
  return code.trim();
}

/**
 * Group a base32 enrolment secret into blocks of four so a student
 * can copy it into an authenticator app by eye without losing their
 * place: "JBSWY3DPEHPK3PXP" → "JBSW Y3DP EHPK 3PXP". The secret is
 * displayed, never transformed — grouping adds spaces only, and
 * `ungroupSecret` removes exactly those spaces.
 */
export function groupSecret(secret: string): string {
  const clean = secret.replace(/\s+/g, "").toUpperCase();
  return clean.replace(/(.{4})/g, "$1 ").trim();
}

export function ungroupSecret(grouped: string): string {
  return grouped.replace(/\s+/g, "").toUpperCase();
}

/** Panel states: off (no MFA), setting up (secret issued, waiting
 * for the confirming code), on (MFA active). */
export type MfaPanelState = "off" | "setup" | "on";

export function panelState(mfaEnabled: boolean, hasPendingSecret: boolean): MfaPanelState {
  if (mfaEnabled) return "on";
  return hasPendingSecret ? "setup" : "off";
}

/** Confirm is allowed only in setup state with a valid code and no
 * request already in flight. */
export function canConfirm(state: MfaPanelState, code: string, busy: boolean): boolean {
  return state === "setup" && !busy && isValidTotpCode(code);
}

/** Disable is allowed only when MFA is on, with a fresh valid code
 * (the backend requires one, so a hijacked session alone cannot
 * strip the second factor) and no request in flight. */
export function canDisable(state: MfaPanelState, code: string, busy: boolean): boolean {
  return state === "on" && !busy && isValidTotpCode(code);
}
