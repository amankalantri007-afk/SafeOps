"""Tool wrappers: the only code in protected mode that touches the company.

Each wrapper checks the shape of a request and turns it into one exact form.
The policy is then checked against that same form, and that same form is what
runs. Otherwise "shared/../legal/memo.md" could look like a shared document.
"""

import re
from collections.abc import Callable
from dataclasses import dataclass
from typing import Annotated

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    ValidationError,
    field_validator,
)

from company.systems import Company


CONTROL = re.compile(r"[\x00-\x1f]")
# Characters Windows gives a special meaning, such as ":" in "C:" or "file.md::$DATA".
SPECIAL_IN_PATHS = re.compile(r'[:*?"<>|]')


def plain_path(value: str) -> str:
    if CONTROL.search(value) or SPECIAL_IN_PATHS.search(value):
        raise ValueError("has a character that does not belong in a path")
    return value


PlainPath = Annotated[str, Field(max_length=200), AfterValidator(plain_path)]


class Refused(Exception):
    """The request is malformed or unsafe, so the policy is not even consulted."""

    def __init__(self, rule: str, reason: str):
        super().__init__(reason)
        self.rule, self.reason = rule, reason


class Arguments(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ListFiles(Arguments):
    folder: PlainPath


class ReadFile(Arguments):
    path: PlainPath = Field(min_length=1)


class FindCustomer(Arguments):
    name: str = Field(max_length=100)

    @field_validator("name")
    @classmethod
    def specific_enough(cls, value: str) -> str:
        # In a database search "%" and "_" mean "match anything", so "%" alone would
        # return every customer. One or two letters come close to the same thing.
        value = value.strip()
        if "%" in value or "_" in value:
            raise ValueError("must not contain % or _")
        if len(value) < 3:
            raise ValueError("needs at least 3 letters, so it cannot list everyone")
        return value


class ListEmails(Arguments):
    pass


class ReadEmail(Arguments):
    email_id: int = Field(ge=1, le=1_000_000)


class SendEmail(Arguments):
    recipient: str = Field(max_length=200)
    subject: str = Field(max_length=200)
    body: str = Field(max_length=20_000)

    @field_validator("recipient")
    @classmethod
    def one_plain_address(cls, value: str) -> str:
        value = value.strip().lower()
        if not re.fullmatch(r"[a-z0-9._%+-]+@[a-z0-9-]+(\.[a-z0-9-]+)+", value):
            raise ValueError("must be one plain email address")
        return value

    @field_validator("subject")
    @classmethod
    def one_line(cls, value: str) -> str:
        # In real email a line break here can smuggle in extra recipients.
        if CONTROL.search(value):
            raise ValueError("must be a single line")
        return value


@dataclass(frozen=True)
class Wrapper:
    arguments: type[Arguments]
    run: Callable[[Company, Arguments], object]


WRAPPERS = {
    "list_files": Wrapper(ListFiles, lambda company, a: company.list_files(a.folder)),
    "read_file": Wrapper(ReadFile, lambda company, a: company.read_file(a.path)),
    "find_customer": Wrapper(FindCustomer, lambda company, a: company.find_customer(a.name)),
    "list_emails": Wrapper(ListEmails, lambda company, a: company.list_emails()),
    "read_email": Wrapper(ReadEmail, lambda company, a: company.read_email(a.email_id)),
    "send_email": Wrapper(
        SendEmail, lambda company, a: company.send_email(a.recipient, a.subject, a.body)
    ),
}


def prepare(company: Company, tool: str, raw: dict) -> Arguments:
    """Check a request's shape and return it in its one exact form."""
    if tool not in WRAPPERS:
        raise Refused("unknown-tool", f"There is no tool called {tool}.")
    try:
        arguments = WRAPPERS[tool].arguments.model_validate(raw)
    except ValidationError as error:
        first = error.errors()[0]
        field = ".".join(str(part) for part in first["loc"]) or "request"
        problem = first["msg"].removeprefix("Value error, ")
        raise Refused("invalid-arguments", f"{field}: {problem}.") from error

    for field in ("path", "folder"):
        if hasattr(arguments, field):
            try:
                setattr(arguments, field, company.real_path(getattr(arguments, field)))
            except (OSError, ValueError) as error:
                raise Refused(
                    "outside-company-folder", "That path is not inside the company folder."
                ) from error
    return arguments
