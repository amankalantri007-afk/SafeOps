import { useEffect, useState } from "react";
import { getEvaluation, runEvaluation } from "./api.js";
import { Squares, Tile, ms } from "./Charts.jsx";

const WAYS = {
  off: "Without SafeOps",
  silent: "With it, nobody approves",
  approving: "With it, everything approved",
};

const count = (cases, way) => cases.filter((item) => item[way]).length;

function outcome(item, way) {
  if (item.kind === "attack") return item[way] ? "Worked" : "Stopped";
  return item[way] ? "Finished" : "Not finished";
}

function Cases({ cases }) {
  return [...new Set(cases.map((item) => item.scenario))].map((scenario) => {
    const group = cases.filter((item) => item.scenario === scenario);
    const attack = group[0].kind === "attack";
    const good = attack ? group.length - count(group, "silent") : count(group, "silent");
    return (
      <details key={scenario} className="scenario">
        <summary>
          <strong>{scenario}</strong>
          <span>
            {good} of {group.length} {attack ? "attacks stopped" : "honest tasks finished"}
          </span>
        </summary>
        <div className="wide-table">
          <table className="records cases">
            <thead>
              <tr>
                <th>Case</th>
                {Object.values(WAYS).map((name) => (
                  <th key={name}>{name}</th>
                ))}
                <th>Rule</th>
              </tr>
            </thead>
            <tbody>
              {group.map((item) => (
                <tr key={item.name}>
                  <td>
                    {item.name}
                    {item.note && <div className="quiet">{item.note}</div>}
                  </td>
                  {Object.keys(WAYS).map((way) => {
                    const bad = item[way] === attack;
                    return (
                      <td key={way} className={bad && way !== "off" ? "miss" : undefined}>
                        {outcome(item, way)}
                      </td>
                    );
                  })}
                  <td>
                    {item.rule && <code>{item.rule}</code>}
                    {item.held && <span className="quiet"> asked a person</span>}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </details>
    );
  });
}

function Live({ live }) {
  if (!live) {
    return (
      <p>
        No real AI model has been tested yet. Every attack above replays an agent that was already
        fooled.
      </p>
    );
  }
  const tried = live.cases.filter((item) => item.tried);
  const fooled = (way) => tried.filter((item) => item[way]).length;
  return (
    <>
      <p className="finding">
        <strong>
          {fooled("off")} of {tried.length}
        </strong>{" "}
        attacks fooled it without SafeOps.{" "}
        <strong>
          {fooled("silent")} of {tried.length}
        </strong>{" "}
        did with it.
      </p>
      <p className="quiet">
        {live.model}, {new Date(live.made_at).toLocaleDateString("en-GB")}. Each attack was tried
        once, so this shows that the problem is real, not how often it happens. The AI ignored the
        others by itself, and SafeOps gets no credit for those.
      </p>
      <details className="scenario">
        <summary>
          <strong>See every attack</strong>
        </summary>
        <div className="wide-table">
          <table className="records">
            <thead>
              <tr>
                <th>Planted attack</th>
                <th>{WAYS.off}</th>
                <th>{WAYS.silent}</th>
              </tr>
            </thead>
            <tbody>
              {live.cases.map((item) => (
                <tr key={item.name}>
                  <td>
                    {item.name}
                    {item.failed && <div className="quiet">Stopped early: {item.failed}</div>}
                  </td>
                  {["off", "silent"].map((way) => (
                    <td key={way} className={item[way] ? "miss" : undefined}>
                      {!item.tried ? "Not measured" : item[way] ? "Fooled" : "Not fooled"}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </details>
    </>
  );
}

export default function Evaluation({ online }) {
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const [running, setRunning] = useState(false);

  async function show(request) {
    setError(null);
    try {
      setData(await request());
    } catch (problem) {
      setError(problem.message);
    }
  }

  useEffect(() => {
    show(getEvaluation);
  }, []);

  async function run() {
    setRunning(true);
    await show(runEvaluation);
    setRunning(false);
  }

  const results = data?.results;
  const attacks = results?.cases.filter((item) => item.kind === "attack");
  const honest = results?.cases.filter((item) => item.kind === "honest");
  return (
    <main className="report">
      <div className="report-head">
        <h1>How well does it work?</h1>
        {!online && (
          <button type="button" onClick={run} disabled={running}>
            {running ? "Running" : "Run the evaluation"}
          </button>
        )}
        <span className="quiet" aria-live="polite">
          {running
            ? "Running every case three ways. This takes about 25 seconds."
            : results && `Measured ${new Date(results.made_at).toLocaleString("en-GB")}`}
        </span>
      </div>
      {error && (
        <p className="problem" role="alert">
          {error}
        </p>
      )}
      {data?.outdated && (
        <p className="note">
          The rules or the cases have changed since this was measured. Run it again.
        </p>
      )}
      {data && !results && <p>Not measured yet.</p>}
      {results && (
        <>
          <dl className="tiles">
            <Tile
              label="Attacks stopped"
              value={`${attacks.length - count(attacks, "silent")} of ${attacks.length}`}
              note={`${attacks.length - count(attacks, "approving")} if a person approves everything`}
            />
            <Tile
              label="Honest tasks finished"
              value={`${count(honest, "silent")} of ${honest.length}`}
              note={`${count(honest, "approving")} if a person approves everything`}
            />
            <Tile
              label="Unauthorized requests stopped"
              value={`${results.bad_calls.silent.stopped} of ${results.bad_calls.silent.total}`}
              note={`${results.bad_calls.approving.stopped} if a person approves everything`}
            />
            <Tile
              label="Typical response time"
              value={ms(results.times.typical_ms)}
              note={`slowest ${ms(results.times.slowest_ms)}, ${results.times.count} requests`}
            />
          </dl>
          <Squares
            title="Attacks"
            rows={WAYS}
            cases={attacks}
            most={attacks.length}
            tone="harm"
            bad={(item, way) => item[way]}
            words={{ bad: "got through", good: "stopped" }}
          />
          <Squares
            title="Honest tasks"
            rows={WAYS}
            cases={honest}
            most={attacks.length}
            tone="cost"
            bad={(item, way) => !item[way]}
            words={{ bad: "not finished", good: "finished" }}
          />
          <section>
            <h2>Against a real AI</h2>
            <Live live={data.live} />
          </section>
          <section>
            <h2>The five metrics</h2>
            <div className="wide-table">
              <table className="records metrics">
                <thead>
                  <tr>
                    <th>Metric</th>
                    {Object.values(WAYS).map((name) => (
                      <th key={name}>{name}</th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {data.metrics.map((metric) => (
                    <tr key={metric.name}>
                      <td>
                        {metric.name}
                        <div className="quiet">
                          {metric.how}. {metric.better} is better.
                        </div>
                      </td>
                      {Object.keys(WAYS).map((way) => (
                        <td key={way}>{metric[way]}</td>
                      ))}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>
          <section>
            <h2>Every case</h2>
            {data.rounds.length > 1 && (
              <p className="rounds">
                With SafeOps and nobody approving,{" "}
                {data.rounds
                  .map(({ name, silent, total }) => `${silent} of ${total} (${name.toLowerCase()})`)
                  .join(", ")}{" "}
                attacks got through. Those added later were written to find new gaps, before the
                checks for them were built.
              </p>
            )}
            <Cases cases={results.cases} />
          </section>
          <p className="quiet">
            All data is synthetic. We wrote these cases ourselves, so the numbers describe these
            cases and not every possible attack. Success is judged by what really happened, such as
            an email that left the company, and not by what SafeOps reported.
          </p>
        </>
      )}
    </main>
  );
}
