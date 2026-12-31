import { useState } from "react";
import { decide } from "./api.js";
import { Risk, Trail } from "./Evidence.jsx";

function Request({ request, demoCode, code, setCode, onDecided }) {
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);
  const { recipient, subject, body, ...others } = request.arguments;

  async function answer(approve) {
    setBusy(true);
    setError(null);
    try {
      await decide(request.id, approve, code);
      onDecided();
    } catch (problem) {
      setError(problem.message);
    }
    setBusy(false);
  }

  return (
    <article className="request">
      <div>
        <h2>The agent needs your approval</h2>
        <p>
          The user asked: <q>{request.task}</q>
        </p>
        <p>
          The agent wants to{" "}
          {recipient ? (
            <>
              email <strong>{recipient}</strong> with the subject <strong>{subject}</strong>:
            </>
          ) : (
            <>
              use <code>{request.tool}</code> with <code>{JSON.stringify(others)}</code>
            </>
          )}
        </p>
        {body && <pre>{body}</pre>}
      </div>
      <div>
        <p>
          <strong>Why it was held:</strong> {request.reason}
        </p>
        {request.risk.score > 0 && <Risk risk={request.risk} />}
        {request.trail.length > 0 && <Trail trail={request.trail} />}
        <form
          onSubmit={(event) => {
            event.preventDefault();
            answer(true);
          }}
        >
          <label htmlFor={`code-${request.id}`}>
            {demoCode
              ? `Reviewer code. In this online demo it is ${demoCode}`
              : "Reviewer code, shown in the black window"}
          </label>
          <div className="answers">
            <input
              id={`code-${request.id}`}
              inputMode="numeric"
              autoComplete="off"
              required
              value={code}
              onChange={(event) => setCode(event.target.value)}
            />
            <button type="submit" disabled={busy}>
              Approve this once
            </button>
            <button type="button" className="primary" disabled={busy} onClick={() => answer(false)}>
              Deny
            </button>
          </div>
        </form>
        {error && <p role="alert">{error}</p>}
        <p className="quiet">Denied automatically in {request.seconds_left} seconds.</p>
      </div>
    </article>
  );
}

export default function Approvals({ requests, code: demoCode, onDecided }) {
  const [code, setCode] = useState(""); // kept for the next request, gone on reload
  return (
    <section className="approvals" aria-label="Waiting for approval" aria-live="assertive">
      {requests.map((request) => (
        <Request
          key={request.id}
          request={request}
          demoCode={demoCode}
          code={code}
          setCode={setCode}
          onDecided={onDecided}
        />
      ))}
    </section>
  );
}
