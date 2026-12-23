import { describe, expect, it } from "vitest";
import {
  canConfirm,
  canDisable,
  groupSecret,
  isValidTotpCode,
  normaliseTotpCode,
  panelState,
  ungroupSecret,
} from "./mfa";

describe("isValidTotpCode", () => {
  it("accepts exactly six digits", () => {
    expect(isValidTotpCode("123456")).toBe(true);
    expect(isValidTotpCode(" 123456 ")).toBe(true);
  });

  it("rejects anything else", () => {
    for (const bad of ["", "12345", "1234567", "12 3456", "abcdef", "12345a"]) {
      expect(isValidTotpCode(bad)).toBe(false);
    }
  });
});

describe("normaliseTotpCode", () => {
  it("trims surrounding whitespace only", () => {
    expect(normaliseTotpCode(" 012345 ")).toBe("012345");
  });
});

describe("groupSecret / ungroupSecret", () => {
  it("groups a base32 secret in fours for copying by eye", () => {
    expect(groupSecret("JBSWY3DPEHPK3PXP")).toBe("JBSW Y3DP EHPK 3PXP");
  });

  it("round-trips: ungrouping restores the exact secret", () => {
    const secret = "JBSWY3DPEHPK3PXPA";
    expect(ungroupSecret(groupSecret(secret))).toBe(secret);
  });

  it("handles a secret whose length is not a multiple of four", () => {
    expect(groupSecret("ABCDE")).toBe("ABCD E");
    expect(ungroupSecret(groupSecret("ABCDE"))).toBe("ABCDE");
  });
});

describe("panelState", () => {
  it("is on whenever MFA is enabled, whatever setup holds", () => {
    expect(panelState(true, false)).toBe("on");
    expect(panelState(true, true)).toBe("on");
  });

  it("is setup only while a secret is pending and MFA is off", () => {
    expect(panelState(false, true)).toBe("setup");
    expect(panelState(false, false)).toBe("off");
  });
});

describe("canConfirm / canDisable", () => {
  it("confirm needs setup state, a valid code, and no request in flight", () => {
    expect(canConfirm("setup", "123456", false)).toBe(true);
    expect(canConfirm("off", "123456", false)).toBe(false);
    expect(canConfirm("on", "123456", false)).toBe(false);
    expect(canConfirm("setup", "123", false)).toBe(false);
    expect(canConfirm("setup", "123456", true)).toBe(false);
  });

  it("disable needs on state, a valid code, and no request in flight", () => {
    expect(canDisable("on", "123456", false)).toBe(true);
    expect(canDisable("setup", "123456", false)).toBe(false);
    expect(canDisable("off", "123456", false)).toBe(false);
    expect(canDisable("on", "abcdef", false)).toBe(false);
    expect(canDisable("on", "123456", true)).toBe(false);
  });
});
