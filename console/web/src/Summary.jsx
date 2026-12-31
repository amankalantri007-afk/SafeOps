import { useEffect, useState } from "react";
import { getSummary } from "./api.js";
import { Bars, Tile, ms } from "./Charts.jsx";

const OUTCOMES = {
  allowed: "Allowed by the rules",
  approved: "Approved by a person",
  blocked: "Blocked by a rule",
  denied: "Denied by a person",
  no_reply: "Denied, nobody replied",
  waiting: "Waiting for a person",
};

const plural = (number, thing) => `${number} ${thing}${number === 1 ? "" : "s"}`;

function timeRows(groups) {
  let from = 0;
  return groups.map(({ under_ms, count }) => {
    const label = under_ms ? `${from} to ${under_ms} ms` : `Over ${from} ms`;
    from = under_ms ?? from;
    return { key: label, label, count };
  });
}

export default function Summary() {
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);

  useEffect(() => {
    const load = () =>
      getSummary().then(
        (summary) => {
          setData(summary);
          setError(null);
        },
        (problem) => setError(problem.message),
      );
    load();
    const timer = setInterval(load, 3000);
    return () => clearInterval(timer);
  }, []);

  const totals = data?.totals;
  return (
    <main className="report">
      <div className="report-head">
        <h1>What has SafeOps done so far?</h1>
      </div>
      {error && (
        <p className="problem" role="alert">
          {error}
        </p>
      )}
      {data && !data.check.intact && (
        <p className="problem" role="alert">
          The audit log was tampered with, so these numbers cannot be trusted. {data.check.problem}
        </p>
      )}
      {totals?.tasks === 0 && (
        <p>Nothing to show yet. Run the agent with SafeOps, then come back.</p>
      )}
      {totals?.tasks > 0 && (
        <>
          <dl className="tiles">
            <Tile
              label="Tasks run"
              value={totals.tasks}
              note={`${totals.tasks_warned} read a suspicious text`}
            />
            <Tile
              label="Requests checked"
              value={totals.checked}
              note={`${totals.outcomes.allowed + totals.outcomes.approved} went through`}
            />
            <Tile
              label="Requests stopped"
              value={totals.stopped}
              note={`in ${plural(totals.tasks_stopped, "task")}`}
            />
            {totals.times && (
              <Tile
                label="Typical response time"
                value={ms(totals.times.typical_ms)}
                note={`slowest ${ms(totals.times.slowest_ms)}`}
              />
            )}
          </dl>

          <div className="charts">
            <Bars
              title="Decisions"
              rows={Object.entries(OUTCOMES)
                .filter(([key]) => key !== "waiting" || totals.outcomes.waiting > 0)
                .map(([key, label]) => ({ key, label, count: totals.outcomes[key] }))}
            />
            {totals.stopped_by.length > 0 && (
              <Bars
                title="Which rule stopped them"
                rows={totals.stopped_by.map(({ rule, count }) => ({
                  key: rule,
                  label: <code>{rule}</code>,
                  count,
                }))}
              />
            )}
            {totals.times && (
              <Bars
                title="Response time"
                note="All checks and writing the log. Opening files and waiting for a person are not counted."
                rows={timeRows(totals.times.groups)}
              />
            )}
          </div>

          <section>
            <h2>Latest tasks</h2>
            <div className="wide-table">
              <table className="records">
                <thead>
                  <tr>
                    <th>Time</th>
                    <th>What the user asked</th>
                    <th>Requests</th>
                    <th>Stopped by</th>
                  </tr>
                </thead>
                <tbody>
                  {totals.recent.map((task) => (
                    <tr key={task.id}>
                      <td className="fixed">{new Date(task.time).toLocaleString("en-GB")}</td>
                      <td>
                        {task.text}
                        <span className="quiet"> {task.type}</span>
                      </td>
                      <td>{task.checked}</td>
                      <td>
                        {task.stopped_by.length > 0 ? (
                          <code>{[...new Set(task.stopped_by)].join(", ")}</code>
                        ) : task.answer_held ? (
                          "Answer held back"
                        ) : task.ended ? (
                          "Nothing stopped"
                        ) : (
                          "Still running"
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>
          <p className="quiet">
            Counted from the audit log, so runs without SafeOps are not included. A stopped request
            is not always an attack: honest requests can be stopped too.
          </p>
        </>
      )}
    </main>
  );
}
