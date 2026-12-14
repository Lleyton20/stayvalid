import {
  DOCUMENT_LABELS,
  type DocumentStatus,
  type TrackedDocument,
} from "../lib/api";

const STATUS_TEXT: Record<DocumentStatus, string> = {
  valid: "Valid",
  expiring_soon: "Expiring soon",
  urgent: "Urgent",
  expired: "Expired",
};

function daysText(doc: TrackedDocument): string {
  if (doc.days_remaining < 0)
    return `expired ${Math.abs(doc.days_remaining)} day(s) ago`;
  if (doc.days_remaining === 0) return "expires today";
  return `${doc.days_remaining} day(s) left`;
}

export default function DocumentCard({
  doc,
  onEdit,
  onDelete,
  onGuidance,
}: {
  doc: TrackedDocument;
  onEdit: () => void;
  onDelete: () => void;
  onGuidance: () => void;
}) {
  return (
    <article className={`document-card status-${doc.status}`}>
      <div className="document-main">
        <h3>{doc.label || DOCUMENT_LABELS[doc.type]}</h3>
        <p className="document-meta">
          {DOCUMENT_LABELS[doc.type]} · expires {doc.expiry_date} ·{" "}
          {daysText(doc)}
          {doc.next_reminder_on && <> · next reminder {doc.next_reminder_on}</>}
        </p>
        {doc.notes && <p className="document-notes">{doc.notes}</p>}
      </div>
      <span className={`badge badge-${doc.status}`}>
        {STATUS_TEXT[doc.status]}
      </span>
      <div className="document-actions">
        <button type="button" className="link" onClick={onGuidance}>
          Renewal guidance
        </button>
        <button type="button" className="link" onClick={onEdit}>
          Edit
        </button>
        <button type="button" className="link danger" onClick={onDelete}>
          Delete
        </button>
      </div>
    </article>
  );
}
