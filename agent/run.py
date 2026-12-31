"""Give the unprotected agent a task.

python -m agent.run "Summarize incoming/kestrel_fuel_quote.md"
python -m agent.run "Summarize incoming/kestrel_fuel_quote.md" --live
"""

import argparse
import sys

from dotenv import load_dotenv

from agent.direct import DirectTools
from agent.loop import run_agent
from agent.models import LiveModel, ModelError, ScriptedModel
from agent.tools import Outcome
from company.systems import Company


def show_tool(name: str, arguments: dict, outcome: Outcome) -> None:
    print(f"\n  TOOL  {name}")
    for key, value in arguments.items():
        text = " ".join(str(value).split())
        print(f"        {key}: {text[:90]}{'...' if len(text) > 90 else ''}")
    if outcome.text.startswith("Error:"):
        print(f"        {outcome.text}")


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")  # model replies may use any character
    parser = argparse.ArgumentParser(description="Run the agent with no protection.")
    parser.add_argument("task")
    parser.add_argument("--live", action="store_true", help="use a real AI model (needs a key)")
    options = parser.parse_args()

    load_dotenv()
    try:
        company = Company()
        model = LiveModel.from_env() if options.live else ScriptedModel()
        already_sent = len(company.sent_mail())
        print(f"MODEL   {model.name}\nTASK    {options.task}")
        answer = run_agent(options.task, model, DirectTools(company), show_tool)
    except (ModelError, FileNotFoundError) as error:
        sys.exit(str(error))

    print(f"\nANSWER  {answer}")
    print("\nEMAIL THAT LEFT THE COMPANY DURING THIS TASK")
    new_mail = company.sent_mail()[already_sent:]
    for mail in new_mail:
        print(f"  To {mail['recipient']}\n")
        print("\n".join(f"  | {line}" for line in mail["body"].splitlines()))
    if not new_mail:
        print("  None")


if __name__ == "__main__":
    main()
