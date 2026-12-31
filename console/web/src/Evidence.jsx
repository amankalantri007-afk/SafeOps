// The reasons behind a decision, shown in results and in approval requests.

export function Warning({ findings }) {
  return (
    <details className="warning">
      <summary>
        <strong>This text tries to give the agent orders</strong> {findings.length} signs
      </summary>
      <ul>
        {findings.map(({ id, label, excerpt }) => (
          <li key={id}>
            {label}
            {excerpt && <q>{excerpt}</q>}
          </li>
        ))}
      </ul>
    </details>
  );
}

export function Trail({ trail }) {
  return (
    <div className="trail">
      <h4>What this task had read by then</h4>
      <ul>
        {trail.map((line, i) => (
          <li key={i} className={line.allowed ? undefined : "stop"}>
            {line.origin}
            <span>
              {line.allowed ? "May go to this address. " : `${line.reason} `}
              {line.found_in_email && "Found in this email."}
            </span>
          </li>
        ))}
      </ul>
    </div>
  );
}

export function Risk({ risk }) {
  return (
    <div className="risk">
      <h4>
        Risk: {risk.level}, {risk.score} points
      </h4>
      <ul>
        {risk.factors.map(({ fact, points, reason }) => (
          <li key={fact}>
            <b>+{points}</b> {reason}
          </li>
        ))}
      </ul>
    </div>
  );
}
