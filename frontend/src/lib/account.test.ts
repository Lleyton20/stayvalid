import { describe, expect, it } from "vitest";
import {
  EXPORT_FILENAME,
  accountPanelState,
  canDeleteAccount,
  isSubmittableDeletePassword,
} from "./account";

describe("accountPanelState", () => {
  it("is idle until the confirm form opens", () => {
    expect(accountPanelState(false)).toBe("idle");
    expect(accountPanelState(true)).toBe("confirming");
  });
});

describe("isSubmittableDeletePassword", () => {
  it("accepts a normal password", () => {
    expect(isSubmittableDeletePassword("correct horse")).toBe(true);
  });

  it("rejects an empty password", () => {
    expect(isSubmittableDeletePassword("")).toBe(false);
  });

  it("never trims: a spaces-only password is still a password", () => {
    // The backend compares exactly what was typed; the panel must
    // not rewrite the student's password before sending it.
    expect(isSubmittableDeletePassword("   ")).toBe(true);
  });

  it("mirrors the backend schema's 128-character cap", () => {
    expect(isSubmittableDeletePassword("x".repeat(128))).toBe(true);
    expect(isSubmittableDeletePassword("x".repeat(129))).toBe(false);
  });
});

describe("canDeleteAccount", () => {
  it("allows delete only while confirming, with a password, not busy", () => {
    expect(canDeleteAccount("confirming", "pw", false)).toBe(true);
    expect(canDeleteAccount("idle", "pw", false)).toBe(false);
    expect(canDeleteAccount("confirming", "", false)).toBe(false);
    expect(canDeleteAccount("confirming", "pw", true)).toBe(false);
  });
});

describe("EXPORT_FILENAME", () => {
  it("matches the backend's Content-Disposition filename", () => {
    expect(EXPORT_FILENAME).toBe("stayvalid-export.json");
  });
});
