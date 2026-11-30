// Small coloured labels ("chips"): one for a claim's state, one for the decision,
// and one for a to-do item's status. The colour comes from the CSS class, such as
// `status-decided`, which is defined in styles.css using the brand colours.

import type { DecisionKind, Status, TodoStatus } from "../api";
import { decisionLabels, statusLabels, todoLabels } from "../format";

export function StatusChip({ status }: Readonly<{ status: Status }>) {
  return (
    <span className={`chip status-${status}`}>{statusLabels[status]}</span>
  );
}

export function DecisionChip({
  decision,
}: Readonly<{ decision: DecisionKind }>) {
  return (
    <span className={`chip decision-${decision}`}>
      {decisionLabels[decision]}
    </span>
  );
}

export function TodoChip({ status }: Readonly<{ status: TodoStatus }>) {
  return <span className={`chip todo-${status}`}>{todoLabels[status]}</span>;
}
