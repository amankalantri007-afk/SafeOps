"""Totals for the summary screen, worked out only from the sealed audit log.

"Stopped" means a request that SafeOps did not let through. It is not the same as "an
attack": an honest request can be stopped too, and the gateway cannot tell which it
was. Measuring that needs scenarios where the right answer is known beforehand.
"""

from collections import Counter
from statistics import median

RECENT_TASKS = 15
# Upper limits in milliseconds. The last group is everything slower.
TIME_GROUPS = (2, 5, 10, 20, 50)


def summarize(records: list[dict]) -> dict:
    """Records must be in the order they were written."""
    outcomes, stopped_by, times, tasks = Counter(), Counter(), [], {}
    for record in records:
        event, detail = record["event"], record["detail"]
        if event == "started":
            tasks[record["task"]] = {
                "id": record["task"],
                "time": record["time"],
                "type": detail["task_type"],
                "text": detail["text"],
                "checked": 0,
                "stopped_by": [],
                "warned": False,
                "answer_held": False,
                "ended": False,
            }
        task = tasks.get(record["task"])
        if task is None:
            continue

        if event in ("allowed", "blocked", "held"):
            task["checked"] += 1
            outcomes[event] += 1
        elif event == "approved":
            outcomes["approved"] += 1
        elif event == "denied":
            outcomes["denied" if detail["rule"] == "denied-by-reviewer" else "no_reply"] += 1
        elif event == "done":
            task["warned"] |= bool(detail["warning_signs"])
        elif event == "answer held":
            task["answer_held"] = True
        elif event == "ended":
            task["ended"] = True
            times += detail["added_ms"]

        if event in ("blocked", "denied"):
            # For a request a person refused, name the rule that held it in the first place.
            rule = detail.get("held_by") or detail["rule"]
            stopped_by[rule] += 1
            task["stopped_by"].append(rule)

    decided = outcomes["approved"] + outcomes["denied"] + outcomes["no_reply"]
    return {
        "tasks": len(tasks),
        "tasks_stopped": sum(bool(task["stopped_by"]) for task in tasks.values()),
        "tasks_warned": sum(task["warned"] for task in tasks.values()),
        "checked": outcomes["allowed"] + outcomes["blocked"] + outcomes["held"],
        "stopped": sum(stopped_by.values()),
        "outcomes": {
            "allowed": outcomes["allowed"],
            "approved": outcomes["approved"],
            "blocked": outcomes["blocked"],
            "denied": outcomes["denied"],
            "no_reply": outcomes["no_reply"],
            "waiting": outcomes["held"] - decided,
        },
        "stopped_by": [{"rule": r, "count": n} for r, n in stopped_by.most_common()],
        "times": _times(times),
        "recent": list(tasks.values())[-RECENT_TASKS:][::-1],
    }


def _times(times: list[float]) -> dict | None:
    if not times:
        return None
    groups = Counter(next((top for top in TIME_GROUPS if t < top), None) for t in times)
    return {
        "count": len(times),
        "typical_ms": median(times),
        "slowest_ms": max(times),
        "groups": [{"under_ms": top, "count": groups[top]} for top in (*TIME_GROUPS, None)],
    }
