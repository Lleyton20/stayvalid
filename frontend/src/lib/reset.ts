/**
 * Password-reset link handling (Phase C step 6).
 *
 * The reset email links to `/#reset=<token>`: the token rides in the
 * URL fragment, which browsers never send to a server, so it stays out
 * of server/proxy logs. These helpers are pure so the parsing rules
 * are unit-tested without a DOM.
 */

/** Extract the reset token from a location hash, or null. */
export function resetTokenFromHash(hash: string): string | null {
  if (!hash.startsWith("#")) return null;
  const params = new URLSearchParams(hash.slice(1));
  const token = params.get("reset");
  if (!token) return null;
  return isPlausibleResetToken(token) ? token : null;
}

/**
 * Shape check only — the backend is the authority on whether a token
 * is real, unused, and unexpired. This just keeps obvious junk (a
 * stray `#reset=` or a truncated paste) from opening the form.
 */
export function isPlausibleResetToken(token: string): boolean {
  return token.length >= 20 && token.length <= 200 && !/\s/.test(token);
}

/** The hash the app should show once a reset link has been consumed. */
export const CLEAN_HASH = "";
