import { describe, expect, it } from "vitest";
import type { DocumentType } from "./api";
import {
  ONBOARDING_STEPS,
  ONBOARDING_TOTAL,
  completedCount,
  isOnboardingComplete,
  nextStep,
  remainingSteps,
  shouldShowOnboarding,
  stepForType,
  trackedTypes,
} from "./onboarding";

const doc = (type: DocumentType) => ({ type });

describe("onboarding steps", () => {
  it("ships exactly the three starter dates in ROADMAP order", () => {
    expect(ONBOARDING_TOTAL).toBe(3);
    expect(ONBOARDING_STEPS.map((s) => s.type)).toEqual([
      "passport",
      "i20_program_end",
      "travel_signature",
    ]);
  });

  it("every step explains why, where to find the date, and never asks for a number", () => {
    for (const step of ONBOARDING_STEPS) {
      expect(step.why.length).toBeGreaterThan(20);
      expect(step.whereToFind.length).toBeGreaterThan(20);
      expect(step.dateLabel.length).toBeGreaterThan(0);
      const text = `${step.whereToFind} ${step.why}`.toLowerCase();
      // Each step must reinforce dates-not-documents.
      expect(text).toContain("never");
      expect(text).toMatch(/only the dates?/);
    }
  });

  it("travel signature step explains the signature date and OPT window", () => {
    const step = stepForType("travel_signature");
    expect(step?.whereToFind).toContain("page 2");
    expect(step?.whereToFind).toContain("6 on OPT");
    expect(stepForType("passport")?.whereToFind).toContain("photo page");
    expect(stepForType("i20_program_end")?.whereToFind).toContain("page 1");
    expect(stepForType("custom")).toBeNull();
    expect(stepForType("")).toBeNull();
  });
});

describe("onboarding progress", () => {
  it("empty dashboard starts at the passport step", () => {
    expect(nextStep([])?.type).toBe("passport");
    expect(completedCount([])).toBe(0);
    expect(isOnboardingComplete([])).toBe(false);
    expect(shouldShowOnboarding([])).toBe(true);
  });

  it("progress counts only the three starter types", () => {
    const docs = [doc("passport"), doc("ead_card"), doc("custom")];
    expect(completedCount(docs)).toBe(1);
    expect(nextStep(docs)?.type).toBe("i20_program_end");
    expect(remainingSteps(docs).map((s) => s.type)).toEqual([
      "i20_program_end",
      "travel_signature",
    ]);
  });

  it("completes only when all three starter dates are tracked", () => {
    const docs = [
      doc("passport"),
      doc("i20_program_end"),
      doc("travel_signature"),
      doc("passport"),
    ];
    expect(isOnboardingComplete(docs)).toBe(true);
    expect(shouldShowOnboarding(docs)).toBe(false);
    expect(nextStep(docs)).toBeNull();
    expect(completedCount(docs)).toBe(3);
  });

  it("trackedTypes deduplicates repeated types", () => {
    const types = trackedTypes([doc("passport"), doc("passport")]);
    expect(types.size).toBe(1);
    expect(types.has("passport")).toBe(true);
  });
});
