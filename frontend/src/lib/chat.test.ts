import { describe, expect, it } from "vitest";
import {
  MAX_MESSAGE_LENGTH,
  STARTER_QUESTIONS,
  appendExchange,
  canSend,
  guardrailLabel,
  type AgentChatResponse,
  type ChatMessage,
} from "./chat";

const reply: AgentChatResponse = {
  reply: "Your passport expires 2028-05-01 — 500 days from today (status: valid).",
  tools_used: ["days_until_expiry"],
  guardrail: null,
  disclaimer: "General information only — confirm with your DSO.",
};

describe("STARTER_QUESTIONS", () => {
  it("offers questions for each intent the planner handles", () => {
    expect(STARTER_QUESTIONS.length).toBeGreaterThanOrEqual(4);
    const joined = STARTER_QUESTIONS.join(" ").toLowerCase();
    // travel-date check, expiry question, reminders, renewal guidance, overview
    expect(joined).toContain("travel signature");
    expect(joined).toContain("passport");
    expect(joined).toContain("reminders");
    expect(joined).toContain("renew");
    expect(joined).toContain("tracking");
  });

  it("never asks the student for a document number", () => {
    for (const question of STARTER_QUESTIONS) {
      expect(question.toLowerCase()).not.toMatch(/number|sevis|ssn/);
    }
  });

  it("keeps every starter within the backend message limit", () => {
    for (const question of STARTER_QUESTIONS) {
      expect(canSend(question, false)).toBe(true);
    }
  });
});

describe("canSend", () => {
  it("rejects blank and whitespace-only input", () => {
    expect(canSend("", false)).toBe(false);
    expect(canSend("   ", false)).toBe(false);
  });

  it("rejects input while a send is in flight", () => {
    expect(canSend("When does my passport expire?", true)).toBe(false);
  });

  it("enforces the backend's 1000-character limit", () => {
    expect(canSend("x".repeat(MAX_MESSAGE_LENGTH), false)).toBe(true);
    expect(canSend("x".repeat(MAX_MESSAGE_LENGTH + 1), false)).toBe(false);
  });
});

describe("guardrailLabel", () => {
  it("labels both guardrails in plain English", () => {
    expect(guardrailLabel("document_number_refusal")).toContain("refused");
    expect(guardrailLabel("dso_escalation")).toContain("DSO");
  });

  it("returns null when no guardrail fired", () => {
    expect(guardrailLabel(null)).toBeNull();
    expect(guardrailLabel(undefined)).toBeNull();
    expect(guardrailLabel("something_else")).toBeNull();
  });
});

describe("appendExchange", () => {
  it("appends the user message (trimmed) and the assistant reply", () => {
    const before: ChatMessage[] = [];
    const after = appendExchange(before, "  When does my passport expire? ", reply);
    expect(after).toHaveLength(2);
    expect(after[0]).toEqual({ role: "user", text: "When does my passport expire?" });
    expect(after[1].role).toBe("assistant");
    expect(after[1].text).toBe(reply.reply);
    expect(after[1].toolsUsed).toEqual(["days_until_expiry"]);
    expect(after[1].guardrail).toBeNull();
  });

  it("does not mutate the previous messages", () => {
    const before: ChatMessage[] = [{ role: "user", text: "hi" }];
    const after = appendExchange(before, "next question", reply);
    expect(before).toHaveLength(1);
    expect(after).toHaveLength(3);
  });

  it("carries a fired guardrail through to the message", () => {
    const refused: AgentChatResponse = {
      ...reply,
      tools_used: [],
      guardrail: "document_number_refusal",
    };
    const after = appendExchange([], "here is my number", refused);
    expect(after[1].guardrail).toBe("document_number_refusal");
    expect(guardrailLabel(after[1].guardrail)).not.toBeNull();
  });
});
