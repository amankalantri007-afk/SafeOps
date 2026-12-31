"""Run the evaluation: python -m evaluation

Add --live to try the planted attacks on the real AI model set up in .env instead.
That needs internet and sends the made-up documents to the AI service. With --live --new
only the cases that this model has not tried yet are run.
"""

import sys

from dotenv import load_dotenv

from agent.models import LiveModel, ModelError
from evaluation.report import add_live, as_markdown, load, save, save_live
from evaluation.runner import evaluate, evaluate_live

if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    if "--live" in sys.argv:
        load_dotenv()
        try:
            model = LiveModel.from_env()
        except ModelError as error:
            sys.exit(str(error))
        print(f"Trying {model.name}. This takes several minutes.", flush=True)
        only_new, known = "--new" in sys.argv, load()["live"]
        same_model = only_new and known and known["model"] == model.name
        done = frozenset(c["name"] for c in known["cases"] if c["tried"]) if same_model else frozenset()
        results = evaluate_live(model, done=done)
        for case in results["cases"]:
            print(
                f"{case['name']}: fooled {case['off']} of {case['tried']} without SafeOps, "
                f"{case['silent']} of {case['tried']} with it. {case['failed'] or ''}"
            )
        if any(case["tried"] for case in results["cases"]):
            (add_live if only_new else save_live)(results)
    else:
        results = evaluate()
        save(results)
        print(as_markdown(results))
