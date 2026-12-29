import { describe, expect, it } from "vitest";
import {
  canAcknowledge,
  canAcknowledgeWithRenewal,
  canSavePreferences,
  canSnooze,
  isOpenReminder,
  isValidHHMM,
  isValidRenewalDate,
  isValidSnoozeDays,
  preferencesError,
  preferencesPayload,
  preferencesSummary,
} from "./reminders";

describe("isValidHHMM", () => {
  it("accepts 24-hour HH:MM and rejects the rest", () => {
    for (const ok of ["00:00", "07:30", "22:00", "23:59"]) {
      expect(isValidHHMM(ok)).toBe(true);
    }
    for (const bad of ["", "7:00", "24:00", "22:60", "10pm", "22-00"]) {
      expect(isValidHHMM(bad)).toBe(false);
    }
  });
});

describe("preferencesError", () => {
  it("accepts email/in_app with no quiet hours or a full pair", () => {
    expect(preferencesError("email", "", "")).toBeNull();
    expect(preferencesError("in_app", "", "")).toBeNull();
    expect(preferencesError("email", "22:00", "07:00")).toBeNull();
  });

  it("rejects an unknown channel", () => {
    expect(preferencesError("sms", "", "")).not.toBeNull();
  });

  it("rejects a half-set quiet-hours pair, as the backend does", () => {
    expect(preferencesError("email", "22:00", "")).not.toBeNull();
    expect(preferencesError("email", "", "07:00")).not.toBeNull();
  });

  it("rejects malformed times and a zero-length window", () => {
    expect(preferencesError("email", "10pm", "07:00")).not.toBeNull();
    expect(preferencesError("email", "22:00", "22:00")).not.toBeNull();
  });
});

describe("preferencesPayload", () => {
  it("maps empty quiet fields to null and trims set values", () => {
    expect(preferencesPayload("email", "", "")).toEqual({
      channel: "email",
      quiet_start: null,
      quiet_end: null,
    });
    expect(preferencesPayload("in_app", " 22:00 ", "07:00")).toEqual({
      channel: "in_app",
      quiet_start: "22:00",
      quiet_end: "07:00",
    });
  });
});

describe("canSavePreferences", () => {
  it("needs a valid form and no request in flight", () => {
    expect(canSavePreferences("email", "22:00", "07:00", false)).toBe(true);
    expect(canSavePreferences("email", "22:00", "", false)).toBe(false);
    expect(canSavePreferences("email", "", "", true)).toBe(false);
  });
});

describe("preferencesSummary", () => {
  it("names the channel and the quiet window in plain English", () => {
    expect(
      preferencesSummary({ channel: "email", quiet_start: null, quiet_end: null }),
    ).toContain("by email");
    expect(
      preferencesSummary({
        channel: "in_app",
        quiet_start: "22:00",
        quiet_end: "07:00",
      }),
    ).toContain("22:00–07:00");
    expect(
      preferencesSummary({
        channel: "in_app",
        quiet_start: null,
        quiet_end: null,
      }),
    ).toContain("No quiet hours");
  });
});

describe("snooze rules", () => {
  it("accepts whole days 1-30 only", () => {
    for (const ok of [1, 7, 30]) expect(isValidSnoozeDays(ok)).toBe(true);
    for (const bad of [0, 31, -1, 1.5, Number.NaN]) {
      expect(isValidSnoozeDays(bad)).toBe(false);
    }
  });

  it("only open reminders can be snoozed, and not while busy", () => {
    expect(isOpenReminder("pending")).toBe(true);
    expect(isOpenReminder("due")).toBe(true);
    expect(isOpenReminder("sent")).toBe(false);
    expect(isOpenReminder("acknowledged")).toBe(false);
    expect(canSnooze("due", 7, false)).toBe(true);
    expect(canSnooze("sent", 7, false)).toBe(false);
    expect(canSnooze("due", 0, false)).toBe(false);
    expect(canSnooze("due", 7, true)).toBe(false);
  });
});

describe("acknowledge rules", () => {
  it("only open reminders can be acknowledged, and not while busy", () => {
    expect(canAcknowledge("pending", false)).toBe(true);
    expect(canAcknowledge("sent", false)).toBe(false);
    expect(canAcknowledge("pending", true)).toBe(false);
  });

  it("a renewal date must be a real future YYYY-MM-DD date", () => {
    const today = "2026-12-29";
    expect(isValidRenewalDate("2027-06-01", today)).toBe(true);
    expect(isValidRenewalDate("2026-12-29", today)).toBe(false);
    expect(isValidRenewalDate("2026-12-28", today)).toBe(false);
    expect(isValidRenewalDate("2027-02-30", today)).toBe(false);
    expect(isValidRenewalDate("June 1 2027", today)).toBe(false);
    expect(isValidRenewalDate("", today)).toBe(false);
  });

  it("renewal acknowledge needs an open reminder and a valid date", () => {
    expect(
      canAcknowledgeWithRenewal("due", "2027-06-01", "2026-12-29", false),
    ).toBe(true);
    expect(
      canAcknowledgeWithRenewal("due", "2026-01-01", "2026-12-29", false),
    ).toBe(false);
    expect(
      canAcknowledgeWithRenewal("sent", "2027-06-01", "2026-12-29", false),
    ).toBe(false);
  });
});
