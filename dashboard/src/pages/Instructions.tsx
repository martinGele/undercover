import { api } from "../api";
import { useData } from "../useData";

export function Instructions() {
  const { data, error } = useData(api.instructions);
  if (error)
    return <p role="alert">Could not load the instructions: {error}</p>;
  if (!data) return <p>Loading the instructions</p>;

  return (
    <>
      <h1>Agent instructions</h1>
      <p className="note">
        Read only. These are the instructions the agent works from: one set for
        running the queue, and one for the agent that works each claim.
      </p>
      <section className="panel" aria-label="Running the queue">
        <h2>Running the queue</h2>
        <pre className="instructions">{data.queue}</pre>
      </section>
      <section className="panel" aria-label="Working a claim">
        <h2>Working a claim</h2>
        <pre className="instructions">{data.claim}</pre>
      </section>
    </>
  );
}
