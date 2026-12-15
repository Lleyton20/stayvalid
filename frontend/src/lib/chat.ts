/**
 * Pure chat-panel logic for the StayValid agent (ROADMAP Phase A step 5).
 *
 * Kept separate from the React component so the behavior — starter
 * questions, message handling, guardrail labels, the send guard — is
 * unit-testable without a DOM. Conversation state lives only in the
 * component's memory: nothing here (or anywhere in the frontend)
 * persists chat messages to localStorage, a cookie, or the server.
 * The backend never persists them either.
 */

/** Mirrors the backend's ChatIn limit (routers/agent.py). */
export const MAX_MESSAGE_LENGTH = 1000;

export interface ChatMessage {
  role: "user" | "assistant";
  text: string;
  /** Tool names the backend reported using, e.g. ["days_until_expiry"]. */
  toolsUsed?: string[];
  /** Guardrail that fired, e.g. "document_number_refusal". */
  guardrail?: string | null;
}

import type { AgentChatResponse } from "./api";

export type { AgentChatResponse };

/**
 * Suggested starter questions. Each one maps to a real intent the
 * deterministic planner handles today (checked against
 * backend/app/services/agent_chat.py): a travel-date check, a plain
 * expiry question, the reminder schedule, renewal guidance, and the
 * tracked-dates overview. No starter promises behavior the agent
 * does not have.
 */
export const STARTER_QUESTIONS: readonly string[] = [
  "Will my travel signature still be valid on March 15, 2027?",
  "When does my passport expire?",
  "What reminders do I have coming up?",
  "How do I renew my travel signature?",
  "What dates am I tracking?",
];

/** Human label for a guardrail code, or null when no guardrail fired. */
export function guardrailLabel(guardrail: string | null | undefined): string | null {
  switch (guardrail) {
    case "document_number_refusal":
      return "Document number refused — not stored";
    case "dso_escalation":
      return "Escalated to your DSO";
    default:
      return null;
  }
}

/** A message may be sent when it is non-blank, within the backend's
 * length limit, and no other send is in flight. */
export function canSend(text: string, sending: boolean): boolean {
  const trimmed = text.trim();
  return !sending && trimmed.length > 0 && trimmed.length <= MAX_MESSAGE_LENGTH;
}

/** Append one user message + the assistant's reply, returning a new
 * array (the caller replaces state; the input is never mutated). */
export function appendExchange(
  messages: readonly ChatMessage[],
  userText: string,
  response: AgentChatResponse,
): ChatMessage[] {
  return [
    ...messages,
    { role: "user", text: userText.trim() },
    {
      role: "assistant",
      text: response.reply,
      toolsUsed: response.tools_used,
      guardrail: response.guardrail,
    },
  ];
}
