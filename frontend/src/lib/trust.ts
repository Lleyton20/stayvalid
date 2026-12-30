/**
 * Trust pages content for StayValid (ROADMAP Phase C step 4).
 *
 * Kept as pure data separate from the React component so the content —
 * and the promises it makes — is unit-testable without a DOM. Every
 * statement here must match what the code actually does today:
 * dates-not-documents is enforced in the backend schema, account
 * export/deletion exist at API level (Phase C step 5), chat messages
 * are never persisted, and WhatsApp is not a live channel. If a
 * feature changes, this file changes in the same commit — a privacy
 * page that describes a different product is worse than none.
 */

export type TrustPageId = "privacy" | "terms" | "disclaimer";

export interface TrustSection {
  heading: string;
  paragraphs: readonly string[];
  bullets?: readonly string[];
}

export interface TrustPage {
  id: TrustPageId;
  title: string;
  intro: string;
  sections: readonly TrustSection[];
}

/** Shown on every trust page; bump when the content changes. */
export const TRUST_LAST_UPDATED = "December 21, 2026";

export const TRUST_PAGES: readonly TrustPage[] = [
  {
    id: "privacy",
    title: "Privacy Policy",
    intro:
      "StayValid's promise is simple: dates, not documents. This page " +
      "says in plain English exactly what StayValid stores, what it " +
      "never stores, and how you can take your data and leave. For " +
      "what StayValid may and may not advise on, see the DSO Disclaimer.",
    sections: [
      {
        heading: "What StayValid never collects",
        paragraphs: [
          "These fields do not exist in StayValid's database, and the " +
            "API rejects them if a client tries to send them:",
        ],
        bullets: [
          "Passport numbers, SEVIS IDs, visa or EAD numbers, or any other document number",
          "Photos or scans of your documents",
          "Your chat questions to the assistant — messages are never stored on the server or in your browser's storage",
          "A phone number for WhatsApp — WhatsApp is not a live reminder channel, and no number is collected for it",
        ],
      },
      {
        heading: "What StayValid stores, and why",
        paragraphs: [
          "StayValid stores only what it needs to track your dates and " +
            "remind you about them:",
        ],
        bullets: [
          "Your email address and display name, so you can sign in and be greeted",
          "Your password as an Argon2 hash — never the password itself",
          "For each tracked document: its type, an optional label, its expiry date, an optional issue date, and any note you write",
          "Your reminder settings: how many days ahead to remind you, your timezone, your channel choice (email or in-app only), and any quiet hours you set",
          "Your reminder history: which reminders were scheduled, sent, snoozed, or acknowledged",
          "Feedback you choose to send from the app: its category and the message you wrote — it is part of your account export and is deleted with your account",
          "Session records that hold only a hash of your refresh token, so a stolen database copy cannot be used to sign in as you",
          "On your own device only: if you use the installed (PWA) version, a copy of your tracked dates and reminders is kept in your browser's local storage so you can see them offline — it is labelled with when it was saved, erased when you log out, and never includes tokens or chat messages",
        ],
      },
      {
        heading: "How your information is used",
        paragraphs: [
          "Your dates are used to compute statuses and reminder times, " +
            "to answer your questions in the assistant, and — if your " +
            "channel choice is email — to send you reminder emails " +
            "through the configured mail server. StayValid does not " +
            "sell your information, does not use it for advertising, " +
            "and does not share it with third parties except the mail " +
            "server that delivers your reminders.",
          "Notes you write are free text: please do not put document " +
            "numbers in them. StayValid rejects notes that look like " +
            "long document numbers, and the assistant refuses document " +
            "numbers too — but the safest habit is to keep numbers on " +
            "the physical document, where they belong.",
        ],
      },
      {
        heading: "Cookies",
        paragraphs: [
          "StayValid uses one cookie: an httpOnly refresh cookie that " +
            "keeps you signed in. It cannot be read by page scripts. " +
            "There are no advertising or tracking cookies.",
        ],
      },
      {
        heading: "Your data, your choice: export and deletion",
        paragraphs: [
          "You can download everything StayValid holds about you as " +
            "one JSON file (account settings, every tracked date, " +
            "every reminder) — credential material such as password " +
            "and session hashes is deliberately left out of the export. " +
            "You can also delete your account completely; deletion " +
            "asks for your password again, then removes your account, " +
            "documents, reminders, and sessions together. Both are " +
            "available today through the API; dashboard buttons arrive " +
            "with the Phase D polish pass.",
        ],
      },
      {
        heading: "Security, honestly",
        paragraphs: [
          "Passwords are hashed with Argon2, sign-in is rate-limited, " +
            "and refresh tokens rotate on every use. No system can " +
            "promise perfect security, and StayValid does not: the " +
            "strongest protection here is that the most sensitive data — " +
            "your document numbers — was never collected in the first " +
            "place, so it cannot leak.",
        ],
      },
    ],
  },
  {
    id: "terms",
    title: "Terms of Use",
    intro:
      "The short version: StayValid tracks dates and sends reminders. " +
      "It is a helper, not an authority — your DSO and your documents " +
      "are the authority.",
    sections: [
      {
        heading: "What StayValid is",
        paragraphs: [
          "StayValid is a date-tracking and reminder tool for " +
            "international students. You enter expiry dates from your " +
            "own documents; StayValid sorts them by urgency, schedules " +
            "reminders, and offers general renewal guidance.",
        ],
      },
      {
        heading: "What StayValid is not",
        paragraphs: [
          "StayValid is not legal or immigration advice, and it is not " +
            "affiliated with your school, the U.S. government, or any " +
            "immigration agency. Guidance in the app is general " +
            "information about where renewal usually happens and what " +
            "to ask — it is never a ruling on your case. Always confirm " +
            "your situation with your school's Designated School " +
            "Official (DSO) or an immigration attorney.",
        ],
      },
      {
        heading: "Your responsibilities",
        paragraphs: ["By using StayValid you agree to:"],
        bullets: [
          "Enter dates accurately, from your own documents — a reminder is only as good as the date behind it",
          "Keep checking your official documents and school communications; a missed or failed reminder does not change any real deadline",
          "Never enter passport, SEVIS, visa, EAD, or other document numbers anywhere in StayValid, including notes",
          "Keep your password private and use an account only for your own dates",
        ],
      },
      {
        heading: "Availability and limits",
        paragraphs: [
          "StayValid is provided as-is, without a guarantee that " +
            "reminders will always be delivered or that the service " +
            "will always be available. Email can fail, servers can go " +
            "down, and dates can be typed wrong. StayValid is a backup " +
            "for your own attention — not a replacement for it, and " +
            "not a guarantee of any immigration outcome.",
        ],
      },
      {
        heading: "Leaving",
        paragraphs: [
          "You may stop using StayValid at any time. You can export " +
            "your data and delete your account completely, as described " +
            "in the Privacy Policy; deletion removes your documents, " +
            "reminders, and sessions with your account.",
        ],
      },
    ],
  },
  {
    id: "disclaimer",
    title: "DSO Disclaimer",
    intro:
      "StayValid gives general information and date reminders only. " +
      "It does not give legal or immigration advice.",
    sections: [
      {
        heading: "General information, not advice about your case",
        paragraphs: [
          "Rules for F-1 students depend on your school, your program, " +
            "your history, and rules that change. StayValid's guidance " +
            "describes where renewal generally happens and what " +
            "questions to ask; it cannot know your full situation and " +
            "must never be treated as a decision about it.",
        ],
      },
      {
        heading: "Talk to your DSO about anything high-stakes",
        paragraphs: [
          "Some topics are too important for an app. StayValid's " +
            "assistant will not answer them — it points you to your " +
            "DSO instead. They include:",
        ],
        bullets: [
          "Falling out of status or reinstatement",
          "A status violation or denied entry",
          "Whether any employment is authorized for you",
          "Anything where a wrong answer could cost you your status",
        ],
      },
      {
        heading: "The one rule that matters",
        paragraphs: [
          "General information only — not legal or immigration advice. " +
            "Confirm your specific situation with your school's DSO " +
            "(Designated School Official) or an immigration attorney. " +
            "If anything in StayValid seems to disagree with your DSO, " +
            "your DSO is right.",
        ],
      },
    ],
  },
];

export const TRUST_PAGE_IDS: readonly TrustPageId[] = TRUST_PAGES.map(
  (page) => page.id,
);

/** Look up a trust page by id, or null for an unknown id. */
export function getTrustPage(id: string): TrustPage | null {
  return TRUST_PAGES.find((page) => page.id === id) ?? null;
}
