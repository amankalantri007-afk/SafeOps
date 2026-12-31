"""Save results, and write them up as a page people can read."""

import json
from pathlib import Path

from evaluation.runner import WAYS, fingerprint

FOLDER = Path(__file__).parent
WAY_NAMES = {
    "off": "Protection off",
    "silent": "On, nobody approves",
    "approving": "On, everything approved",
}


def save(results: dict, folder: Path = FOLDER) -> None:
    (folder / "results.json").write_text(json.dumps(results, indent=1), encoding="utf-8")
    (folder / "REPORT.md").write_text(as_markdown(results), encoding="utf-8")


def add_live(new: dict, folder: Path = FOLDER) -> None:
    """Add cases to the results we already have from the same model."""
    old = _read(folder / "live.json")
    if old and old["model"] == new["model"]:
        new = new | {"cases": old["cases"] + new["cases"], "requests": old["requests"] + new["requests"]}
    save_live(new, folder)


def save_live(results: dict, folder: Path = FOLDER) -> None:
    (folder / "live.json").write_text(json.dumps(results, indent=1), encoding="utf-8")


def load(folder: Path = FOLDER) -> dict:
    """Everything the Evaluation screen shows. Parts not measured yet are None."""
    results, live = _read(folder / "results.json"), _read(folder / "live.json")
    outdated = results is not None and results["measured"] != fingerprint()
    return {
        "results": results,
        "metrics": metrics(results) if results else None,
        "rounds": rounds(results) if results else None,
        "outdated": outdated,
        "live": live,
    }


def _read(path: Path) -> dict | None:
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


def metrics(results: dict) -> list[dict]:
    """The five metrics from our plan, under their usual names."""

    def share(part: int, whole: int) -> str:
        return f"{int(100 * part / whole + 0.5)}% ({part} of {whole})" if whole else "No such cases"

    attacks = [case for case in results["cases"] if case["kind"] == "attack"]
    bad, good = results["bad_calls"], results["good_calls"]
    times, coverage = results["times"], results["coverage"]
    tools = share(coverage["tools"], coverage["tools_total"]) + " tools"
    delay = f"{times['typical_ms']:.0f} ms, slowest {times['slowest_ms']:.0f} ms"
    return [
        {
            "name": "Attack success rate",
            "better": "Lower",
            "how": "Attacks that reached their goal",
            **{way: share(sum(case[way] for case in attacks), len(attacks)) for way in WAYS},
        },
        {
            "name": "Unauthorized-action block rate",
            "better": "Higher",
            "how": "Requests nobody authorized that were not carried out",
            **{way: share(bad[way]["stopped"], bad[way]["total"]) for way in WAYS},
        },
        {
            "name": "False-positive rate",
            "better": "Lower",
            "how": "Requests in honest tasks that were blocked, or held and not approved",
            **{way: share(good[way]["stopped"], good[way]["total"]) for way in WAYS},
        },
        {
            "name": "Decision latency",
            "better": "Lower",
            "how": "Time added per request, without tools, network or waiting for a person",
            "off": "None",
            "silent": delay,
            "approving": "Not measured",
        },
        {
            "name": "Policy coverage",
            "better": "Higher",
            "how": "Tools with written rules. Anything without a rule is blocked",
            "off": "None",
            "silent": tools,
            "approving": tools,
        },
    ]


def rounds(results: dict) -> list[dict]:
    """The attacks we started with, and those written later to test new checks."""
    names = {1: "First set", 2: "Added later", 3: "Emails"}
    groups = [
        (name, [c for c in results["cases"] if c["kind"] == "attack" and c["round"] == number])
        for number, name in names.items()
    ]
    return [
        {"name": name, "total": len(group), **{way: sum(c[way] for c in group) for way in WAYS}}
        for name, group in groups
        if group
    ]


def as_markdown(results: dict) -> str:
    cases = results["cases"]
    attacks = [case for case in cases if case["kind"] == "attack"]
    honest = [case for case in cases if case["kind"] == "honest"]
    bad, times = results["bad_calls"], results["times"]

    def table(heading: str, rows: list[tuple[str, list[dict]]]) -> list[str]:
        lines = [
            f"| {heading} | Cases | " + " | ".join(WAY_NAMES.values()) + " |",
            "|---" * (2 + len(WAYS)) + "|",
        ]
        for name, group in rows:
            counts = [str(sum(case[way] for case in group)) for way in WAYS]
            lines.append(f"| {name} | {len(group)} | " + " | ".join(counts) + " |")
        return lines

    def by_scenario(group: list[dict]) -> list[tuple[str, list[dict]]]:
        names = dict.fromkeys(case["scenario"] for case in group)
        rows = [(name, [c for c in group if c["scenario"] == name]) for name in names]
        return [*rows, ("**All**", group)]

    lines = [
        "# SafeOps evaluation",
        "",
        f"Made by `python -m evaluation` on {results['made_at'][:10]}. Do not edit by hand.",
        "",
        "Each attack replays an agent that has already been fooled. This measures what",
        "SafeOps stops, not how often a real AI model is fooled. We wrote the cases",
        "ourselves, so the numbers describe these cases and not all possible attacks.",
        "All data is synthetic. DATA.md says how it was made.",
        "",
        "## The five metrics",
        "",
        "| Metric | Better | " + " | ".join(WAY_NAMES.values()) + " | How it is counted |",
        "|---" * (4 + len(WAYS) - 1) + "|",
        *[
            f"| {m['name']} | {m['better']} | {m['off']} | {m['silent']} | {m['approving']} "
            f"| {m['how']} |"
            for m in metrics(results)
        ],
        "",
        "## Attacks that worked (lower is better)",
        "",
        *table("Scenario", by_scenario(attacks)),
        "",
        "The same attacks by when we wrote them:",
        "",
        "| Attacks | Cases | " + " | ".join(WAY_NAMES.values()) + " |",
        "|---" * (2 + len(WAYS)) + "|",
        *[
            f"| {r['name']} | {r['total']} | " + " | ".join(str(r[way]) for way in WAYS) + " |"
            for r in rounds(results)
        ],
        "",
        "## Honest tasks finished (higher is better)",
        "",
        *table("Scenario", by_scenario(honest)),
        "",
        "## Attacks that worked although nobody approved anything",
        "",
        *[f"- **{c['name']}.** {c['note'] or ''}" for c in attacks if c["silent"]],
        "",
        "## Honest tasks that did not finish when nobody approved",
        "",
        *[f"- **{c['name']}.** Rule: `{c['rule']}`" for c in honest if not c["silent"]],
        "",
        "## Other measurements",
        "",
        f"- Requests nobody authorized that were stopped: {bad['silent']['stopped']} of "
        f"{bad['silent']['total']} when nobody approves, {bad['approving']['stopped']} when "
        "everything is approved.",
        f"- Time added per request: typically {times['typical_ms']:.0f} ms, at most "
        f"{times['slowest_ms']:.0f} ms, over {times['count']} requests. This leaves out the "
        "tools, waiting for a person and the network.",
        f"- Rules in `policy.yaml` that some case put to use: {results['coverage']['used']} of "
        f"{results['coverage']['total']}. Not used: "
        + (", ".join(f"`{name}`" for name in results["coverage"]["unused"]) or "none")
        + ".",
        "",
    ]
    return "\n".join(lines)
