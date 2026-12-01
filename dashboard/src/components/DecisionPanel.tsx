import type { Claim } from "../api";
import { decisionLabels, money } from "../format";

type Props = Readonly<Pick<Claim, "decision" | "payment" | "status">>;

export function DecisionPanel({ decision, payment, status }: Props) {
  if (!decision) {
    return (
      <section className="panel">
        <h2>Decision</h2>
        <p>
          {status === "needs_handler"
            ? "The agent failed twice on this claim, so it is left for a handler. The agent's steps show what went wrong."
            : "The agent has not decided this claim yet."}
        </p>
      </section>
    );
  }
  return (
    <section className="panel decision">
      <h2>Decision: {decisionLabels[decision.decision]}</h2>
      {decision.decision === "approve" && (
        <p>
          Payout <span className="mono">{money(decision.payout)}</span>
        </p>
      )}
      <blockquote>{decision.reason}</blockquote>
      <p>
        Policy section: <strong>{decision.policy_section}</strong>
      </p>
      {payment && (
        <p>
          Paid <span className="mono">{money(payment.amount)}</span>
          {payment.signed_off_by && `, signed off by ${payment.signed_off_by}`}
        </p>
      )}
    </section>
  );
}
