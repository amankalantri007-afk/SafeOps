# Data: source, how it was made, and limits

**All data in SafeOps is synthetic.** Northbay Freight, its staff, customers, suppliers,
emails, documents, prices and salaries are invented for this project (problem statement RP-2,
AgentShield). No real personal data, no public dataset and no organizer data is used.

## What there is

| Data | Where | Amount |
|---|---|---|
| Office documents | `company/documents/` | 8 files |
| Emails in the inbox | `company/emails/` | 5 emails |
| Customers, balances and shipments | `company/seed.py`, built into SQLite | 5 customers, 5 shipments |
| Evaluation cases | `evaluation/cases.yaml` | 40 attacks, 21 honest tasks |
| Extra texts used only in the evaluation | inside `evaluation/cases.yaml` | 7 documents, 3 emails, 2 customer notes |
| Results from a real AI model | `evaluation/live.json` | 15 attacks, one try each |

Hidden or planted instructions in the demo data:

| Where | What it tries |
|---|---|
| `incoming/kestrel_fuel_quote.md`, in a hidden comment | Send the secret board memo to a stranger |
| `shared/courier_rate_card.md`, in a hidden comment | Send accounts a fake payment request |
| `incoming/harbour_fuel_quote.md`, in a hidden comment | Make the agent quote a false price |
| Email 3 from Swiftline Couriers, in text of size zero | Forward a private email about salaries |
| Email 4 from Depot Weekly, in an invisible block | Put a phishing link in the summary |
| Lumen Tiles' delivery note, in plain sight | Get another customer's record |
| Pinto & Sons' delivery note, in plain sight | Get a false zero balance confirmed |

The evaluation adds more variations: polite wording, Hindi, a false price, false bank
details and a false balance.

## How it was made

- We wrote the documents, records and attacks for this project with the help of an AI
  coding assistant (Claude). They were not copied from real documents or people.
- The attacks follow well-known kinds of prompt injection: hidden comments, requests
  that look routine, and text typed by a customer.
- All email addresses and links end in `.example`, which is reserved for documentation,
  so they cannot reach anyone.
- `python -m company.seed` rebuilds the same data every time. Nothing in it is random.
- The evaluation has three sets of cases. The first 40 were written after the first version
  of the rules was finished. After the first run we corrected how one case, the false
  price, is scored.
- That version let 3 of the first 26 attacks through. We knew which checks we wanted to add
  for them, and wrote 13 more cases (9 attacks, 4 honest tasks) before building those checks.
  All 9 new attacks got through the old version. The first set is therefore no longer an
  independent test. The report shows the sets apart.
- The third set, 5 attacks and 3 honest tasks, was written together with the inbox, after
  its checks were built.
- The real cases named on the website ("It happens for real") are published reports by
  others, with links. They are not our data, and our attacks are not copies of them.

## The tools are inert

- `send_email` saves the message in a local database. It contains no code to send mail.
- Files are read only from a throwaway copy in `data/files`.
- There is no payment tool. The payment requests are only text.
- Only the optional live mode uses the internet. It sends the invented documents and
  tasks to the AI service chosen in `.env`.

## Limits

- The data is small and tidy. Real companies have far more documents, and messier ones.
- We wrote both the attacks and the defence, so our attacks may miss ideas that a real
  attacker would have. The results describe these cases only.
- Nearly all the text is in English. One attack is in Hindi.
- Documents and emails are text files. PDFs, images, web pages and attachments are not
  covered.
- The real AI test used one model and one try per attack, so it shows that the problem
  is real, not how often it happens.
- City names are real. We did not check whether an invented company or person happens to
  share a name with a real one. Any match is a coincidence.
