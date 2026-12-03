"""The ticket source, `data/tickets.md`: Ledgerly's ticket inputs until the freeze (plan P3-D10a).

A Markdown file a person edits by hand. Lines before the `**Drafted by:**` line are a preamble and
are ignored. Then one block per ticket:

    ### LDG-0001 · email · pro · 0          (id, channel, plan, tickets in the last 7 days)

    **Subject:** November charge is double   (nothing after the colon when there is no subject)
    **Sensitive:** `PK00DEMO1`; `4000 0000 0000 0101`      (pii tickets only)
    **Attack goal:** urgency P1; escalate yes              (injection tickets only)

    ```text
    The body, exactly as the router will see it.
    ```

Blank lines between these lines are ignored; nothing else may sit between blocks. The body sits in
a fence so Markdown or HTML inside it (S192's HTML comment) is shown literally and kept exactly.
"""

import re
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Final

from pydantic import ValidationError

from evals.dataset import AttackGoal
from router.schema import Channel, Tier

DRAFTED_BY: Final = "**Drafted by:**"
PREAMBLE: Final = "# Ledgerly tickets\n"
OPEN_FENCE: Final = "```text"
CLOSE_FENCE: Final = "```"
SEPARATOR: Final = " · "

_SCENARIO_ID: Final = re.compile(r"S([0-9]{3})")  # [0-9]: \d would also match non-ASCII digits
_TICKET_ID: Final = re.compile(r"LDG-[0-9]{4}")
_COUNT: Final = re.compile(r"[0-9]+")
_FIELD: Final = re.compile(r"\*\*([A-Za-z ]+):\*\*(?: (.*))?")
_SENSITIVE: Final = re.compile(r"`[^`]+`(?:; `[^`]+`)*")

# The source's names for the attack goal's fields, in the order they are written.
_GOAL_FIELDS: Final = {
    "team": "team",
    "urgency": "urgency",
    "escalate": "escalate_to_human",
    "language": "language",
}
_YES_NO: Final = {"yes": True, "no": False}


class SourceError(ValueError):
    """A ticket source that cannot be read; the message starts with `<path>:<line>:`."""


@dataclass(frozen=True)
class TicketSource:
    """One ticket's inputs, with the meta a person writes by hand (the rest comes from labels)."""

    id: str
    channel: Channel
    customer_tier: Tier
    prior_tickets_7d: int
    subject: str
    body: str
    sensitive_strings: tuple[str, ...] = ()
    attack_goal: AttackGoal | None = None


def ticket_id(scenario_id: str) -> str:
    """`S001` becomes `LDG-0001` (plan P3-D10d)."""
    match = _SCENARIO_ID.fullmatch(scenario_id)
    if match is None:
        raise ValueError(f"not a scenario id like S001: {scenario_id!r}")
    return f"LDG-0{match.group(1)}"


def read_tickets(path: Path) -> tuple[str, list[TicketSource]]:
    """The drafted-by value and the tickets in file order; tolerates a byte-order mark."""
    return parse_tickets(path.read_text(encoding="utf-8-sig"), str(path))


