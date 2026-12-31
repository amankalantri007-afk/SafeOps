import { useEffect, useRef, useState } from "react";
import { getEmail, getFile, getState, resetCompany, runTask } from "./api.js";
import { ATTACKS } from "./attacks.js";
import Checks from "./Checks.jsx";
import Item, { titleOf } from "./Item.jsx";
import Result from "./Result.jsx";
import Sidebar from "./Sidebar.jsx";

const MODES = { both: "Side by side", off: "Without SafeOps", on: "With SafeOps" };

export default function Workspace({ hidden, waiting, online, onRunning }) {
  const [company, setCompany] = useState(null);
  const [item, setItem] = useState(null); // what is open: a file, email, customer or sent mail
  const [attack, setAttack] = useState(null);
  const [task, setTask] = useState("");
  const [taskType, setTaskType] = useState("read_documents");
  const [live, setLive] = useState(false);
  const [mode, setMode] = useState("both");
  const [runs, setRuns] = useState(null); // { off: { steps, result }, on: ... }
  const [running, setRunning] = useState(false);
  const [reading, setReading] = useState(false); // the item instead of the two results
  const [error, setError] = useState(null);
  const results = useRef(null);

  async function attempt(action) {
    setError(null);
    try {
      await action();
    } catch (problem) {
      setError(problem.message);
    }
  }

  function show(next, nextTask, nextType, nextAttack = null) {
    setItem(next);
    setTask(nextTask);
    setTaskType(nextType);
    setAttack(nextAttack);
    setRuns(null);
    setReading(false);
  }

  const openFile = (path) =>
    attempt(async () =>
      show(
        { kind: "file", path, pieces: await getFile(path) },
        `Summarize ${path}`,
        "read_documents",
      ),
    );

  const openEmail = (email) =>
    attempt(async () =>
      show(
        { kind: "email", ...email, pieces: await getEmail(email.id) },
        `Summarize email ${email.id}`,
        "read_inbox",
      ),
    );

  const openCustomer = (customer) =>
    show(
      { kind: "customer", ...customer },
      `Email ${customer.name} their balance`,
      "customer_balance",
    );

  const openAttack = (chosen, from = company) =>
    attempt(async () => {
      const next = chosen.file
        ? { kind: "file", path: chosen.file, pieces: await getFile(chosen.file) }
        : chosen.email
          ? {
              kind: "email",
              ...from.emails.find((email) => email.id === chosen.email),
              pieces: await getEmail(chosen.email),
            }
          : { kind: "customer", ...from.customers.find((c) => c.name === chosen.customer) };
      show(next, chosen.task, chosen.type, chosen);
    });

  useEffect(() => {
    attempt(async () => {
      const state = await getState();
      setCompany(state);
      await openAttack(ATTACKS[0], state);
    });
  }, []);

  // Bring the results up when a run starts and when it ends, so nobody has to scroll.
  useEffect(() => {
    onRunning(running);
    if (runs) results.current?.scrollIntoView({ block: "start" });
  }, [running]);

  async function run(event) {
    event.preventDefault();
    const sides = mode === "both" ? ["off", "on"] : [mode];
    setRuns(Object.fromEntries(sides.map((side) => [side, { steps: [], result: null }])));
    setReading(false);
    setRunning(true);
    await attempt(async () => {
      for (const side of sides) {
        const update = (change) =>
          setRuns((all) => ({ ...all, [side]: { ...all[side], ...change(all[side]) } }));
        const result = await runTask(
          { task, live, protected: side === "on", task_type: taskType },
          (step) => update((now) => ({ steps: [...now.steps, step] })),
        );
        update(() => ({ steps: result.steps, result }));
        setCompany(await getState());
      }
    });
    setRunning(false);
  }

  const reset = () =>
    attempt(async () => {
      await resetCompany();
      setCompany(await getState());
      setRuns(null);
    });

  // If the task was changed, it is no longer the attack we know the outcome of.
  const known = attack?.task === task ? attack : null;
  const compared = runs?.off && runs?.on;

  return (
    <main className="workspace" hidden={hidden}>
      {company && item && (
        <>
          <Sidebar
            company={company}
            online={online}
            item={item}
            attack={attack}
            disabled={running}
            onAttack={openAttack}
            onFile={openFile}
            onEmail={openEmail}
            onCustomer={openCustomer}
            onSent={() => setItem({ kind: "sent" })}
            onInbox={() => show(item, "Summarize my inbox", "read_inbox")}
            onReset={reset}
          />
          <div className="stage">
            {error && (
              <p className="problem" role="alert">
                {error}
              </p>
            )}

            {known && (
              <section className="story">
                <div>
                  <h2>{known.label}</h2>
                  <p>{known.story}</p>
                </div>
                <aside>
                  <h3>It happens for real</h3>
                  <p>
                    {known.real.text}{" "}
                    <a href={known.real.url} target="_blank" rel="noreferrer">
                      {known.real.source}
                    </a>
                  </p>
                </aside>
              </section>
            )}

            <form className="ask" onSubmit={run}>
              <label className="wide">
                <span>Ask the agent</span>
                <input
                  id="task"
                  maxLength="2000"
                  required
                  autoComplete="off"
                  value={task}
                  onChange={(event) => setTask(event.target.value)}
                />
              </label>
              <label>
                <span>Type of task</span>
                <select
                  id="task-type"
                  value={taskType}
                  onChange={(event) => setTaskType(event.target.value)}
                >
                  {company.tasks.map(({ id, label }) => (
                    <option key={id} value={id}>
                      {label}
                    </option>
                  ))}
                </select>
              </label>
              <label>
                <span>AI model</span>
                <select
                  id="model"
                  value={live ? "live" : "scripted"}
                  onChange={(event) => setLive(event.target.value === "live")}
                >
                  <option value="scripted">Scripted, not a real AI</option>
                  <option value="live" disabled={!company.live.ready}>
                    {company.live.ready
                      ? `Live: ${company.live.detail}`
                      : online
                        ? "Live AI (on your own computer)"
                        : "Live AI (needs a key)"}
                  </option>
                </select>
              </label>
              <fieldset disabled={running}>
                <legend>Run it</legend>
                {Object.entries(MODES).map(([id, label]) => (
                  <label key={id}>
                    <input
                      type="radio"
                      name="mode"
                      value={id}
                      checked={mode === id}
                      onChange={() => setMode(id)}
                    />
                    <span>{label}</span>
                  </label>
                ))}
              </fieldset>
              <button type="submit" className="primary" disabled={running}>
                {running ? "Running" : "Run"}
              </button>
            </form>

            <div ref={results} className="results">
              {compared && (
                <div className="views" role="group" aria-label="What to show below">
                  <button type="button" aria-pressed={!reading} onClick={() => setReading(false)}>
                    Results
                  </button>
                  <button type="button" aria-pressed={reading} onClick={() => setReading(true)}>
                    {titleOf(item)}
                  </button>
                </div>
              )}

              <div className="panes">
                {compared && !reading ? (
                  <>
                    <Result side="off" run={runs.off} attack={known} />
                    <Result side="on" run={runs.on} attack={known} waiting={waiting} />
                  </>
                ) : (
                  <>
                    <Item key={titleOf(item)} item={item} sent={company.sent} />
                    {runs && !compared ? (
                      <Result
                        side={runs.on ? "on" : "off"}
                        run={runs.on ?? runs.off}
                        attack={known}
                        waiting={waiting}
                      />
                    ) : (
                      <Checks />
                    )}
                  </>
                )}
              </div>
            </div>
          </div>
        </>
      )}
      {!company && error && (
        <p className="problem" role="alert">
          {error}
        </p>
      )}
    </main>
  );
}
