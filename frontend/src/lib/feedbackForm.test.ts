import { describe, expect, it } from "vitest";
import {
  FEEDBACK_CATEGORIES,
  canSubmitFeedback,
  categoryLabel,
  feedbackError,
  feedbackPayload,
  isFeedbackCategory,
} from "./feedbackForm";

describe("pilot feedback form rules", () => {
  it("offers the four backend categories in order", () => {
    expect(FEEDBACK_CATEGORIES.map((c) => c.value)).toEqual([
      "confused",
      "bug",
      "idea",
      "other",
    ]);
    expect(isFeedbackCategory("bug")).toBe(true);
    expect(isFeedbackCategory("rant")).toBe(false);
  });

  it("rejects unknown categories and too-short or blank messages", () => {
    expect(feedbackError("rant", "A long enough message.")).toMatch(/Choose/);
    expect(feedbackError("bug", "hi")).toMatch(/few words/);
    expect(feedbackError("bug", "     ")).toMatch(/few words/);
  });

  it("rejects messages over the backend's 1000-character limit", () => {
    expect(feedbackError("idea", "x".repeat(1001))).toMatch(/1000/);
    expect(feedbackError("idea", "x".repeat(1000))).toBeNull();
  });

  it("accepts a normal message mentioning a date", () => {
    expect(
      feedbackError("confused", "My passport expires on 2027-03-01 and I am unsure."),
    ).toBeNull();
  });

  it("cannot submit while busy, and the payload trims the message", () => {
    expect(canSubmitFeedback("bug", "It broke on save.", false)).toBe(true);
    expect(canSubmitFeedback("bug", "It broke on save.", true)).toBe(false);
    expect(feedbackPayload("bug", "  It broke on save.  ")).toEqual({
      category: "bug",
      message: "It broke on save.",
    });
  });

  it("labels categories for the student's own feedback list", () => {
    expect(categoryLabel("confused")).toBe("Something confused me");
    expect(categoryLabel("unknown")).toBe("Something else");
  });
});
