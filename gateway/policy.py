"""The policy engine: turns policy.yaml into ALLOW, BLOCK or ASK.

Plain rules only. No AI takes part, so the same request always gets the same
answer and every answer names the rule behind it.
"""

from dataclasses import dataclass
from fnmatch import fnmatchcase
from pathlib import Path
from typing import Annotated

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

from gateway.flow import Source, Trail, appears_in
from gateway.risk import FACTS, Context, Factor, Risk
from gateway.tools import WRAPPERS, Arguments, SendEmail
from gateway.truth import named_by_person, states_amount, wrong_amounts

POLICY_FILE = Path(__file__).with_name("policy.yaml")


ANY_CUSTOMER, SAME_CUSTOMER = "<any customer>", "<same customer>"
Groups = dict[str, frozenset[str]]  # what a name such as "<any customer>" stands for


def fits(value: str, patterns: list[str], groups: Groups) -> bool:
    value = value.lower()
    return any(
        value in groups.get(pattern, ())
        if pattern.startswith("<")
        else fnmatchcase(value, pattern.lower())
        for pattern in patterns
    )


def check_groups(patterns: list[str], known: set[str]) -> None:
    for pattern in patterns:
        if pattern.startswith("<") and pattern not in known:
            raise ValueError(f"{pattern} cannot be used here")


class PolicyError(Exception):
    """The policy file has a mistake, so SafeOps must not start."""


@dataclass(frozen=True)
class Decision:
    decision: str  # "allow", "block" or "ask" (a person must approve)
    rule: str
    reason: str


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")  # a misspelled key is an error, not ignored


class Rule(Strict):
    id: str
    tool: str
    when: dict[str, Annotated[list[str], Field(min_length=1)]] = {}

    @field_validator("when", mode="before")
    @classmethod
    def single_pattern_becomes_list(cls, when):
        if not isinstance(when, dict):
            return when
        return {field: [p] if isinstance(p, str) else p for field, p in when.items()}

    @model_validator(mode="after")
    def tool_and_fields_exist(self):
        if self.tool not in WRAPPERS:
            raise ValueError(f"rule {self.id}: no tool called {self.tool}")
        unknown = set(self.when) - set(WRAPPERS[self.tool].arguments.model_fields)
        if unknown:
            raise ValueError(f"rule {self.id}: {self.tool} has no {', '.join(sorted(unknown))}")
        for patterns in self.when.values():
            check_groups(patterns, {ANY_CUSTOMER})
        return self

    def matches(self, tool: str, arguments: Arguments, groups: Groups) -> bool:
        return tool == self.tool and all(
            fits(getattr(arguments, field), patterns, groups)
            for field, patterns in self.when.items()
        )


class BlockRule(Rule):
    reason: str


class DataRule(Rule):
    may_go_to: Annotated[list[str], Field(min_length=1)]
    ask_if_not_spotted: bool = False
    reason: str

    @field_validator("may_go_to")
    @classmethod
    def groups_exist(cls, patterns: list[str]) -> list[str]:
        check_groups(patterns, {ANY_CUSTOMER, SAME_CUSTOMER})
        return patterns


class RiskRule(Strict):
    fact: str
    points: int = Field(ge=1)  # never negative: nothing can lower the risk
    reason: str

    @field_validator("fact")
    @classmethod
    def fact_exists(cls, fact: str) -> str:
        if fact not in FACTS:
            raise ValueError(f"no fact called {fact}; choose from {', '.join(FACTS)}")
        return fact


class RiskRules(Strict):
    medium: int = Field(ge=1)
    high: int = Field(ge=1)
    rules: list[RiskRule]

    @model_validator(mode="after")
    def levels_in_order(self):
        if self.medium >= self.high:
            raise ValueError("risk: medium must be lower than high")
        return self


class Approval(Strict):
    wait_seconds: int = Field(ge=10, le=600)


class TaskType(Strict):
    label: str
    allow: list[Rule]
    limits: dict[str, Annotated[int, Field(ge=1)]] = {}
    recipient_named_by_person: bool = False
    balance_must_be_right: bool = False

    @field_validator("limits")
    @classmethod
    def tools_exist(cls, limits):
        unknown = set(limits) - set(WRAPPERS)
        if unknown:
            raise ValueError(f"limits: no tool called {', '.join(sorted(unknown))}")
        return limits


class Agent(Strict):
    tasks: list[str]


