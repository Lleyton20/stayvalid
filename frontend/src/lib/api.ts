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
  status: "pending" | "due" | "sent" | "cancelled";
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
const TOKEN_KEY = "stayvalid_token";

export const tokenStore = {
  get: () => localStorage.getItem(TOKEN_KEY),
  set: (token: string) => localStorage.setItem(TOKEN_KEY, token),
  clear: () => localStorage.removeItem(TOKEN_KEY),
};

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const token = tokenStore.get();
  const response = await fetch(`${BASE}${path}`, {
    ...init,
    headers: {
      "Content-Type": "application/json",
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
      ...init.headers,
    },
  });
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

export const api = {
  register: (email: string, password: string, displayName: string) =>
    request<TokenResponse>("/auth/register", {
      method: "POST",
      body: JSON.stringify({ email, password, display_name: displayName }),
    }),
  login: (email: string, password: string) =>
    request<TokenResponse>("/auth/login", {
      method: "POST",
      body: JSON.stringify({ email, password }),
    }),
  demo: () => request<TokenResponse>("/auth/demo", { method: "POST" }),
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
  guidance: (type: DocumentType) => request<Guidance>(`/guidance/${type}`),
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
