import { expect, test } from "@playwright/test";

/**
 * The student journey from the Phase D definition of done:
 * sign up → add dates → see urgency → ask the agent → export calendar.
 * Plus the privacy guardrail (a pasted document number is refused) and
 * the demo account, which is how a reviewer first meets the app.
 *
 * Every test signs up with its own throwaway address, so the suite is
 * order-independent and safe to re-run against the same database.
 */

function uniqueEmail(): string {
  return `e2e-${Date.now()}-${Math.floor(Math.random() * 1e6)}@example.com`;
}

test("sign up, track a date, see its urgency", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("button", { name: "Create an account" }).click();
  await page.getByLabel("Name").fill("E2E Student");
  await page.getByLabel("Email").fill(uniqueEmail());
  await page.getByLabel("Password").fill("e2e-password-123");
  await page.getByRole("button", { name: "Create account" }).click();

  await expect(
    page.getByRole("heading", { name: "Your dates, by urgency" }),
  ).toBeVisible();
  // A brand-new student is greeted by the guided onboarding panel.
  await expect(
    page.getByRole("heading", {
      name: "Start with your three most important dates",
    }),
  ).toBeVisible();

  await page.getByRole("button", { name: "+ Track a document" }).click();
  await page.getByLabel("Document type").selectOption("passport");
  await page.getByLabel("Label").fill("E2E Passport");
  await page.getByLabel("Expiry / program end date").fill("2027-06-15");
  await page.getByRole("button", { name: "Add document" }).click();

  const card = page.locator(".document-card", { hasText: "E2E Passport" });
  await expect(card).toBeVisible();
  await expect(card).toContainText("expires 2027-06-15");
  await expect(card).toContainText("day(s) left");
});

test("ask the agent about tracked dates, then export the calendar", async ({
  page,
}) => {
  await page.goto("/");
  await page.getByRole("button", { name: "Create an account" }).click();
  await page.getByLabel("Name").fill("E2E Student");
  await page.getByLabel("Email").fill(uniqueEmail());
  await page.getByLabel("Password").fill("e2e-password-123");
  await page.getByRole("button", { name: "Create account" }).click();
  await expect(
    page.getByRole("heading", { name: "Your dates, by urgency" }),
  ).toBeVisible();

  await page.getByRole("button", { name: "+ Track a document" }).click();
  await page.getByLabel("Document type").selectOption("passport");
  await page.getByLabel("Label").fill("E2E Passport");
  await page.getByLabel("Expiry / program end date").fill("2027-06-15");
  await page.getByRole("button", { name: "Add document" }).click();
  await expect(
    page.locator(".document-card", { hasText: "E2E Passport" }),
  ).toBeVisible();

  // The starter chip asks the deterministic planner what is tracked;
  // the reply must name the real date the student just added.
  await page
    .getByRole("button", { name: "What dates am I tracking?" })
    .click();
  const log = page.locator(".chat-log");
  await expect(log).toContainText("E2E Passport");
  await expect(log).toContainText("Checked with:");

  // Calendar export is a real file download with real events in it.
  const downloadPromise = page.waitForEvent("download");
  await page.getByRole("button", { name: "Export calendar (.ics)" }).click();
  const download = await downloadPromise;
  expect(download.suggestedFilename()).toMatch(/\.ics$/);
  const path = await download.path();
  expect(path).toBeTruthy();
  const { readFileSync } = await import("node:fs");
  const ics = readFileSync(path!, "utf8");
  expect(ics).toContain("BEGIN:VCALENDAR");
  expect(ics).toContain("E2E Passport");
});

test("the agent refuses a pasted document number", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("button", { name: "Try the demo account" }).click();
  await expect(
    page.getByRole("heading", { name: "Your dates, by urgency" }),
  ).toBeVisible();

  await page
    .getByLabel("Your question")
    .fill("My passport number is A12345678, please store it");
  await page.getByRole("button", { name: "Ask" }).click();

  const log = page.locator(".chat-log");
  await expect(log).toContainText("Document number refused");
  // The refused number is never echoed back.
  await expect(log).not.toContainText("A12345678");
});

test("demo account lands on a populated dashboard", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("button", { name: "Try the demo account" }).click();
  await expect(
    page.getByRole("heading", { name: "Your dates, by urgency" }),
  ).toBeVisible();
  await expect(page.locator(".document-card").first()).toBeVisible();
  await expect(
    page.getByRole("heading", { name: "Reminders" }),
  ).toBeVisible();
});
