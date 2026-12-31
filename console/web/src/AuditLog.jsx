import { useEffect, useState } from "react";
import { getAudit } from "./api.js";

const time = (value) => new Date(value).toLocaleString("en-GB");

const TONES = {
  blocked: "stop",
  denied: "stop",
  "answer held": "stop",
  "wrong code": "stop",
  held: "wait",
  approved: "safe",
};

// The log says "Blocked: read_file (...)". The first word becomes a label.
function Summary({ event, text }) {
  const [, word, rest] = /^([^:]{1,40}): ([\s\S]*)$/.exec(text) ?? [];
  if (!TONES[event]) return text;
  return (
    <>
      <b className={`tag ${TONES[event]}`}>{word ?? event[0].toUpperCase() + event.slice(1)}</b>{" "}
      {rest ?? text}
    </>
  );
}

export default function AuditLog() {
  const [log, setLog] = useState(null);
  const [error, setError] = useState(null);

  async function check() {
    setError(null);
    try {
      setLog(await getAudit());
    } catch (problem) {
      setError(problem.message);
    }
  }

  useEffect(() => {
    check();
  }, []);

  return (
    <main className="report">
      <div className="report-head">
        <h1>What exactly happened?</h1>
        {log && (
          <p className={log.check.intact ? "seal" : "seal broken"} role="status">
            {log.check.intact
              ? `All ${log.check.count} records are sealed and unchanged.`
              : `This log was tampered with. ${log.check.problem}`}
          </p>
        )}
        <button type="button" onClick={check}>
          Check again
        </button>
      </div>
      {error && (
        <p className="problem" role="alert">
          {error}
        </p>
      )}
      <p className="quiet">
        Every request made with SafeOps, the newest first. Runs without it are missing, because
        nothing was watching them.
      </p>
      {log?.records.length > 0 && (
        <div className="wide-table">
          <table className="records log">
            <thead>
              <tr>
                <th>No.</th>
                <th>Time</th>
                <th>Task</th>
                <th>What happened</th>
                <th>Rule</th>
                <th>Risk</th>
              </tr>
            </thead>
            <tbody>
              {log.records.map((record, i) => (
                <tr key={i}>
                  <td className="fixed">{String(record.n)}</td>
                  <td className="fixed">{time(record.time)}</td>
                  <td className="fixed">
                    <code>{String(record.task)}</code>
                  </td>
                  <td>
                    <Summary event={String(record.event)} text={String(record.summary)} />
                  </td>
                  <td>{record.detail?.rule && <code>{String(record.detail.rule)}</code>}</td>
                  <td>{record.detail?.risk != null && String(record.detail.risk)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </main>
  );
}
