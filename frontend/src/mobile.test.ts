import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { describe, expect, it } from "vitest";

/**
 * Mobile-first regression suite (ROADMAP Phase D step 2).
 *
 * jsdom has no layout engine, so — like the source-level half of the
 * accessibility suite — these tests assert the stylesheet and HTML
 * shell carry the guarantees a phone depends on: 16px form controls
 * (no iOS focus auto-zoom), safe-area padding for notched phones,
 * a 2-column status grid and full-width action buttons under 640px,
 * and nothing that can force horizontal scrolling. A real-device /
 * real-browser pass is still outstanding and is named as such in
 * the README rather than claimed here.
 */

const css = readFileSync(resolve(process.cwd(), "src/styles.css"), "utf8");
const html = readFileSync(resolve(process.cwd(), "index.html"), "utf8");

describe("mobile-first shell and stylesheet guarantees", () => {
  it("viewport opts into safe-area insets", () => {
    expect(html).toContain("viewport-fit=cover");
    expect(css).toContain("env(safe-area-inset-bottom)");
    expect(css).toContain("env(safe-area-inset-left)");
  });

  it("form controls are 16px so iOS does not auto-zoom on focus", () => {
    expect(css).toContain("input, select, textarea { font-size: 1rem; }");
  });

  it("status counts collapse to a 2-column grid on phones", () => {
    expect(css).toContain(
      ".summary-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }",
    );
  });

  it("action buttons stretch full-width on phones", () => {
    expect(css).toContain(".header-actions button, .form-actions button { flex: 1 1 auto; }");
  });

  it("chat bubbles widen on phones", () => {
    expect(css).toContain(".chat-message { max-width: 96%; }");
  });

  it("nothing forces horizontal scrolling", () => {
    expect(css).toContain("img { max-width: 100%; }");
    expect(css).toContain("overflow-wrap: break-word;");
    expect(css).toContain("min-width: 0;");
  });

  it("panels use compact padding on phones", () => {
    expect(css).toContain(".onboarding-panel, .trust-page { padding: 1.1rem; }");
  });
});
