import type { ClaimSummary } from "../api";
import { claimType, money } from "../format";
import { StatusBadge } from "./StatusBadge";

export function ClaimsTable({ claims }: Readonly<{ claims: ClaimSummary[] }>) {
  return (
    <section className="panel">
      <table>
        <thead>
          <tr>
            <th>Claim</th>
            <th>Customer</th>
            <th>Type</th>
            <th>Summary</th>
            <th className="amount">Claimed</th>
            <th className="amount">Payout</th>
            <th>State</th>
          </tr>
        </thead>
        <tbody>
          {claims.map((claim) => (
            <tr key={claim.claim_id}>
              <td>
                <a className="mono" href={`#/claims/${claim.claim_id}`}>
                  {claim.claim_id}
                </a>
              </td>
              <td>{claim.customer_name}</td>
              <td>{claimType(claim.claim_type)}</td>
              <td>{claim.summary}</td>
              <td className="amount mono">{money(claim.amount_claimed)}</td>
              <td className="amount mono">
                {claim.payout === null ? "" : money(claim.payout)}
              </td>
              <td>
                <StatusBadge status={claim.status} />
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </section>
  );
}