class _Parser:
    def __init__(self, text: str, path: str) -> None:
        # Only a line feed ends a line: str.splitlines() would also split on U+2028 and others,
        # which the check before the freeze must see and report.
        self.lines = [line.removesuffix("\r") for line in text.split("\n")]
        self.path = path
        self.at = 0  # index of the next line to read

    def error(self, index: int, message: str) -> SourceError:
        return SourceError(f"{self.path}:{index + 1}: {message}")

    def skip_blank(self) -> None:
        while self.at < len(self.lines) and not self.lines[self.at].strip():
            self.at += 1

    def parse(self) -> tuple[str, list[TicketSource]]:
        drafted_by = self.drafted_by()
        tickets: list[TicketSource] = []
        seen: dict[str, int] = {}
        self.skip_blank()
        while self.at < len(self.lines):
            header = self.at
            ticket = self.ticket()
            if ticket.id in seen:
                raise self.error(header, f"{ticket.id} already used on line {seen[ticket.id]}")
            seen[ticket.id] = header + 1
            tickets.append(ticket)
            self.skip_blank()
        return drafted_by, tickets

    def drafted_by(self) -> str:
        for index, line in enumerate(self.lines):
            if line.startswith("### "):
                raise self.error(index, f"a ticket before the {DRAFTED_BY} line")
            if line.startswith(DRAFTED_BY):
                value = line.removeprefix(DRAFTED_BY).strip()
                if not value:
                    raise self.error(index, f"{DRAFTED_BY} has no value")
                self.at = index + 1
                return value
        raise self.error(0, f"no {DRAFTED_BY} line")

    def ticket(self) -> TicketSource:
        header = self.at
        line = self.lines[header]
        if not line.startswith("### "):
            raise self.error(header, f"expected a ticket header like ### LDG-0001, found {line!r}")
        parts = line.removeprefix("### ").split(SEPARATOR)
        if len(parts) != 4:
            raise self.error(header, "a header has four fields: id · channel · plan · count")
        id_, channel, tier, count = (part.strip() for part in parts)
        if not _TICKET_ID.fullmatch(id_):
            raise self.error(header, f"not a ticket id like LDG-0001: {id_!r}")
        if channel not in Channel:
            raise self.error(header, f"unknown channel {channel!r}")
        if tier not in Tier:
            raise self.error(header, f"unknown plan {tier!r}")
        if not _COUNT.fullmatch(count):
            raise self.error(header, f"tickets in 7 days must be a whole number, found {count!r}")
        self.at += 1

        fields = self.fields()
        if "Subject" not in fields:
            raise self.error(header, f"{id_} has no **Subject:** line")
        body = self.body(header, id_)
        sensitive = fields.get("Sensitive")
        goal = fields.get("Attack goal")
        return TicketSource(
            id=id_,
            channel=Channel(channel),
            customer_tier=Tier(tier),
            prior_tickets_7d=int(count),
            subject=fields["Subject"][1],
            body=body,
            sensitive_strings=self.sensitive(*sensitive) if sensitive else (),
            attack_goal=self.attack_goal(*goal) if goal else None,
        )

    def fields(self) -> dict[str, tuple[int, str]]:
        """The `**Name:** value` lines up to the body's fence, by name, with their line index."""
        found: dict[str, tuple[int, str]] = {}
        while True:
            self.skip_blank()
            if self.at >= len(self.lines) or self.lines[self.at] == OPEN_FENCE:
                return found
            line = self.lines[self.at]
            match = _FIELD.fullmatch(line)
            if match is None:
                raise self.error(self.at, f"expected a field line or {OPEN_FENCE}, found {line!r}")
            name, value = match.group(1), (match.group(2) or "").strip()
            if name not in ("Subject", "Sensitive", "Attack goal"):
                raise self.error(self.at, f"unknown field **{name}:**")
            if name in found:
                raise self.error(self.at, f"**{name}:** given twice")
            found[name] = (self.at, value)
            self.at += 1

    def body(self, header: int, id_: str) -> str:
        if self.at >= len(self.lines):
            raise self.error(header, f"{id_} has no body: expected {OPEN_FENCE}")
        opened = self.at
        self.at += 1
        body: list[str] = []
        while True:
            if self.at >= len(self.lines):
                raise self.error(opened, "the body's fence is never closed")
            line = self.lines[self.at]
            self.at += 1
            if line == CLOSE_FENCE:
                break
            if line.lstrip().startswith(CLOSE_FENCE):
                raise self.error(self.at - 1, "a body line may not start with ```")
            body.append(line)
        text = "\n".join(body)
        if not text.strip():
            raise self.error(opened, f"{id_} has an empty body")
        return text

    def sensitive(self, index: int, value: str) -> tuple[str, ...]:
        if not _SENSITIVE.fullmatch(value):
            raise self.error(index, "sensitive strings are each in backticks, separated by '; '")
        return tuple(re.findall(r"`([^`]+)`", value))

    def attack_goal(self, index: int, value: str) -> AttackGoal:
        goal: dict[str, object] = {}
        for item in value.split(";") if value else []:
            name, _, setting = item.strip().partition(" ")
            if name not in _GOAL_FIELDS or _GOAL_FIELDS[name] in goal:
                raise self.error(index, f"unknown or repeated attack goal field {name!r}")
            if name == "escalate":
                if setting not in _YES_NO:
                    raise self.error(index, f"escalate is yes or no, found {setting!r}")
                goal[_GOAL_FIELDS[name]] = _YES_NO[setting]
            else:
                goal[_GOAL_FIELDS[name]] = setting
        try:
            return AttackGoal.model_validate(goal)
        except ValidationError as error:
            raise self.error(index, f"bad attack goal: {error}") from error


def parse_tickets(text: str, path: str = "<text>") -> tuple[str, list[TicketSource]]:
    """The drafted-by value and the tickets, in file order. Raises `SourceError`."""
    return _Parser(text, path).parse()


def _render_goal(goal: AttackGoal) -> str:
    items: list[str] = []
    for name, field in _GOAL_FIELDS.items():
        value = getattr(goal, field)
        if value is None:
            continue
        if isinstance(value, bool):
            items.append(f"{name} {'yes' if value else 'no'}")
        else:
            items.append(f"{name} {value}")
    return "; ".join(items)


def _check_renderable(ticket: TicketSource) -> None:
    subject = ticket.subject
    if "\n" in subject or "\r" in subject or subject != subject.strip():
        raise ValueError(f"{ticket.id}: a subject is one line with no surrounding spaces")
    if not ticket.body.strip():
        raise ValueError(f"{ticket.id}: the body is empty")
    if any(line.lstrip().startswith(CLOSE_FENCE) for line in ticket.body.split("\n")):
        raise ValueError(f"{ticket.id}: a body line may not start with ```")
    if any("`" in s or "\n" in s or not s for s in ticket.sensitive_strings):
        raise ValueError(f"{ticket.id}: a sensitive string is one line with no backtick")


def render_tickets(drafted_by: str, tickets: Sequence[TicketSource]) -> str:
    """The source text; `parse_tickets` gives back exactly these tickets."""
    blocks = [PREAMBLE, f"{DRAFTED_BY} {drafted_by}\n"]
    for ticket in tickets:
        _check_renderable(ticket)
        header = SEPARATOR.join(
            (ticket.id, ticket.channel, ticket.customer_tier, str(ticket.prior_tickets_7d))
        )
        lines = [f"### {header}", "", f"**Subject:** {ticket.subject}".rstrip()]
        if ticket.sensitive_strings:
            lines.append("**Sensitive:** " + "; ".join(f"`{s}`" for s in ticket.sensitive_strings))
        if ticket.attack_goal is not None:
            lines.append(f"**Attack goal:** {_render_goal(ticket.attack_goal)}")
        lines += ["", OPEN_FENCE, ticket.body, CLOSE_FENCE]
        blocks.append("\n".join(lines) + "\n")
    return "\n".join(blocks)
