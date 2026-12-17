# WhatsApp channel — design doc (Phase B step 5)

**Status:** interface built and tested (`backend/app/services/whatsapp.py`);
live sending is **not** enabled. This doc is the plan and the honest
list of blockers. Nothing here promises a launch date: WhatsApp
business messaging has account-verification and template-approval
steps that Meta controls and can reject.

## Why WhatsApp at all

StayValid's students already live in WhatsApp — it is the default
messaging app for most international students, including Grambling's
African Students Association community. An email reminder protects a
student only if they open email; a WhatsApp reminder lands where they
actually look. That is the whole case. It does not override the
privacy promise: a phone number is sensitive personal data, so this
channel is opt-in only, stored only with explicit consent, and
deleted with the account (Phase C deletion flow must cover it).

## Provider decision: Meta WhatsApp Cloud API vs Twilio

| | Meta Cloud API (direct) | Twilio (aggregator) |
|---|---|---|
| What it is | Meta's own hosted API; StayValid POSTs to the Graph API | Twilio wraps the same WhatsApp network behind its own API/SDK |
| Cost shape | Meta conversation pricing only | Meta pricing **plus** Twilio's per-message markup |
| Setup | Meta developer account, business verification, a registered WhatsApp Business number, template approval in Meta's console | Twilio account + a WhatsApp sender; templates still approved by Meta, managed in Twilio's console |
| Code | Plain HTTPS + JSON (what `whatsapp.py` already speaks) | Twilio SDK or its REST API |
| Lock-in | None beyond Meta itself | An extra vendor between StayValid and Meta |
| Support/debugging | Meta docs + community | Twilio support and delivery tooling are genuinely better |

**Decision: Meta Cloud API direct.** At pilot scale (~20 students,
a handful of reminders each per month) the traffic is tiny, so
Twilio's markup buys support StayValid does not yet need, while the
direct API keeps one less vendor holding student phone numbers.
Revisit if delivery debugging ever becomes a real time sink.
`WhatsAppNotifier` takes an injectable transport, so switching the
wire later does not touch call sites.

## The rules that shape the design

1. **24-hour customer service window.** Free-form text is allowed
   only within 24 hours of the student's last message to the
   StayValid number. A reminder is business-initiated, so it almost
   never qualifies.
2. **Proactive messages must be pre-approved templates.** Every
   reminder is sent as a template message (`send_template`) whose
   text Meta reviewed in advance; only the `{{1}}`, `{{2}}`, …
   placeholders vary per send. Templates are classified by Meta
   (utility vs marketing); expiry reminders are utility.
3. **Opt-in is mandatory.** Meta requires the business to have the
   user's explicit opt-in before messaging them, independent of
   StayValid's own consent ethics — both point the same way.
4. **Dates, not documents — still.** Template parameters carry a
   document *label* and an *expiry date* only ("Your Passport
   expires on 2027-03-01"). Never a document number, never a photo,
   same as every other StayValid surface.

## The one template StayValid needs first

```text
Name:     stayvalid_expiry_reminder   (category: utility, language: en_US)
Body:     StayValid reminder: your {{1}} expires on {{2}}.
          Open StayValid for renewal guidance, and confirm next
          steps with your DSO.
Example:  {{1}} = "Passport", {{2}} = "2027-03-01"
```

One template covers every document type, because the label and date
are parameters. More templates (e.g. an urgent-tone variant inside
14 days) wait until the pilot shows they are needed.

## Opt-in flow (to build, after account approval)

1. Settings gains a WhatsApp section: phone number field + an
   unchecked-by-default consent checkbox whose text says exactly
   what will be sent, how often, and that STOP ends it.
2. Saving stores the number **only** when consent is checked;
   unchecking deletes the number, not just a flag.
3. `whatsapp` becomes a third `reminder_channel` value; the
   scheduler routes those students' due reminders to
   `WhatsAppNotifier.send_template` instead of email, with the same
   outbox rule — marked `sent` only after the provider accepts.
4. An inbound STOP/opt-out webhook (Meta sends these as messages)
   flips the channel back to `in_app` and deletes the number.
5. Account deletion (Phase C) deletes the number with everything else.

Until that flow exists, WhatsApp is deliberately **not** a selectable
channel: collecting numbers before consent infrastructure exists
would break the dates-not-documents promise in spirit.

## Cost at pilot scale (structure, not a quote)

Meta charges per **conversation** (a 24-hour window), priced by the
recipient's country and the conversation category; utility
conversations started from an approved template are the cheapest
tier, and the first 1,000 conversations per month have historically
been free — **verify the current numbers in Meta's pricing page
before budgeting**, because Meta revises them. At pilot scale
(~20 students × a few reminders a month, most reminders to one
student landing inside a single 24-hour conversation window) the
expected cost is at or near zero either way; the real costs are the
setup time and keeping a payment method on the Meta account once
past any free tier. No figure in this doc is a quote.

## Account steps only the project owner can complete

These need Lleyton's own identity/business verification — an agent
cannot and should not do them:

1. Create a Meta developer account and a WhatsApp Business app.
2. Register a phone number as the WhatsApp Business number (a number
   that is not already a personal WhatsApp account is easiest).
3. Complete business verification if Meta asks for it.
4. Create and submit the `stayvalid_expiry_reminder` template for
   approval (usually fast, can be rejected for wording).
5. Generate a permanent access token (system user) and put
   `STAYVALID_WHATSAPP_PHONE_NUMBER_ID` +
   `STAYVALID_WHATSAPP_ACCESS_TOKEN` in the deployment environment.
6. Manually send one template message to his own phone and confirm
   it arrives — the live-send verification, same standard as the
   email path's pending live check.

## What is built today vs what is not

| Built + tested | Not built |
|---|---|
| `WhatsAppNotifier` with real Cloud API template/text payloads | Opt-in UI, consent storage, phone column |
| Injectable transport (default: HTTPS POST to Graph API, token in header only) | `whatsapp` as a `reminder_channel`; scheduler routing |
| Retry with exponential backoff; errors never mark anything sent | Inbound webhook (STOP handling, delivery receipts) |
| Phone/template validation before any send | A live send (blocked on the account steps above) |
| Config factory that fails fast when credentials are missing | Delivery-status tracking beyond accepted/failed |
