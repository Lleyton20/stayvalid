import { describe, expect, it } from "vitest";
import { isPlausibleResetToken, resetTokenFromHash } from "./reset";

const TOKEN = "a".repeat(43);

describe("resetTokenFromHash", () => {
  it("extracts the token from a reset fragment", () => {
    expect(resetTokenFromHash(`#reset=${TOKEN}`)).toBe(TOKEN);
  });

  it("returns null for an empty or unrelated hash", () => {
    expect(resetTokenFromHash("")).toBeNull();
    expect(resetTokenFromHash("#")).toBeNull();
    expect(resetTokenFromHash("#section")).toBeNull();
    expect(resetTokenFromHash("reset=" + TOKEN)).toBeNull();
  });

  it("returns null for a truncated or blank token", () => {
    expect(resetTokenFromHash("#reset=")).toBeNull();
    expect(resetTokenFromHash("#reset=short")).toBeNull();
  });
});

describe("isPlausibleResetToken", () => {
  it("accepts a token of realistic length without whitespace", () => {
    expect(isPlausibleResetToken(TOKEN)).toBe(true);
  });

  it("rejects whitespace and absurd lengths", () => {
    expect(isPlausibleResetToken("has spaces in it........")).toBe(false);
    expect(isPlausibleResetToken("x".repeat(201))).toBe(false);
    expect(isPlausibleResetToken("x".repeat(19))).toBe(false);
  });
});
