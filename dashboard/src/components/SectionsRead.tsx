// The "What the agent read" box: which sections of the policy wording and the
// claims manual the agent looked up for this claim. The backend records these.

import type { SectionRead } from "../api";
import { label } from "../format";

export function SectionsRead({
  sections,
}: Readonly<{ sections: SectionRead[] }>) {
  return (
    <section className="panel" aria-labelledby="read-title">
      <h2 id="read-title">What the agent read</h2>
      {sections.length === 0 ? (
        <p className="muted">
          Nothing yet. The sections of the policy wording and the claims manual
          that the agent looks up appear here.
        </p>
      ) : (
        <ul className="read-list">
          {sections.map((section) => (
            <li key={`${section.document}-${String(section.number)}`}>
              {label(section.document)} section {section.number},{" "}
              {section.title}
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
