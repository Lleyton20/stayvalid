// @vitest-environment jsdom
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { cleanup, fireEvent, render } from "@testing-library/react";
import axe from "axe-core";
import { afterEach, describe, expect, it, vi } from "vitest";
import AgentChat from "./components/AgentChat";
import AuthForm from "./components/AuthForm";
import DocumentCard from "./components/DocumentCard";
import DocumentForm from "./components/DocumentForm";
import MfaSettings from "./components/MfaSettings";
import AccountData from "./components/AccountData";
import ReminderSettings from "./components/ReminderSettings";
import Onboarding from "./components/Onboarding";
import PasswordReset from "./components/PasswordReset";
import TrustPage from "./components/TrustPage";
import FeedbackPanel from "./components/FeedbackPanel";
import type { TrackedDocument } from "./lib/api";

/**
 * Accessibility regression suite (ROADMAP Phase D step 4).
 *
 * Every rendered surface is run through axe-core and must have zero
 * violations, and the stylesheet/app shell are checked for the parts
 * axe cannot see in jsdom (no layout engine): the skip link, visible
 * focus, 44px touch targets, and reduced-motion support. jsdom cannot
 * compute colour contrast either, so axe's contrast rule is excluded
 * here and contrast stays a manual-review item — named honestly in
 * the README rather than claimed as automated.
 */

const doc: TrackedDocument = {
  id: 1,
  type: "passport",
  label: "Passport",
  expiry_date: "2028-05-01",
  issue_date: null,
  notes: null,
  status: "valid",
  days_remaining: 500,
  next_reminder_on: "2027-11-01",
};

async function expectNoAxeViolations(container: HTMLElement) {
  const results = await axe.run(container, {
    rules: { "color-contrast": { enabled: false } },
  });
  expect(
    results.violations.map((v) => `${v.id}: ${v.nodes.length} node(s)`),
  ).toEqual([]);
}

afterEach(() => cleanup());

describe("axe over the real components", () => {
  it("sign-in form has no violations", async () => {
    const { container } = render(
      <AuthForm
        onAuthenticated={vi.fn()}
        onShowTrust={vi.fn()}
        onForgotPassword={vi.fn()}
      />,
    );
    await expectNoAxeViolations(container);
  });

  it("password reset request form has no violations", async () => {
    const { container } = render(
      <PasswordReset token={null} onDone={vi.fn()} />,
    );
    await expectNoAxeViolations(container);
  });

  it("password reset confirm form has no violations", async () => {
    const { container } = render(
      <PasswordReset token={"a".repeat(43)} onDone={vi.fn()} />,
    );
    await expectNoAxeViolations(container);
  });

  it("agent chat panel has no violations", async () => {
    const { container } = render(<AgentChat />);
    await expectNoAxeViolations(container);
  });

  it("document card has no violations", async () => {
    const { container } = render(
      <DocumentCard
        doc={doc}
        onEdit={vi.fn()}
        onDelete={vi.fn()}
        onGuidance={vi.fn()}
      />,
    );
    await expectNoAxeViolations(container);
  });

  it("document form has no violations", async () => {
    const { container } = render(
      <DocumentForm initial={null} onSave={vi.fn()} onCancel={vi.fn()} />,
    );
    await expectNoAxeViolations(container);
  });

  it("pilot feedback panel has no violations", async () => {
    const { container } = render(<FeedbackPanel />);
    await expectNoAxeViolations(container);
  });

  it("onboarding panel has no violations", async () => {
    const { container } = render(
      <Onboarding documents={[]} onAdd={vi.fn()} />,
    );
    await expectNoAxeViolations(container);
  });

  it("MFA settings panel (off state) has no violations", async () => {
    const { container } = render(
      <MfaSettings
        user={{
          id: 1,
          email: "student@example.com",
          display_name: "Student",
          reminder_offsets: [30],
          mfa_enabled: false,
        }}
        onUserChange={vi.fn()}
      />,
    );
    await expectNoAxeViolations(container);
  });

  it("MFA settings panel (on state) has no violations", async () => {
    const { container } = render(
      <MfaSettings
        user={{
          id: 1,
          email: "student@example.com",
          display_name: "Student",
          reminder_offsets: [30],
          mfa_enabled: true,
        }}
        onUserChange={vi.fn()}
      />,
    );
    await expectNoAxeViolations(container);
  });

  it("reminder preferences panel has no violations", async () => {
    const { container } = render(
      <ReminderSettings
        user={{
          id: 1,
          email: "student@example.com",
          display_name: "Student",
          reminder_offsets: [30],
          reminder_channel: "email",
          quiet_start: "22:00",
          quiet_end: "07:00",
        }}
        onUserChange={vi.fn()}
      />,
    );
    await expectNoAxeViolations(container);
  });

  it("account data panel (idle state) has no violations", async () => {
    const { container } = render(<AccountData onDeleted={vi.fn()} />);
    await expectNoAxeViolations(container);
  });

  it("account data panel (delete-confirm state) has no violations", async () => {
    const { container, getByRole } = render(
      <AccountData onDeleted={vi.fn()} />,
    );
    fireEvent.click(getByRole("button", { name: "Delete my account…" }));
    await expectNoAxeViolations(container);
  });

  it("trust page has no violations", async () => {
    const { container } = render(
      <TrustPage pageId="privacy" onBack={vi.fn()} onNavigate={vi.fn()} />,
    );
    await expectNoAxeViolations(container);
  });
});

describe("app shell and stylesheet guarantees axe cannot check in jsdom", () => {
  const appSource = readFileSync(resolve(process.cwd(), "src/App.tsx"), "utf8");
  const css = readFileSync(resolve(process.cwd(), "src/styles.css"), "utf8");

  it("every top-level view offers a skip link to #main-content", () => {
    expect(appSource).toContain('href="#main-content"');
    expect(appSource.match(/<SkipLink \/>/g)?.length).toBe(4);
    expect(appSource.match(/<main id="main-content"/g)?.length).toBe(4);
  });

  it("loading state is announced and errors interrupt as alerts", () => {
    expect(appSource).toContain('role="status"');
    expect(appSource).toContain('className="error" role="alert"');
  });

  it("keyboard focus is visible", () => {
    expect(css).toContain(":focus-visible");
    expect(css).toContain("outline: 3px solid");
  });

  it("touch targets are at least 44px", () => {
    expect(css).toContain("button { min-height: 44px; }");
    expect(css).toContain("button.starter-chip { min-height: 44px; }");
    expect(css).toContain(".checkbox { min-height: 44px; }");
  });

  it("reduced motion is respected", () => {
    expect(css).toContain("prefers-reduced-motion: reduce");
  });

  it("skip link is hidden until focused", () => {
    expect(css).toContain(".skip-link");
    expect(css).toContain(".skip-link:focus-visible { top: 0; }");
  });
});
