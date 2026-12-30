export type DocumentType =
  | "passport"
  | "f1_visa"
  | "i20_program_end"
  | "ead_card"
  | "drivers_license"
  | "travel_signature"
  | "custom";

export type DocumentStatus = "valid" | "expiring_soon" | "urgent" | "expired";

export interface User {
  id: number;
  email: string;
  display_name: string;
  reminder_offsets: number[];
  timezone?: string;
  reminder_channel?: "email" | "in_app";
  quiet_start?: string | null;
  quiet_end?: string | null;
  mfa_enabled?: boolean;
}

export interface TrackedDocument {
  id: number;
  type: DocumentType;
  label: string;
  expiry_date: string;
  issue_date: string | null;
  notes: string | null;
  status: DocumentStatus;
  days_remaining: number;
  next_reminder_on: string | null;
}

export interface DocumentInput {
  type: DocumentType;
  label: string;
  expiry_date: string;
  issue_date: string | null;
  notes: string | null;
}

export interface Dashboard {
  summary: Record<DocumentStatus, number>;
  documents: TrackedDocument[];
}

export interface Reminder {
  id: number;
  document_id: number;
  document_label: string;
  offset_days: number;
  remind_on: string;
  status: "pending" | "due" | "sent" | "cancelled" | "acknowledged";
}

/** Result of acknowledging a reminder (Phase B step 4): how many
 * open reminders stopped, and whether a new expiry date rebuilt the
 * document's schedule. */
export interface AcknowledgeResult {
  document_id: number;
  expiry_date: string;
  reminders_stopped: number;
  rescheduled: boolean;
}

export interface AgentChatResponse {
  reply: string;
  tools_used: string[];
  guardrail: string | null;
  disclaimer: string;
}

export interface Guidance {
  type: string;
  title: string;
  summary: string;
  steps: string[];
  disclaimer: string;
}

export const DOCUMENT_LABELS: Record<DocumentType, string> = {
  passport: "Passport",
  f1_visa: "F-1 Visa",
  i20_program_end: "I-20 Program End Date",
  ead_card: "EAD Card",
  drivers_license: "Driver's License / State ID",
  travel_signature: "I-20 Travel Signature",
  custom: "Custom",
};

const BASE = import.meta.env.VITE_API_URL ?? "/api";

/**
 * Session handling: the access token (30 minutes) lives in memory
 * only — never localStorage, where any XSS could steal a long-lived
 * credential. The refresh token is an httpOnly cookie the JS cannot
 * read; on reload or a 401 we silently rotate it via /auth/refresh.
 */
let accessToken: string | null = null;

export const tokenStore = {
  get: () => accessToken,
  set: (token: string) => {
    accessToken = token;
  },
  clear: () => {
    accessToken = null;
  },
};

let refreshInFlight: Promise<boolean> | null = null;

export function refreshSession(): Promise<boolean> {
  refreshInFlight ??= (async () => {
    try {
      const response = await fetch(`${BASE}/auth/refresh`, {
        method: "POST",
        credentials: "include",
        headers: { "X-StayValid-Client": "web" },
      });
      if (!response.ok) return false;
      const body = (await response.json()) as TokenResponse;
      accessToken = body.access_token;
      return true;
    } catch {
      return false;
    } finally {
      refreshInFlight = null;
    }
  })();
  return refreshInFlight;
}

async function request<T>(
  path: string,
  init: RequestInit = {},
  retry = true,
): Promise<T> {
  const token = tokenStore.get();
  const response = await fetch(`${BASE}${path}`, {
    ...init,
    credentials: "include",
    headers: {
      "Content-Type": "application/json",
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
      ...init.headers,
    },
  });
  // Access token expired mid-session: rotate the refresh cookie once
  // and replay the request. Auth endpoints themselves never retry.
  if (response.status === 401 && retry && !path.startsWith("/auth/")) {
    if (await refreshSession()) return request<T>(path, init, false);
  }
  if (!response.ok) {
    let detail = `Request failed (${response.status})`;
    try {
      const body = await response.json();
      if (typeof body.detail === "string") detail = body.detail;
      else if (Array.isArray(body.detail)) {
        detail = body.detail.map((d: { msg: string }) => d.msg).join("; ");
      }
    } catch {
      /* keep default */
    }
    throw new Error(detail);
  }
  if (response.status === 204) return undefined as T;
  return response.json() as Promise<T>;
}

