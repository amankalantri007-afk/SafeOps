import { useEffect, useState } from "react";
import { getApprovals } from "./api.js";
import Approvals from "./Approvals.jsx";
import AuditLog from "./AuditLog.jsx";
import Evaluation from "./Evaluation.jsx";
import { Logo } from "./Icons.jsx";
import Summary from "./Summary.jsx";
import Workspace from "./Workspace.jsx";

const VIEWS = { agent: "Agent", summary: "Summary", evaluation: "Evaluation", log: "Audit log" };

export default function App() {
  const [view, setView] = useState("agent");
  const [waiting, setWaiting] = useState([]);

  // Always listening, so a reviewer can also answer from another browser window.
  const checkApprovals = () => getApprovals().then(setWaiting, () => setWaiting([]));
  useEffect(() => {
    const timer = setInterval(checkApprovals, 1000);
    return () => clearInterval(timer);
  }, []);

  return (
    <>
      <header className="bar">
        <Logo />
        <h1>SafeOps</h1>
        <p>The agent proposes. SafeOps enforces.</p>
        <nav className="tabs" aria-label="Screens">
          {Object.entries(VIEWS).map(([id, title]) => (
            <button
              key={id}
              type="button"
              aria-current={view === id ? "page" : undefined}
              onClick={() => setView(id)}
            >
              {title}
            </button>
          ))}
        </nav>
      </header>
      {waiting.length > 0 && <Approvals requests={waiting} onDecided={checkApprovals} />}
      {/* Kept alive while hidden, so a result is still there when you come back. */}
      <Workspace hidden={view !== "agent"} waiting={waiting.length > 0} />
      {view === "summary" && <Summary />}
      {view === "evaluation" && <Evaluation />}
      {view === "log" && <AuditLog />}
    </>
  );
}
