import { useCallback, useState } from "react";
import { api } from "../api";
import { ClaimDetails } from "../components/ClaimDetails";
import { DecisionPanel } from "../components/DecisionPanel";
import { PolicyPanel } from "../components/PolicyPanel";
import { SignOff } from "../components/SignOff";
import { StatusBadge } from "../components/StatusBadge";
import { Steps } from "../components/Steps";
import { claimType } from "../format";
import { REFRESH_MS, useData } from "../useData";

export function ClaimPage({ claimId }: Readonly<{ claimId: string }>) {
  const loadClaim = useCallback(() => api.claim(claimId), [claimId]);
  const loadPolicy = useCallback(() => api.policy(claimId), [claimId]);
  const loadSteps = useCallback(() => api.steps(claimId), [claimId]);
  const [decided, setDecided] = useState(false);
  const {
    data: claim,
    error,
    reload,
  } = useData(loadClaim, decided ? null : REFRESH_MS);
  const { data: steps } = useData(loadSteps, REFRESH_MS);
  const { data: policy } = useData(loadPolicy);

  if (!decided && claim?.status === "decided") setDecided(true);

  if (error)
    return (
      <p role="alert">
        Could not load {claimId}: {error}
      </p>
    );
  if (!claim) return <p>Loading {claimId}</p>;

  return (
    <>
      <p>
        <a href="#/">Back to the queue</a>
      </p>
      <header className="claim-header">
        <h1>
          <span className="mono">{claim.claim_id}</span> {claim.summary}
        </h1>
        <StatusBadge status={claim.status} />
      </header>
      <p className="note">
        {claim.customer_name}, {claimType(claim.claim_type)}
      </p>
      <div className="columns">
        <div>
          {claim.status === "awaiting_signoff" && (
            <SignOff
              claimId={claimId}
              payout={claim.decision?.payout ?? 0}
              onSignedOff={reload}
            />
          )}
          <DecisionPanel
            decision={claim.decision}
            payment={claim.payment}
            status={claim.status}
          />
          <ClaimDetails claim={claim} />
        </div>
        <div>
          {policy && <PolicyPanel policy={policy} />}
          {steps && <Steps steps={steps} />}
        </div>
      </div>
    </>
  );
}
