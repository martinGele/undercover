import { api } from "../api";
import { ClaimsTable } from "../components/ClaimsTable";
import { Counts } from "../components/Counts";
import { RunPanel } from "../components/RunPanel";
import { REFRESH_MS, useData } from "../useData";

export function Queue() {
  const { data: claims, error } = useData(api.claims, REFRESH_MS);
  if (error) return <p role="alert">Could not load the queue: {error}</p>;
  if (!claims) return <p>Loading the queue</p>;

  return (
    <>
      <h1>Claims queue</h1>
      <Counts claims={claims} />
      <RunPanel />
      <ClaimsTable claims={claims} />
    </>
  );
}
