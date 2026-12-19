import { describe, expect, it } from "vitest";
import {
  TRUST_LAST_UPDATED,
  TRUST_PAGE_IDS,
  TRUST_PAGES,
  getTrustPage,
} from "./trust";

describe("trust pages", () => {
  it("ships exactly the privacy, terms, and disclaimer pages", () => {
    expect(TRUST_PAGE_IDS).toEqual(["privacy", "terms", "disclaimer"]);
    expect(TRUST_PAGES).toHaveLength(3);
  });

  it("looks pages up by id and refuses unknown ids", () => {
    expect(getTrustPage("privacy")?.title).toBe("Privacy Policy");
    expect(getTrustPage("terms")?.title).toBe("Terms of Use");
    expect(getTrustPage("disclaimer")?.title).toBe("DSO Disclaimer");
    expect(getTrustPage("cookies")).toBeNull();
    expect(getTrustPage("")).toBeNull();
  });

  it("every page has an intro, sections, and a last-updated date", () => {
    expect(TRUST_LAST_UPDATED.length).toBeGreaterThan(0);
    for (const page of TRUST_PAGES) {
      expect(page.intro.length).toBeGreaterThan(20);
      expect(page.sections.length).toBeGreaterThanOrEqual(3);
      for (const section of page.sections) {
        expect(section.heading.length).toBeGreaterThan(0);
        expect(section.paragraphs.length).toBeGreaterThanOrEqual(1);
      }
    }
  });

  it("privacy page states the dates-not-documents promise and the never-collected list", () => {
    const text = JSON.stringify(getTrustPage("privacy"));
    expect(text).toContain("dates, not documents");
    expect(text).toContain("Passport numbers");
    expect(text).toContain("SEVIS");
    expect(text).toContain("never stored");
    // WhatsApp must not be described as a live channel.
    expect(text).toContain("not a live reminder channel");
  });

  it("privacy page names export and deletion as available today", () => {
    const text = JSON.stringify(getTrustPage("privacy"));
    expect(text).toContain("export");
    expect(text).toContain("delete your account completely");
  });

  it("every page carries the DSO / not-immigration-advice boundary", () => {
    for (const page of TRUST_PAGES) {
      const text = JSON.stringify(page);
      expect(text).toMatch(/DSO|Designated School Official/);
    }
    const terms = JSON.stringify(getTrustPage("terms"));
    expect(terms).toContain("not legal or immigration advice");
    const disclaimer = JSON.stringify(getTrustPage("disclaimer"));
    expect(disclaimer).toContain("not legal or immigration advice");
    expect(disclaimer).toContain("your DSO is right");
  });

  it("no page promises perfect security or guaranteed delivery", () => {
    const text = JSON.stringify(TRUST_PAGES).toLowerCase();
    expect(text).not.toContain("100% secure");
    expect(text).not.toContain("guaranteed delivery");
    expect(text).toContain("no system can promise perfect security");
  });
});
