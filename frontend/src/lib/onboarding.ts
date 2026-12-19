/**
 * Guided onboarding for StayValid (ROADMAP Phase D step 1).
 *
 * Pure data + logic, separate from the React component so the flow —
 * which three dates matter first, where to find each one on the
 * document itself, and what counts as done — is unit-testable
 * without a DOM.
 *
 * Privacy rule holds here too: every step tells the student where
 * to READ a date on their own document. No step ever asks for a
 * document number, and each step says so explicitly.
 */
import type { DocumentType } from "./api";

export interface OnboardingStep {
  type: DocumentType;
  title: string;
  /** Why this date matters, in one plain sentence. */
  why: string;
  /** Where on the physical document to find the date to enter. */
  whereToFind: string;
  /** The date field's label in the form for this step. */
  dateLabel: string;
}

/**
 * The three dates a new F-1 student should track first, in the
 * order the ROADMAP names them: passport, I-20 program end, and
 * travel signature. Order is intentional — passport and program
 * end are fixed dates printed on the documents; the travel
 * signature is the one students most often discover too late.
 */
export const ONBOARDING_STEPS: readonly OnboardingStep[] = [
  {
    type: "passport",
    title: "Passport expiry",
    why: "If your passport expires, renewing it takes weeks to months — StayValid reminds you while there is still time.",
    whereToFind:
      "Open your passport to the photo page. Enter the expiry date printed there — only the date, never the passport number.",
    dateLabel: "Passport expiry date",
  },
  {
    type: "i20_program_end",
    title: "I-20 program end date",
    why: "This is the date your program is expected to end. If you need more time, an extension must be requested before it passes.",
    whereToFind:
      "Look on page 1 of your I-20, in the program box. Enter the program end date printed there — only the date, never your SEVIS number.",
    dateLabel: "I-20 program end date",
  },
  {
    type: "travel_signature",
    title: "Travel signature",
    why: "Without a valid travel signature you may not be able to re-enter the US after a trip — and it expires sooner than most students expect.",
    whereToFind:
      "Look on page 2 of your I-20, in the travel endorsement box. Enter the signature date as the issue date and StayValid will suggest the expiry (12 months later, 6 on OPT) — only the dates, never any number.",
    dateLabel: "Travel signature expiry date",
  },
];

export const ONBOARDING_TOTAL = ONBOARDING_STEPS.length;

/** Types already tracked, as a set for step checks. */
export function trackedTypes(
  documents: readonly { type: DocumentType }[],
): ReadonlySet<DocumentType> {
  return new Set(documents.map((d) => d.type));
}

/** Steps the student has not added yet, in onboarding order. */
export function remainingSteps(
  documents: readonly { type: DocumentType }[],
): OnboardingStep[] {
  const have = trackedTypes(documents);
  return ONBOARDING_STEPS.filter((s) => !have.has(s.type));
}

/** The next step to show, or null when onboarding is complete. */
export function nextStep(
  documents: readonly { type: DocumentType }[],
): OnboardingStep | null {
  return remainingSteps(documents)[0] ?? null;
}

/** How many of the three starter dates are tracked (0–3). */
export function completedCount(
  documents: readonly { type: DocumentType }[],
): number {
  return ONBOARDING_TOTAL - remainingSteps(documents).length;
}

/** True once all three starter dates are tracked. */
export function isOnboardingComplete(
  documents: readonly { type: DocumentType }[],
): boolean {
  return remainingSteps(documents).length === 0;
}

/**
 * Show the onboarding panel while any starter date is missing.
 * A student who already tracks other dates still sees it — the
 * panel is about these three dates specifically, not about
 * having an empty dashboard.
 */
export function shouldShowOnboarding(
  documents: readonly { type: DocumentType }[],
): boolean {
  return !isOnboardingComplete(documents);
}

/** Look up a step by document type, or null if it is not a starter step. */
export function stepForType(type: string): OnboardingStep | null {
  return ONBOARDING_STEPS.find((s) => s.type === type) ?? null;
}
