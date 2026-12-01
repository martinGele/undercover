import type { Claim } from "../api";
import { claimType, money } from "../format";

export function ClaimDetails({ claim }: Readonly<{ claim: Claim }>) {
  return (
    <>
      <section className="panel">
        <h2>The customer's story</h2>
        <p className="story">{claim.story}</p>
        <dl>
          <dt>Incident</dt>
          <dd>
            {claim.incident_date}, {claim.incident_location}
          </dd>
          <dt>Submitted</dt>
          <dd>{claim.submitted_on}</dd>
        </dl>
      </section>
      <section className="panel">
        <h2>Items claimed</h2>
        <table>
          <tbody>
            {claim.items.map((item) => (
              <tr key={item.description}>
                <td>{item.description}</td>
                <td>{claimType(item.category)}</td>
                <td className="amount mono">{money(item.amount)}</td>
              </tr>
            ))}
            <tr className="total">
              <td colSpan={2}>Total claimed</td>
              <td className="amount mono">{money(claim.amount_claimed)}</td>
            </tr>
          </tbody>
        </table>
      </section>
      <section className="panel">
        <h2>Documents</h2>
        {claim.documents.map((doc) => (
          <article key={doc.name} className="document">
            <h3>{doc.name}</h3>
            <p>{doc.content}</p>
          </article>
        ))}
      </section>
    </>
  );
}