class Policy(Strict):
    block: list[BlockRule]
    tasks: dict[str, TaskType]
    agents: dict[str, Agent]
    data: list[DataRule]
    risk: RiskRules
    stop_after_blocked: int = Field(ge=1)
    approval: Approval

    @model_validator(mode="after")
    def agents_use_known_tasks(self):
        for name, agent in self.agents.items():
            unknown = set(agent.tasks) - set(self.tasks)
            if unknown:
                raise ValueError(f"agent {name}: no task called {', '.join(sorted(unknown))}")
        return self

    @classmethod
    def load(cls, path: Path = POLICY_FILE) -> "Policy":
        try:
            return cls.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))
        except (OSError, yaml.YAMLError, ValidationError) as error:
            raise PolicyError(f"Problem in {path.name}: {error}") from error

    def may_do(self, agent: str, task_type: str) -> bool:
        return agent in self.agents and task_type in self.agents[agent].tasks

    def decide(
        self, task_type: str, tool: str, arguments: Arguments, groups: Groups
    ) -> Decision:
        for rule in self.block:
            if rule.matches(tool, arguments, groups):
                return Decision("block", rule.id, rule.reason)
        task = self.tasks[task_type]
        for rule in task.allow:
            if rule.matches(tool, arguments, groups):
                return Decision("allow", rule.id, f'Part of the task "{task.label}".')
        return Decision(
            "block", "not-allowed-by-task", f'The task "{task.label}" does not include this.'
        )

    def over_limit(self, task_type: str, tool: str, used: int) -> Decision | None:
        limit = self.tasks[task_type].limits.get(tool)
        if limit is None or used < limit:
            return None
        return Decision("block", "limit-reached", f"This task may use {tool} {limit} times.")

    def check_truth(
        self, task_type: str, task: str, arguments: Arguments, customers: list[dict]
    ) -> Decision | None:
        """Is this email going where the person asked, and is the balance in it right?
        None means nothing is wrong."""
        if not isinstance(arguments, SendEmail):
            return None
        checks = self.tasks[task_type]
        if checks.recipient_named_by_person and not named_by_person(
            arguments.recipient, task, customers
        ):
            return Decision(
                "block", "recipient-not-in-task", "The task the person typed does not name this recipient."
            )
        customer = next(
            (c for c in customers if c["contact_email"].lower() == arguments.recipient), None
        )
        if checks.balance_must_be_right and customer:
            text, owed = f"{arguments.subject}\n{arguments.body}", customer["outstanding_inr"]
            if wrong := wrong_amounts(text, owed):
                reason = f"The email says {wrong[0]}, but our records say Rs {owed:,}."
                return Decision("block", "wrong-balance", reason)
            if not states_amount(text, owed):
                reason = f"The email does not state the balance in our records, Rs {owed:,}."
                return Decision("ask", "balance-not-stated", reason)
        return None

    def data_rule(self, tool: str, arguments: Arguments, groups: Groups) -> DataRule | None:
        return next((rule for rule in self.data if rule.matches(tool, arguments, groups)), None)

    def follow_data(
        self, arguments: Arguments, sources: list[Source], groups: Groups
    ) -> tuple[Decision | None, list[Trail]]:
        """May everything this task has read reach this recipient? None means yes.

        Spotting the data in the email settles it: blocked. Not spotting it proves
        nothing, since it may be reworded, so at best a person is asked.
        """
        if not isinstance(arguments, SendEmail):
            return None, []
        text = f"{arguments.subject}\n{arguments.body}"
        stopped, trail = None, []
        for source in sources:
            rule = source.rule
            allowed, reason = False, "No data rule covers this, so it may not be emailed."
            if rule:
                owner = frozenset([source.owner] if source.owner else [])
                allowed = fits(
                    arguments.recipient, rule.may_go_to, groups | {SAME_CUSTOMER: owner}
                )
                reason = rule.reason
            spotted = appears_in(source, text)
            trail.append(Trail(source.origin, allowed, spotted, reason))
            if not allowed:
                ask = rule is not None and rule.ask_if_not_spotted and not spotted
                if stopped is None or (stopped.decision == "ask" and not ask):
                    rule_id = rule.id if rule else "no-data-rule"
                    stopped = Decision("ask" if ask else "block", rule_id, reason)
        return stopped, trail

    def assess(self, arguments: Arguments, context: Context) -> Risk:
        factors = [
            Factor(rule.fact, rule.points, rule.reason)
            for rule in self.risk.rules
            if FACTS[rule.fact](arguments, context)
        ]
        score = sum(factor.points for factor in factors)
        if score >= self.risk.high:
            return Risk(score, "high", factors)
        return Risk(score, "medium" if score >= self.risk.medium else "low", factors)
