import type { ClaimSummary, Status } from "../api";
import { statusLabels } from "../format";

const order: Status[] = [
  "waiting",
  "in_progress",
  "awaiting_signoff",
  "decided",
  "needs_handler",
];

export function Counts({ claims }: Readonly<{ claims: ClaimSummary[] }>) {
  return (
    <section className="counts" aria-label="Claims by state">
      {order.map((status) => (
        <div key={status} className={`panel count ${status}`}>
          <span className="number">
            {claims.filter((c) => c.status === status).length}
          </span>
          <span>{statusLabels[status]}</span>
        </div>
      ))}
    </section>
  );
}
