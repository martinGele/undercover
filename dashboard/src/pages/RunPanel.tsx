import type { Run } from "../api";
import { api } from "../api";
import { todoLabels } from "../format";
import { REFRESH_MS, useData } from "../useData";

function stamp(timestamp: string): string {
  return timestamp.slice(0, 16);
}

function RunDetails({ run }: Readonly<{ run: Run }>) {
  return (
    <>
      <p className="note">
        Run {run.run_id}, capped at {run.cap} claims. Started{" "}
        <span className="mono">{stamp(run.started_at)}</span>
        {run.finished_at ? (
          <>
            , finished <span className="mono">{stamp(run.finished_at)}</span>.
          </>
        ) : (
          ", still working."
        )}
      </p>
      {run.todos.length === 0 ? (
        <p className="note">The agent is planning its work.</p>
      ) : (
        <ol className="todos">
          {run.todos.map((todo) => (
            <li key={todo.text}>
              <span className={`badge ${todo.status}`}>
                {todoLabels[todo.status]}
              </span>{" "}
              {todo.text}
            </li>
          ))}
        </ol>
      )}
      {run.summary && (
        <>
          <h3>Summary for the handlers</h3>
          <p className="summary">{run.summary}</p>
        </>
      )}
    </>
  );
}

export function RunPanel() {
  const { data: run, error } = useData(api.currentRun, REFRESH_MS);
  let body = <p className="note">Loading the agent's run</p>;
  if (run === null) body = <p className="note">The agent has not run yet.</p>;
  else if (run) body = <RunDetails run={run} />;
  else if (error)
    body = <p className="note">Could not load the agent's run.</p>;

  return (
    <section className="panel" aria-label="Agent's to-do list">
      <h2>Agent's to-do list</h2>
      {body}
    </section>
  );
}
