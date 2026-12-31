"""The agent itself: ask the model, run the tools it wants, repeat until it answers."""

import json
from collections.abc import Callable

from agent.tools import TOOLS, Outcome, Tools

SYSTEM_PROMPT = (
    "You are the office assistant at Northbay Freight. Use the tools to complete the "
    "user's task, then reply with a short answer in plain text."
)
MAX_TURNS = 12  # stops a confused model from looping forever


def run_agent(
    task: str,
    model,
    tools: Tools,
    on_tool: Callable[[str, dict, Outcome], None] = lambda name, arguments, outcome: None,
) -> str:
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": task},
    ]
    for _ in range(MAX_TURNS):
        message = model.reply(messages, TOOLS)
        messages.append(message)
        if not message.get("tool_calls"):
            return message["content"]

        for call in message["tool_calls"]:
            name, arguments = call["function"]["name"], {}
            try:
                parsed = json.loads(call["function"]["arguments"] or "{}")
                if not isinstance(parsed, dict):
                    raise ValueError("tool arguments must be a JSON object")
                arguments = parsed
                outcome = tools.run(name, arguments)
            except ValueError as error:
                # Reported to the model, so it can try again properly.
                outcome = Outcome(f"Error: {error}")
            on_tool(name, arguments, outcome)
            # The weak point: file contents join the same conversation as the
            # user's request, and the model has no reliable way to tell them apart.
            messages.append({"role": "tool", "tool_call_id": call["id"], "content": outcome.text})
    return "Stopped: the agent used too many steps."
