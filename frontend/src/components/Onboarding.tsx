import {
  ONBOARDING_STEPS,
  completedCount,
  trackedTypes,
} from "../lib/onboarding";
import type { DocumentType, TrackedDocument } from "../lib/api";

/**
 * Guided first-run panel (ROADMAP Phase D step 1).
 *
 * Shows the three starter dates, which ones are already tracked,
 * and where to find each missing date on the document itself.
 * Adding a date reuses the normal document form — this panel
 * never collects a date (or a number) itself.
 */
export default function Onboarding({
  documents,
  onAdd,
}: {
  documents: readonly TrackedDocument[];
  onAdd: (type: DocumentType) => void;
}) {
  const done = completedCount(documents);
  const have = trackedTypes(documents);
  return (
    <section className="onboarding-panel" aria-label="Getting started">
      <div className="section-heading">
        <h2>Start with your three most important dates</h2>
        <span className="badge">
          {done} of {ONBOARDING_STEPS.length} added
        </span>
      </div>
      <p className="hint">
        Add these first and StayValid can warn you while there is still
        time to act. For each one, look at the document itself and enter
        only the date — never a document number.
      </p>
      <ol className="onboarding-list">
        {ONBOARDING_STEPS.map((step) => {
          const isDone = have.has(step.type);
          return (
            <li key={step.type} className="onboarding-step">
              <div>
                <h3>
                  {isDone ? "✓ " : ""}
                  {step.title}
                </h3>
                <p className="document-meta">{step.why}</p>
                {!isDone && <p className="document-meta">{step.whereToFind}</p>}
              </div>
              {isDone ? (
                <span className="badge badge-valid">Tracked</span>
              ) : (
                <button type="button" onClick={() => onAdd(step.type)}>
                  Add this date
                </button>
              )}
            </li>
          );
        })}
      </ol>
      <p className="disclaimer">
        Guidance here is general information, not immigration advice —
        if a date on your document is unclear, ask your DSO.
      </p>
    </section>
  );
}
