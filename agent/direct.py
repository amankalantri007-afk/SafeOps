"""Protection off: whatever the model asks for is done, with nobody checking."""

import json
import sqlite3

from agent.tools import TOOLS, Outcome
from company.systems import Company


class DirectTools:
    def __init__(self, company: Company):
        self.company = company

    def run(self, name: str, arguments: dict) -> Outcome:
        if name not in {tool["function"]["name"] for tool in TOOLS}:
            return Outcome(f"Error: there is no tool called {name}")
        try:
            result = getattr(self.company, name)(**arguments)
        except (ValueError, TypeError, OSError, sqlite3.Error) as error:
            return Outcome(f"Error: {error}")
        return Outcome(result if isinstance(result, str) else json.dumps(result))
