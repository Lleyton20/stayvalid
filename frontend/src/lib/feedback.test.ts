import { describe, expect, it } from "vitest";
import {
  friendlyError,
  loadFailedMessage,
  noDocumentsMessage,
  noRemindersMessage,
} from "./feedback";

describe("friendlyError", () => {
  it("passes a plain backend detail through unchanged", () => {
    expect(friendlyError(new Error("Keep at least one reminder."), "reminders")).toBe(
      "Keep at least one reminder.",
    );
    expect(
      friendlyError(new Error("A document with this label already exists."), "save"),
    ).toBe("A document with this label already exists.");
  });

  it("replaces a network TypeError with the action fallback + next step", () => {
    const message = friendlyError(
      new TypeError("Failed to fetch"),
      "load",
    );
    expect(message).not.toContain("TypeError");
    expect(message).not.toContain("Failed to fetch");
    expect(message).toContain("try again");
  });

  it("replaces a bare status failure and a stringified object", () => {
    expect(friendlyError(new Error("Request failed (500)"), "export")).toBe(
      "The calendar export did not download. Try again in a moment.",
    );
    expect(friendlyError({ weird: true }, "save")).toContain("not saved");
    expect(friendlyError("[object Object]", "delete")).toContain("still tracked");
  });

  it("replaces empty and over-long messages", () => {
    expect(friendlyError(new Error(""), "guidance")).toContain("DSO");
    expect(friendlyError(new Error("x".repeat(500)), "logout")).toContain(
      "signed out on this device",
    );
  });

  it("every fallback names what did not happen", () => {
    for (const action of [
      "load",
      "save",
      "delete",
      "guidance",
      "reminders",
      "export",
      "logout",
    ] as const) {
      const message = friendlyError(new Error("Failed to fetch"), action);
      expect(message.length).toBeGreaterThan(20);
      expect(message).not.toContain("Failed to fetch");
    }
  });
});

describe("empty-state messages", () => {
  it("no-documents points at the add button and repeats the privacy rule", () => {
    const message = noDocumentsMessage();
    expect(message).toContain("Track a document");
    expect(message).toContain("never document numbers");
  });

  it("no-reminders without documents explains reminders are automatic", () => {
    const message = noRemindersMessage(false);
    expect(message).toContain("automatically");
    expect(message).toContain("add one above");
  });

  it("no-reminders with documents points at the offsets", () => {
    const message = noRemindersMessage(true);
    expect(message).toContain("offsets");
    expect(message).not.toContain("add one above");
  });

  it("load-failed reassures that nothing was changed and offers a retry", () => {
    const message = loadFailedMessage();
    expect(message).toContain("Nothing was changed");
    expect(message).toContain("try again");
  });
});
