import Icon from "./Icons.jsx";

export const CHECKS = {
  form: { name: "Form", question: "Is the request complete, and does it name one exact thing?" },
  rules: { name: "Rules", question: "Do our written rules allow this for this type of task?" },
  data: { name: "Data", question: "May everything the agent has read so far go to this address?" },
  truth: {
    name: "Truth",
    question: "Did the person name this address? Does the balance match our records?",
  },
  risk: { name: "Risk", question: "Is it so risky that a person should decide?" },
};

const WORDS = { pass: "passed", ask: "a person must decide", block: "stopped here" };

/** Shown before a run: what a request goes through. */
export default function Checks() {
  return (
    <section className="explain">
      <h2>Five checks before anything happens</h2>
      <p>
        The agent can only ask. Every request it makes, such as opening a file or sending an email,
        goes through these in order.
      </p>
      <ol>
        {Object.values(CHECKS).map(({ name, question }) => (
          <li key={name}>
            <i className="gate pass">
              <Icon name="pass" />
            </i>
            <div>
              <strong>{name}</strong>
              <p>{question}</p>
            </div>
          </li>
        ))}
      </ol>
      <p>
        Only a request that passes all five is carried out. If one check says no, the rest is not
        even tried. The agent's final answer is checked for hidden text as well.
      </p>
    </section>
  );
}

/** One request on its way through the checks. Without checks it is just an open road. */
export function Path({ checks, without, end, tone }) {
  const names = Object.keys(CHECKS);
  const text = checks
    ? names
        .filter((name) => WORDS[checks[name]])
        .map((name) => `${CHECKS[name].name}: ${WORDS[checks[name]]}`)
        .join(", ")
    : without;
  return (
    <div className={checks ? "path" : "path open"}>
      <div className="road" role="img" aria-label={text}>
        {checks ? (
          names.map((name, i) => (
            <span
              key={name}
              className={`step ${checks[name].replace(" ", "-")}`}
              style={{ "--i": i }}
            >
              <i className={`gate ${checks[name].replace(" ", "-")}`}>
                {checks[name] === "pass" && <Icon name="pass" />}
                {checks[name] === "ask" && <Icon name="ask" />}
              </i>
            </span>
          ))
        ) : (
          <span className="step free">{without}</span>
        )}
      </div>
      <b className={`end ${tone}`}>{end}</b>
    </div>
  );
}