interface TokenResponse {
  access_token: string;
  user: User;
}

/**
 * Login either completes, or — when the account has authenticator
 * MFA on — returns only a single-purpose challenge. No session
 * exists until mfaVerify exchanges challenge + code for one.
 */
export interface LoginResponse {
  access_token: string | null;
  user: User | null;
  mfa_required: boolean;
  challenge_token: string | null;
}

/** Enrolment material from POST /auth/mfa/setup. The secret is shown
 * to the student once, during setup, and is never stored client-side. */
export interface MfaSetup {
  secret: string;
  otpauth_uri: string;
}

export const api = {
  register: (email: string, password: string, displayName: string) =>
    request<TokenResponse>("/auth/register", {
      method: "POST",
      body: JSON.stringify({ email, password, display_name: displayName }),
    }),
  login: (email: string, password: string) =>
    request<LoginResponse>("/auth/login", {
      method: "POST",
      body: JSON.stringify({ email, password }),
    }),
  /** Second step of an MFA login: challenge + 6-digit code. */
  mfaVerify: (challengeToken: string, code: string) =>
    request<TokenResponse>("/auth/mfa/verify", {
      method: "POST",
      body: JSON.stringify({ challenge_token: challengeToken, code }),
    }),
  /** Start dashboard MFA enrolment: issues a secret; MFA stays off
   * until mfaConfirm proves the student holds it. */
  mfaSetup: () => request<MfaSetup>("/auth/mfa/setup", { method: "POST" }),
  /** Confirm enrolment with a valid code (the code is then spent). */
  mfaConfirm: (code: string) =>
    request<void>("/auth/mfa/confirm", {
      method: "POST",
      body: JSON.stringify({ code }),
    }),
  /** Disable MFA; the backend requires a fresh code. */
  mfaDisable: (code: string) =>
    request<void>("/auth/mfa/disable", {
      method: "POST",
      body: JSON.stringify({ code }),
    }),
  demo: () => request<TokenResponse>("/auth/demo", { method: "POST" }),
  /**
   * Password reset (Phase C step 6). The request endpoint answers the
   * same way whether or not the email has an account, so the UI shows
   * one generic "check your email" message either way.
   */
  requestPasswordReset: (email: string) =>
    request<{ detail: string }>("/auth/password-reset/request", {
      method: "POST",
      body: JSON.stringify({ email }),
    }),
  confirmPasswordReset: (token: string, newPassword: string) =>
    request<void>("/auth/password-reset/confirm", {
      method: "POST",
      body: JSON.stringify({ token, new_password: newPassword }),
    }),
  async logout(): Promise<void> {
    try {
      await fetch(`${BASE}/auth/logout`, {
        method: "POST",
        credentials: "include",
        headers: { "X-StayValid-Client": "web" },
      });
    } finally {
      tokenStore.clear();
    }
  },
  /** On app load: restore a session from the refresh cookie, if any. */
  async bootstrap(): Promise<User | null> {
    if (!(await refreshSession())) return null;
    try {
      return await api.me();
    } catch {
      tokenStore.clear();
      return null;
    }
  },
  me: () => request<User>("/auth/me"),
  dashboard: () => request<Dashboard>("/dashboard"),
  createDocument: (input: DocumentInput) =>
    request<TrackedDocument>("/documents", {
      method: "POST",
      body: JSON.stringify(input),
    }),
  updateDocument: (id: number, input: DocumentInput) =>
    request<TrackedDocument>(`/documents/${id}`, {
      method: "PUT",
      body: JSON.stringify(input),
    }),
  deleteDocument: (id: number) =>
    request<void>(`/documents/${id}`, { method: "DELETE" }),
  reminders: () => request<Reminder[]>("/reminders"),
  updateReminderSettings: (offsets: number[]) =>
    request<User>("/settings/reminders", {
      method: "PUT",
      body: JSON.stringify({ offsets }),
    }),
  /** Reminder preferences (Phase B step 4): channel choice + quiet
   * hours. The backend re-validates the pair rules. */
  updateReminderPreferences: (prefs: {
    channel: "email" | "in_app";
    quiet_start: string | null;
    quiet_end: string | null;
  }) =>
    request<User>("/settings/preferences", {
      method: "PUT",
      body: JSON.stringify(prefs),
    }),
  /** Snooze one open reminder 1–30 days from today. */
  snoozeReminder: (id: number, days: number) =>
    request<Reminder>(`/reminders/${id}/snooze`, {
      method: "POST",
      body: JSON.stringify({ days }),
    }),
  /** Acknowledge a reminder's document as renewed; with a new expiry
   * date the backend updates the document and rebuilds its schedule,
   * without one it stops the document's open reminders. */
  acknowledgeReminder: (id: number, newExpiryDate: string | null) =>
    request<AcknowledgeResult>(`/reminders/${id}/acknowledge`, {
      method: "POST",
      body: JSON.stringify({ new_expiry_date: newExpiryDate }),
    }),
  guidance: (type: DocumentType) => request<Guidance>(`/guidance/${type}`),
  /** Pilot feedback (Phase E step 2): submit one item, and list the
   * student's own past feedback (newest first). The backend refuses
   * — without storing or echoing — a message that looks like it
   * contains a document number. */
  submitFeedback: (input: { category: string; message: string }) =>
    request<import("./feedbackForm").FeedbackItem>("/feedback", {
      method: "POST",
      body: JSON.stringify(input),
    }),
  listFeedback: () =>
    request<import("./feedbackForm").FeedbackItem[]>("/feedback"),
  /** Guarded agent chat (Phase A). The backend never persists messages;
   * the panel keeps them in component memory only. */
  agentChat: (message: string) =>
    request<AgentChatResponse>("/agent/chat", {
      method: "POST",
      body: JSON.stringify({ message }),
    }),
  /**
   * Account data export (Phase C step 5): downloads everything
   * StayValid holds about the student as one JSON file. The backend
   * builds the payload without any credential material — no password
   * hash, no session hashes — and there are no document numbers to
   * export by design.
   */
  async exportAccount(): Promise<void> {
    const token = tokenStore.get();
    const response = await fetch(`${BASE}/account/export`, {
      headers: token ? { Authorization: `Bearer ${token}` } : {},
    });
    if (!response.ok) throw new Error("Account export failed.");
    const blob = await response.blob();
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = "stayvalid-export.json";
    link.click();
    URL.revokeObjectURL(url);
  },
  /**
   * Delete the account completely (Phase C step 5). The backend
   * requires the account password — a stolen access token alone
   * cannot erase an account — and a successful delete removes the
   * user row and, by cascade, every date, reminder, and session.
   */
  deleteAccount: (password: string) =>
    request<void>("/account", {
      method: "DELETE",
      body: JSON.stringify({ password }),
    }),
  async downloadIcal(): Promise<void> {
    const token = tokenStore.get();
    const response = await fetch(`${BASE}/export/ical`, {
      headers: token ? { Authorization: `Bearer ${token}` } : {},
    });
    if (!response.ok) throw new Error("Calendar export failed.");
    const blob = await response.blob();
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = "stayvalid.ics";
    link.click();
    URL.revokeObjectURL(url);
  },
};
