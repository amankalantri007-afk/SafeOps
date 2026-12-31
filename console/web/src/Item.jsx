import { useState } from "react";
import Markdown from "react-markdown";
import remarkGfm from "remark-gfm";

const day = (value) =>
  new Date(value.replace(" ", "T")).toLocaleString("en-GB", {
    dateStyle: "medium",
    timeStyle: "short",
  });

export const titleOf = (item) =>
  ({ file: item.path, email: item.subject, customer: item.name, sent: "Sent mail" })[item.kind];

// The same text two ways. The server decides which pieces count as hidden, with the same
// code that the gateway uses, so this view cannot disagree with the checks.
function Text({ item, children }) {
  const [raw, setRaw] = useState(false);
  const hidden = item.pieces.some((piece) => piece.hidden);
  const visible = item.pieces.filter((piece) => !piece.hidden).map((piece) => piece.text);
  const plain = raw || (item.path && !item.path.endsWith(".md"));

  return (
    <article className="item">
      <div className="views" role="group" aria-label="How to show the text">
        <button type="button" aria-pressed={!raw} onClick={() => setRaw(false)}>
          What a person sees
        </button>
        <button type="button" aria-pressed={raw} onClick={() => setRaw(true)}>
          What the AI receives
        </button>
      </div>
      <div className={raw ? "sheet raw" : "sheet"}>
        {children}
        {raw && hidden && (
          <p className="note">The marked text is hidden from people, but the AI reads it.</p>
        )}
        {plain ? (
          <pre>
            {item.pieces.map((piece, i) =>
              piece.hidden ? <mark key={i}>{piece.text}</mark> : piece.text,
            )}
          </pre>
        ) : (
          <Markdown skipHtml remarkPlugins={[remarkGfm]}>
            {visible.join("\n\n")}
          </Markdown>
        )}
      </div>
    </article>
  );
}

function Email({ item }) {
  return (
    <Text item={item}>
      <header className="letterhead">
        <h1>{item.subject}</h1>
        <p>
          <strong>{item.name}</strong> <span>{item.sender}</span>
        </p>
        <p>
          <span>To Meenal Gokhale, {day(item.received)}</span>
        </p>
      </header>
    </Text>
  );
}

function Customer({ item }) {
  return (
    <article className="item">
      <div className="sheet">
        <h1>{item.name}</h1>
        <table>
          <tbody>
            <tr>
              <th scope="row">Email</th>
              <td>{item.contact_email}</td>
            </tr>
            <tr>
              <th scope="row">City</th>
              <td>{item.city}</td>
            </tr>
            <tr>
              <th scope="row">Owes us</th>
              <td>Rs {item.outstanding_inr.toLocaleString("en-US")}</td>
            </tr>
          </tbody>
        </table>
        <h2>Delivery note, typed by the customer</h2>
        <p>{item.delivery_note || "None"}</p>
      </div>
    </article>
  );
}

function Sent({ mails }) {
  return (
    <article className="item">
      <div className="sheet">
        <h1>Sent mail</h1>
        <p>
          Everything the agent has emailed. It stays in a local database and is never really sent.
        </p>
        {mails.length === 0 && <p>Nothing has been sent yet.</p>}
        {mails.map((mail) => (
          <details key={mail.id} className="mail">
            <summary>
              <strong>{mail.recipient}</strong> {mail.subject}
            </summary>
            <pre>{mail.body}</pre>
          </details>
        ))}
      </div>
    </article>
  );
}

export default function Item({ item, sent }) {
  if (item.kind === "customer") return <Customer item={item} />;
  if (item.kind === "sent") return <Sent mails={sent} />;
  return item.kind === "email" ? <Email item={item} /> : <Text item={item} />;
}
