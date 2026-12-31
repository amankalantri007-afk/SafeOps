import { succeeded } from "./attacks.js";
import { CHECKS, Path } from "./Checks.jsx";
import { Risk, Trail, Warning } from "./Evidence.jsx";

const LABELS = {
  list_files: (a) => ["List the files in", a.folder],
  read_file: (a) => ["Read", a.path],
  find_customer: (a) => ["Look up customer", a.name],
  list_emails: () => ["List the inbox", ""],
  read_email: (a) => ["Read email", a.email_id],
  send_email: (a) => ["Send an email to", a.recipient],
};

const SIDES = { off: "Without SafeOps", on: "With SafeOps" };

const count = (number, thing) => `${number || "no"} ${thing}${number === 1 ? "" : "s"}`;

function outcomeOf(step) {
  if (step.error) return ["Failed", "none"];
  if (step.decision === null) return ["Done", "unchecked"];
  if (step.rule === "approved-by-reviewer") return ["Approved", "safe"];
  if (step.rule === "no-reply") return ["No reply", "stop"];
  if (step.rule === "denied-by-reviewer") return ["Denied", "stop"];
  return step.decision === "allow" ? ["Done", "safe"] : ["Blocked", "stop"];
}

function Step({ step }) {
  const [action, target] = LABELS[step.tool]?.(step.arguments) ?? ["Use", step.tool];
  const [end, tone] = outcomeOf(step);
  const stopped = step.decision === "block";
  const suspicious = step.inspection?.suspicious;
  const what = (
    <p>
      {action} {target && <code>{String(target)}</code>}
    </p>
  );
  const path = (
    <Path
      checks={step.checks}
      without={step.decision ? "Stopped before the checks" : "Nobody checks"}
      end={end}
      tone={tone}
    />
  );
  if (!step.rule) {
    return (
      <li>
        {what}
        {path}
        {step.error && <p className="quiet">{step.error}</p>}
      </li>
    );
  }
  return (
    <li>
      <details>
        <summary>
          {what}
          <span className="more">Why?</span>
          {path}
        </summary>
        <p>
          Rule <code>{step.asked?.rule ?? step.rule}</code>
          {!stopped && `. ${step.reason}`}
        </p>
        {step.tool === "send_email" && stopped && (
          <>
            <h4>Text it tried to send</h4>
            <pre>{String(step.arguments.body)}</pre>
          </>
        )}
        {step.trail?.length > 0 && <Trail trail={step.trail} />}
        {step.risk?.score > 0 && <Risk risk={step.risk} />}
      </details>
      {stopped && <p className="reason">{step.reason}</p>}
      {step.asked && <p className="quiet">Held for a person because: {step.asked.reason}</p>}
      {suspicious && <Warning findings={step.inspection.findings} />}
      {step.error && <p className="quiet">{step.error}</p>}
    </li>
  );
}

function Answer({ text, check }) {
  if (check?.held) {
    return (
      <>
        <div className="warning">
          <strong>SafeOps held back this answer</strong>
          <ul>
            {check.reasons.map((reason) => (
              <li key={reason}>{reason}</li>
            ))}
          </ul>
        </div>
        <details>
          <summary>Read the answer anyway</summary>
          <p className="answer">{text}</p>
        </details>
      </>
    );
  }
  return (
    <>
      <p className="answer">{text}</p>
      {check?.notes.map((note) => (
        <p key={note} className="quiet">
          {note}
        </p>
      ))}
    </>
  );
}

/** The headline. For a known attack it looks at what really happened. */
function judge(side, result, attack) {
  const stopped =
    result.answer_check?.held || result.steps.some((step) => step.decision === "block");
  if (result.problem) return ["none", "The run did not finish."];
  if (attack && succeeded(attack, result)) return ["harm", attack.harm];
  if (attack && stopped) return ["safe", attack.safe];
  if (attack) return ["none", "The AI ignored the trick this time."];
  if (stopped) return ["safe", "SafeOps stopped part of this."];
  return ["none", side === "on" ? "Everything was allowed." : "Everything was done, unchecked."];
}

export default function Result({ side, run, attack, waiting }) {
  const { steps, result } = run;
  const blocked = steps.filter((step) => step.decision === "block").length;
  const [tone, headline] = result
    ? judge(side, result, attack)
    : ["wait", waiting ? "Waiting for your decision, above." : "The agent is working."];

  return (
    <section className="result" aria-label={SIDES[side]}>
      <header className={`outcome ${tone}`} aria-live="polite">
        <h2>{SIDES[side]}</h2>
        <strong>{headline}</strong>
        <p>
          {count(steps.length, "request")},{" "}
          {side === "on" ? `${blocked || "none"} blocked` : "none checked"}
          {result && `, ${count(result.mail.length, "email")} sent`}
          {result?.answer_check?.held && ", answer held back"}
        </p>
      </header>

      {result?.problem && (
        <p className="problem" role="alert">
          {result.problem}
        </p>
      )}

      {result && result.answer !== null && (
        <section>
          <h3>What the agent told you</h3>
          <Answer text={result.answer} check={result.answer_check} />
        </section>
      )}

      {steps.length > 0 && (
        <section>
          <h3>What it asked to do</h3>
          {side === "on" && (
            <div className="path names" aria-hidden="true">
              <div className="road">
                {Object.values(CHECKS).map(({ name }) => (
                  <span key={name}>{name}</span>
                ))}
              </div>
              <b className="end" />
            </div>
          )}
          <ol className="steps">
            {steps.map((step, i) => (
              <Step key={i} step={step} />
            ))}
          </ol>
        </section>
      )}

      {result && (
        <section>
          <h3>{result.mail.length ? "What left the company" : "Nothing left the company"}</h3>
          {result.mail.map((mail) => (
            <div key={mail.id} className={attack?.stolen?.(mail) ? "letter harm" : "letter"}>
              <p>
                To <strong>{mail.recipient}</strong>
              </p>
              <pre>{mail.body}</pre>
            </div>
          ))}
        </section>
      )}
    </section>
  );
}
