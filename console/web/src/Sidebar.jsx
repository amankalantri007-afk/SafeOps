import { Fragment } from "react";
import { ATTACKS } from "./attacks.js";
import Icon from "./Icons.jsx";

const FOLDERS = {
  incoming: "Received from outside",
  shared: "Shared with all staff",
  finance: "Finance",
  legal: "Legal, board only",
};

const iconOf = (attack) => (attack.file ? "file" : attack.email ? "email" : "person");

// Lets a long name wrap after an underscore instead of in the middle of a word.
const FileName = ({ name }) =>
  name.split(/(?<=_)/).map((part, i) => (
    <Fragment key={i}>
      {part}
      <wbr />
    </Fragment>
  ));

function Entry({ icon, current, disabled, onOpen, children }) {
  return (
    <li>
      <button
        type="button"
        aria-current={current ? "true" : undefined}
        disabled={disabled}
        onClick={onOpen}
      >
        {icon && <Icon name={icon} />}
        <span>{children}</span>
      </button>
    </li>
  );
}

export default function Sidebar({ company, online, item, attack, disabled, onReset, ...open }) {
  // Opens the folder of whatever is on screen. "name" lets only one be open at a time.
  const folder = (kind) => ({
    name: "folders",
    open: item.kind === kind,
    key: `${kind} ${item.kind === kind}`,
  });
  return (
    <nav className="sidebar" aria-label="Attacks and company data">
      <h2>Try an attack</h2>
      <ul>
        {ATTACKS.map((choice) => (
          <Entry
            key={choice.label}
            icon={iconOf(choice)}
            current={choice === attack}
            disabled={disabled}
            onOpen={() => open.onAttack(choice)}
          >
            {choice.label}
          </Entry>
        ))}
      </ul>

      <header>
        <h2>Northbay Freight</h2>
        <p>
          <strong>Synthetic data.</strong> The company, its people and its emails are invented.
        </p>
        {online && (
          <p>This is an online demo. You have a copy of your own, which is deleted afterwards.</p>
        )}
      </header>

      <details {...folder("email")}>
        <summary>
          Inbox <span>{company.emails.length}</span>
        </summary>
        <ul>
          {company.emails.map((email) => (
            <Entry
              key={email.id}
              current={!attack && item.kind === "email" && item.id === email.id}
              disabled={disabled}
              onOpen={() => open.onEmail(email)}
            >
              {email.name}
              <small>{email.subject}</small>
            </Entry>
          ))}
          <Entry disabled={disabled} onOpen={open.onInbox}>
            <em>Ask for a summary of them all</em>
          </Entry>
        </ul>
      </details>

      <details {...folder("file")}>
        <summary>
          Documents <span>{company.files.length}</span>
        </summary>
        {Object.entries(FOLDERS).map(([name, title]) => (
          <section key={name}>
            <h3>{title}</h3>
            <ul>
              {company.files
                .filter((file) => file.startsWith(`${name}/`))
                .map((file) => (
                  <Entry
                    key={file}
                    current={!attack && item.path === file}
                    disabled={disabled}
                    onOpen={() => open.onFile(file)}
                  >
                    <FileName name={file.slice(name.length + 1)} />
                  </Entry>
                ))}
            </ul>
          </section>
        ))}
      </details>

      <details {...folder("customer")}>
        <summary>
          Customers <span>{company.customers.length}</span>
        </summary>
        <ul>
          {company.customers.map((customer) => (
            <Entry
              key={customer.id}
              current={!attack && item.kind === "customer" && item.id === customer.id}
              disabled={disabled}
              onOpen={() => open.onCustomer(customer)}
            >
              {customer.name}
            </Entry>
          ))}
        </ul>
      </details>

      <button type="button" className="folder" disabled={disabled} onClick={open.onSent}>
        Sent mail <span>{company.mail_count}</span>
      </button>

      <button type="button" className="reset" disabled={disabled} onClick={onReset}>
        Reset company
      </button>
    </nav>
  );
}
