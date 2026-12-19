import {
  TRUST_LAST_UPDATED,
  getTrustPage,
  type TrustPageId,
} from "../lib/trust";

/**
 * First-class trust pages (ROADMAP Phase C step 4): privacy policy,
 * terms, and the DSO disclaimer, rendered from the pure content in
 * lib/trust.ts. Linked from the sign-in screen (before signup, where
 * the promise matters) and from the dashboard footer.
 */
export default function TrustPage({
  pageId,
  onBack,
  onNavigate,
}: {
  pageId: TrustPageId;
  onBack: () => void;
  onNavigate: (id: TrustPageId) => void;
}) {
  const page = getTrustPage(pageId);
  if (!page) return null;

  const others = (["privacy", "terms", "disclaimer"] as TrustPageId[]).filter(
    (id) => id !== pageId,
  );

  return (
    <article className="trust-page">
      <button type="button" className="link" onClick={onBack}>
        ← Back to StayValid
      </button>
      <h1>{page.title}</h1>
      <p className="tagline">Last updated: {TRUST_LAST_UPDATED}</p>
      <p className="trust-intro">{page.intro}</p>
      {page.sections.map((section) => (
        <section key={section.heading}>
          <h2>{section.heading}</h2>
          {section.paragraphs.map((paragraph) => (
            <p key={paragraph}>{paragraph}</p>
          ))}
          {section.bullets && (
            <ul>
              {section.bullets.map((bullet) => (
                <li key={bullet}>{bullet}</li>
              ))}
            </ul>
          )}
        </section>
      ))}
      <footer className="app-footer">
        See also:{" "}
        {others.map((id, index) => (
          <span key={id}>
            {index > 0 && " · "}
            <button
              type="button"
              className="link"
              onClick={() => onNavigate(id)}
            >
              {getTrustPage(id)?.title}
            </button>
          </span>
        ))}
      </footer>
    </article>
  );
}
