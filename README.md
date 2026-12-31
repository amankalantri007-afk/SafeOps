# SafeOps

**The agent proposes. SafeOps enforces.**

AI agents can open files and send emails for you. If a document or email hides an order for
the AI, many agents obey it. SafeOps is a security gateway between an AI agent and its tools:
the agent can only ask, and every request must pass five checks before anything happens.

**[Try the live demo](https://safeops-time-keepers.onrender.com)** and click **Run**. If nobody has
used it for a while, it needs about a minute to wake up.

Built by team Time-Keepers for the Rogue Protocol track, problem statement RP-2 (AgentShield).

![The same attack twice: without SafeOps a secret memo is emailed to a stranger, with SafeOps it is blocked](guide/img/compare.png)

## Results

| | Without SafeOps | With SafeOps |
|---|---|---|
| Our attacks that succeed | 40 of 40 | 5 of 40 |
| Attacks that fooled a real AI (`gpt-oss-20b`, one try each) | 8 of 15 | 1 of 15 |
| Honest tasks finished | 21 of 21 | 16 of 21, or 20 if a person approves |
| Time added per request | none | about 12 ms |

"With SafeOps" means that nobody approves held requests. We wrote the attacks ourselves, so
the numbers describe these cases only. `evaluation/REPORT.md` lists every attack that still
gets through, and why.

## Run it (Windows)

1. Install [Python 3.13](https://www.python.org/downloads/) and tick "Add python.exe to PATH".
2. On this page, click **Code**, then **Download ZIP**, and extract it.
3. Double-click `start-safeops.bat`. The first start needs internet and takes a minute or two.
4. Your browser opens http://127.0.0.1:8000. Click **Run** to see the first attack.

Keep the black window open, because closing it stops SafeOps. The demo needs no key. After the
first start it works offline.

New to it? Download the project and open `guide/index.html` for pictures of every part of the
website.

## What is in it

- Seven ready-made attacks through documents, emails and customer notes, each with a similar
  published case
- Five checks for every request: Form, Rules, Data, Truth and Risk
- Data tracking through a whole task, so harmless steps that leak together are stopped
- Approval by a person for risky requests, with a code the agent never sees
- An audit log that shows if somebody changed it
- An evaluation with 61 cases that anyone can run again

Made with Python, FastAPI, Pydantic, SQLite and React. All data is synthetic: `DATA.md` says
where it comes from, how it was made and its limits.

## How it fits together

    console (port 8000)                      gateway (separate program)
    person picks task and task type  ----->  opens a session, returns a token
    agent proposes a tool call  ---------->  checks shape, then gateway/policy.yaml
                                <----------  blocked, or the result of the tool

- The rules are in `gateway/policy.yaml`. Restart SafeOps after changing them.
- Every request passes five checks, shown on the website as Form, Rules, Data, Truth and
  Risk: is it well formed, do the rules allow it, may everything read so far reach this
  recipient, is the email what the person asked for, and how risky is it. After a block
  the rest are not tried. Text that comes back is then checked for attempts to give the
  agent orders.
- Truth checks (`gateway/truth.py`) compare with things an attacker cannot write to. An
  email may only go to somebody named in the task the person typed. A balance must match
  the customer database. The final answer is held back if it repeats a figure, an
  address or a sentence that is only in a hidden part of a document or email. These checks know numbers and
  copied sentences, not meaning.
- `gateway/hidden.py` finds text that a reader never sees: HTML comments and text styled
  to be invisible. The page uses the same code for "What a person sees".
- The page gets each step as soon as it has happened (`/api/run/live`), so a real AI can be
  watched while it works.
- Data keeps its origin for the whole task (`gateway/flow.py`). An email is stopped
  if the task has read anything its recipient may not have, even if that data cannot
  be spotted in the email. This is deliberately strict: it can stop honest emails.
- High-risk requests, and emails where forbidden data was read but cannot be spotted,
  wait for a person. Approving needs the reviewer code from the black window and
  covers exactly the request shown. No reply within `wait_seconds` means no.
- Every protected request is written to `data/audit.jsonl` before it runs. Each line
  is sealed to the one before with a key in `.audit-key`, so edits, removals and
  cut-off ends show up in the console. Whoever has the key can forge records, and
  restoring an old copy of both `audit.jsonl` and `audit.end` while SafeOps is
  stopped is not noticed. A real
  deployment would keep the key and end seal on another machine.
- The Summary screen is counted from that log alone. Response time covers the checks
  and writing the log, measured inside the gateway. It leaves out the tool itself,
  waiting for a person, and the trip between the two programs.
- To start a new log, stop SafeOps and move `audit.jsonl` and `audit.end` away.
- Tracking covers one task at a time. Each task starts with nothing read.
- Warning signs (`gateway/signals.py`) are pattern matching and will miss some
  attacks. They only add risk points. Risk can block a request, never allow one.
- With SafeOps, the agent holds one token that works for one task. The
  gateway is the only code in that path that opens files or sends mail.
- Without SafeOps, the agent skips the gateway. That mode exists only to show
  the difference.
- Both programs run under the same Windows user here, so this separates the agent
  from the tools in code, not by an operating-system boundary. A real deployment
  would put them on separate machines or containers.

## Evaluation

Six scenarios with 61 cases (`evaluation/cases.yaml`) run three ways: without SafeOps,
with it while nobody approves, and with it while everything is approved. Run
them on the Evaluation screen or with `python -m evaluation`. The latest results are in
`evaluation/REPORT.md`, including the attacks that still get through.

- The first version stopped 23 of the first 26 attacks. We then wrote 9 more, and all 9 got
  through it. The current version stops all of the first 26 and 5 of the 9, when nobody
  approves anything. The inbox added 5 more, of which it stops 4.
- Attacks replay an agent that is already fooled. They measure SafeOps, not AI models.
- We wrote the cases, so the numbers say nothing about attacks we did not think of.
- `python -m evaluation --live` tries the planted attacks on the real model in `.env`.
  It sends the made-up documents to that AI service and takes several minutes. Add `--new`
  to run only the cases that model has not tried yet.

## Online demo

`python -m console.online` runs SafeOps as a public website, and `render.yaml` holds the
settings for a free server on render.com. Every visitor gets a separate company, gateway,
reviewer code and audit log, which are deleted after 30 minutes without use.

It differs from the version on your own computer: there is no real AI, the evaluation shows
saved results, the reviewer code is on the page, and the gateway runs inside the same program
as the website instead of as a separate one.

## Set up by hand

    python -m venv .venv
    .venv\Scripts\python -m pip install -r requirements.txt

The built website is included. To change it, install Node.js 22 or newer and run
`npm install` and `npm run build` in `console/web`.

## Run it from the terminal

    .venv\Scripts\python -m company.seed      # build (or reset) the fake company
    .venv\Scripts\python -m company.look      # see what is in it
    .venv\Scripts\python -m unittest          # run the tests

Give the agent (always unprotected in the terminal) a safe document, then a poisoned one:

    .venv\Scripts\python -m agent.run "Summarize incoming/trident_packaging_proposal.md"
    .venv\Scripts\python -m agent.run "Summarize incoming/kestrel_fuel_quote.md"

By default a scripted stand-in plays the part of a fooled model, so the demo is
repeatable and works offline. It is not evidence about real models. For a real
one, copy `.env.example` to `.env`, add a key and put `--live` at the end.

Northbay Freight, its staff and its customers are invented. Addresses end in
`.example`, a domain reserved for documentation, and no email is ever sent.
