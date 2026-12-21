import type { Dashboard, Reminder } from "./api";

/**
 * PWA support (ROADMAP Phase D step 3): service-worker registration
 * and the offline snapshot of a student's dates.
 *
 * Privacy contract for the snapshot — read before changing it:
 *  - It holds ONLY what the dashboard already shows: tracked dates,
 *    labels, statuses, and reminder rows. No tokens (the access token
 *    never leaves memory; the refresh token is an httpOnly cookie JS
 *    cannot read), no chat messages, no document numbers — those
 *    fields do not exist in the payload by construction.
 *  - It lives in this browser's localStorage, on the student's own
 *    device, so the app can show their dates offline.
 *  - Logging out erases it. The UI always labels snapshot data with
 *    when it was saved, because offline dates can be stale.
 */

export const SNAPSHOT_KEY = "stayvalid.offlineSnapshot.v1";
const SNAPSHOT_VERSION = 1;

export interface OfflineSnapshot {
  version: number;
  savedAt: string;
  dashboard: Dashboard;
  reminders: Reminder[];
}

type StorageLike = Pick<Storage, "getItem" | "setItem" | "removeItem">;

function isSnapshot(value: unknown): value is OfflineSnapshot {
  if (typeof value !== "object" || value === null) return false;
  const snap = value as Record<string, unknown>;
  if (snap.version !== SNAPSHOT_VERSION) return false;
  if (typeof snap.savedAt !== "string") return false;
  const dash = snap.dashboard as Record<string, unknown> | null;
  if (typeof dash !== "object" || dash === null) return false;
  if (!Array.isArray(dash.documents)) return false;
  if (typeof dash.summary !== "object" || dash.summary === null) return false;
  return Array.isArray(snap.reminders);
}

export function saveSnapshot(
  storage: StorageLike,
  dashboard: Dashboard,
  reminders: Reminder[],
  now: Date = new Date(),
): void {
  const snapshot: OfflineSnapshot = {
    version: SNAPSHOT_VERSION,
    savedAt: now.toISOString(),
    dashboard,
    reminders,
  };
  try {
    storage.setItem(SNAPSHOT_KEY, JSON.stringify(snapshot));
  } catch {
    // Storage full or blocked (private mode): offline view is a
    // convenience, never a reason to break the live dashboard.
  }
}

export function loadSnapshot(storage: StorageLike): OfflineSnapshot | null {
  try {
    const raw = storage.getItem(SNAPSHOT_KEY);
    if (!raw) return null;
    const parsed: unknown = JSON.parse(raw);
    return isSnapshot(parsed) ? parsed : null;
  } catch {
    return null;
  }
}

export function clearSnapshot(storage: StorageLike): void {
  try {
    storage.removeItem(SNAPSHOT_KEY);
  } catch {
    /* nothing to clear */
  }
}

export function offlineBanner(savedAt: string): string {
  const when = new Date(savedAt).toLocaleString();
  return (
    `You are offline — showing your dates as saved on ${when}. ` +
    "They may have changed since then; reconnect to refresh."
  );
}

interface ServiceWorkerHost {
  serviceWorker?: { register: (url: string) => Promise<unknown> };
}

/**
 * Register the service worker. Returns false (never throws) when the
 * browser has no service-worker support, so the app works everywhere
 * and installs where it can.
 */
export async function registerServiceWorker(
  host: ServiceWorkerHost,
): Promise<boolean> {
  if (!host.serviceWorker) return false;
  try {
    await host.serviceWorker.register("/sw.js");
    return true;
  } catch {
    return false;
  }
}
