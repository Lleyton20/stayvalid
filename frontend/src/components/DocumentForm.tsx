import { useState } from "react";
import {
  DOCUMENT_LABELS,
  type DocumentInput,
  type DocumentType,
  type TrackedDocument,
} from "../lib/api";

function addMonths(isoDate: string, months: number): string {
  const [year, month, day] = isoDate.split("-").map(Number);
  const target = new Date(Date.UTC(year, month - 1 + months, 1));
  const lastDay = new Date(
    Date.UTC(target.getUTCFullYear(), target.getUTCMonth() + 1, 0),
  ).getUTCDate();
  target.setUTCDate(Math.min(day, lastDay));
  return target.toISOString().slice(0, 10);
}

export default function DocumentForm({
  initial,
  initialType,
  onSave,
  onCancel,
}: {
  initial: TrackedDocument | null;
  initialType?: DocumentType;
  onSave: (input: DocumentInput) => Promise<void>;
  onCancel: () => void;
}) {
  const [type, setType] = useState<DocumentType>(
    initial?.type ?? initialType ?? "passport",
  );
  const [label, setLabel] = useState(initial?.label ?? "");
  const [expiryDate, setExpiryDate] = useState(initial?.expiry_date ?? "");
  const [issueDate, setIssueDate] = useState(initial?.issue_date ?? "");
  const [notes, setNotes] = useState(initial?.notes ?? "");
  const [onOpt, setOnOpt] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const suggestedExpiry =
    type === "travel_signature" && issueDate
      ? addMonths(issueDate, onOpt ? 6 : 12)
      : null;

  async function submit(event: React.FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await onSave({
        type,
        label: label.trim() || DOCUMENT_LABELS[type],
        expiry_date: expiryDate,
        issue_date: issueDate || null,
        notes: notes.trim() || null,
      });
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not save.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <form className="document-form" onSubmit={submit}>
      <h2>{initial ? "Edit document" : "Track a document"}</h2>
      <label>
        Document type
        <select value={type} onChange={(e) => setType(e.target.value as DocumentType)}>
          {Object.entries(DOCUMENT_LABELS).map(([value, text]) => (
            <option key={value} value={value}>
              {text}
            </option>
          ))}
        </select>
      </label>
      <label>
        Label
        <input
          value={label}
          onChange={(e) => setLabel(e.target.value)}
          placeholder={DOCUMENT_LABELS[type]}
          maxLength={120}
        />
      </label>
      <div className="date-row">
        <label>
          Issue / signature date (optional)
          <input
            type="date"
            value={issueDate}
            onChange={(e) => setIssueDate(e.target.value)}
          />
        </label>
        <label>
          Expiry / program end date
          <input
            type="date"
            required
            value={expiryDate}
            onChange={(e) => setExpiryDate(e.target.value)}
          />
        </label>
      </div>
      {type === "travel_signature" && (
        <label className="checkbox">
          <input
            type="checkbox"
            checked={onOpt}
            onChange={(e) => setOnOpt(e.target.checked)}
          />
          I am on post-completion OPT (signature valid 6 months instead of 12)
        </label>
      )}
      {suggestedExpiry && suggestedExpiry !== expiryDate && (
        <p className="hint">
          Travel signatures signed {issueDate} generally expire{" "}
          <strong>{suggestedExpiry}</strong>.{" "}
          <button
            type="button"
            className="link"
            onClick={() => setExpiryDate(suggestedExpiry)}
          >
            Use this date
          </button>
        </p>
      )}
      <label>
        Notes (optional)
        <textarea
          value={notes}
          onChange={(e) => setNotes(e.target.value)}
          maxLength={500}
          rows={3}
          placeholder="Where to renew, who to ask…"
        />
      </label>
      <p className="privacy-note">
        Dates, not documents: never enter passport numbers, SEVIS IDs, or any
        document number here. StayValid does not store them.
      </p>
      {error && <p className="error" role="alert">{error}</p>}
      <div className="form-actions">
        <button type="submit" disabled={busy}>
          {initial ? "Save changes" : "Add document"}
        </button>
        <button type="button" className="secondary" onClick={onCancel}>
          Cancel
        </button>
      </div>
    </form>
  );
}
