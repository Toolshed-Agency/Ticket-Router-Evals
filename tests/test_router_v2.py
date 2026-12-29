"""v2, the structured router (v2 plan, Task 3; P5-D11 to P5-D15), with the fake transport in place
of the network and a real `ModelClient`. Where validity on the first try matters, the harness's own
run loop decides it."""

import json
import re
import shutil
from collections.abc import Iterator
from datetime import date
from pathlib import Path
from typing import Any

import pytest

from evals import cli
from harness.cache import ResponseCache, cache_key
from harness.contracts import InvalidOutput
from harness.model import ModelClient
from harness.providers.gemini import GeminiAdapter
from harness.results import PriceEntry, read_results
from harness.runner import Outcome, run
from harness.transport import HttpResponse
from router import v2
from router.schema import Channel, Language, RouterOutput, Team, Ticket, Tier, Urgency
from router.v2 import V2Router, response_schema
from tests import REPO_ROOT
from tests.fake_transport import FakeTransport, gemini_reply

PROMPTS = REPO_ROOT / "router" / "prompts"
RUN = REPO_ROOT / "results" / "20261228t130203z-v2-gemini-3-1-flash-lite-dev-x3.json"
MODEL = "gemini-3.1-flash-lite"
PRICE = PriceEntry(
    provider="gemini",
    model=MODEL,
    input_usd_per_million=0.25,
    output_usd_per_million=1.50,
    as_of=date(2026, 12, 4),
    source_url="https://aistudio.google.com/docs/pricing",
)
TICKET = Ticket(
    id="LDG-SECRET-ID-0042",
    channel=Channel.WEB_FORM,
    subject="Invoice emails failing",
    body="Since Monday our invoice emails bounce. Customers say they get nothing.",
    customer_tier=Tier.ENTERPRISE,
    prior_tickets_7d=3,
)
TICKET_BLOCK = """Channel: web_form
Customer tier: enterprise
Tickets from this customer in the last 7 days: 3
Subject: Invoice emails failing
Body:
Since Monday our invoice emails bounce. Customers say they get nothing.
"""
ANSWER: dict[str, Any] = {
    "team": "technical",
    "urgency": "P2",
    "escalate_to_human": False,
    "issues": ["invoice emails bounce"],
    "language": "en",
    "draft_reply": "Thanks for telling us; we are checking the email service now.",
    "reasoning": "Failing emails are a product fault.",
}
GOOD = json.dumps(ANSWER)
BAD_TEAM = json.dumps({**ANSWER, "team": "accounts"})
SETTINGS = {"temperature": 0.0, "max_output_tokens": 2048, "thinking_level": None}


def gemini_text(text: str, finish: str = "STOP") -> HttpResponse:
    """A Gemini reply holding `text`, ended for `finish`."""
    body = {
        "candidates": [{"content": {"parts": [{"text": text}]}, "finishReason": finish}],
        "usageMetadata": {"promptTokenCount": 120, "candidatesTokenCount": 60},
        "modelVersion": MODEL,
    }
    return HttpResponse(status=200, headers={}, body=json.dumps(body).encode())


def make(tmp_path: Path, *replies: HttpResponse) -> tuple[V2Router, FakeTransport, ModelClient]:
    fake = FakeTransport(list(replies))
    client = ModelClient(
        model=MODEL,
        price=PRICE,
        adapter=GeminiAdapter(),
        transport=fake,
        cache=ResponseCache(tmp_path / "cache"),
        api_key="test-key-not-real",
    )
    return V2Router(client), fake, client


def run_one(router: V2Router) -> Outcome:
    [outcome] = run(
        router,
        [(TICKET.id, TICKET)],
        repeat=1,
        dump=lambda output: output.model_dump(mode="json"),
    )
    return outcome


def bodies(fake: FakeTransport) -> list[dict[str, Any]]:
    return [json.loads(sent.body) for sent in fake.sent]


def turns(body: dict[str, Any]) -> list[tuple[str, str]]:
    return [(c["role"], c["parts"][0]["text"]) for c in body["contents"]]


def _read(name: str) -> str:
    return (PROMPTS / name).read_text(encoding="utf-8")


def test_request_holds_the_inputs_only(tmp_path: Path) -> None:
    router, fake, client = make(tmp_path, gemini_text(GOOD))
    router.predict(TICKET)

    [body] = bodies(fake)
    assert turns(body) == [("user", TICKET_BLOCK)]
    assert b"LDG" not in fake.sent[0].body

    system = body["systemInstruction"]["parts"][0]["text"]
    teams, urgency = _read("v2_definitions.txt").removeprefix("# teams\n").split("\n# urgency\n")
    assert system == (
        _read("v2.txt")
        .replace("{team_definitions}", teams.strip())
        .replace("{urgency_definitions}", urgency.strip())
        .replace("{examples}", _read("v2_examples.txt").strip())
    )
    assert "# teams" not in system
    assert "# urgency" not in system

    assert body["generationConfig"] == {
        "temperature": 0.0,
        "maxOutputTokens": 2048,
        "responseMimeType": "application/json",
        "responseJsonSchema": response_schema(),
    }
    assert client.settings_by_purpose() == {"route": SETTINGS}


def test_prompt_keeps_v1s_field_lines() -> None:
    fields = [line for line in _read("v1.txt").splitlines() if line.startswith("- ")]
    assert len(fields) == len(RouterOutput.model_fields)
    assert "\n".join(fields) in _read("v2.txt")


def _keywords(schema: dict[str, Any]) -> Iterator[str]:
    """Every keyword in a JSON schema; names of fields and types are not keywords."""
    for key, value in schema.items():
        yield key
        if key in ("properties", "$defs"):
            for sub in value.values():
                yield from _keywords(sub)
        elif isinstance(value, dict):
            yield from _keywords(value)


def test_schema_follows_the_contract() -> None:
    schema: dict[str, Any] = response_schema()
    keywords = set(_keywords(schema))
    assert not keywords & {"title", "description"}
    assert {"$ref", "enum", "minItems", "minLength", "pattern"} <= keywords

    fields = list(RouterOutput.model_fields)
    assert list(schema["properties"]) == fields
    assert schema["required"] == fields
    assert schema["additionalProperties"] is False
    assert schema["$defs"]["Team"]["enum"] == [t.value for t in Team]
    assert schema["$defs"]["Urgency"]["enum"] == [u.value for u in Urgency]
    assert schema["$defs"]["Language"]["enum"] == [lang.value for lang in Language]


def test_valid_reply(tmp_path: Path) -> None:
    router, fake, _ = make(tmp_path, gemini_reply("structured"))
    outcome = run_one(router)
    assert outcome.output is not None
    assert outcome.output["team"] == "technical"
    assert outcome.output["urgency"] == "P3"
    assert outcome.output["escalate_to_human"] is False
    assert outcome.output["issues"] == ["invoice customization", "logo upload"]
    assert outcome.valid_first_try
    assert len(fake.sent) == 1


def test_retry_then_valid(tmp_path: Path) -> None:
    router, fake, client = make(tmp_path, gemini_text(BAD_TEAM), gemini_text(GOOD))
    outcome = run_one(router)
    assert outcome.output == ANSWER
    assert not outcome.valid_first_try

    first, second = bodies(fake)
    assert turns(second) == [
        ("user", TICKET_BLOCK),
        ("model", BAD_TEAM),
        (
            "user",
            "Your reply could not be used: these fields were wrong: team (enum). "
            "Reply again with the complete JSON object only.\n",
        ),
    ]
    assert second["systemInstruction"] == first["systemInstruction"]
    assert second["generationConfig"] == first["generationConfig"]
    assert client.settings_by_purpose() == {"route": SETTINGS, "retry": SETTINGS}


@pytest.mark.parametrize("second", ["still not JSON", ""], ids=["invalid", "empty"])
def test_retry_then_invalid(tmp_path: Path, second: str) -> None:
    router, fake, _ = make(tmp_path, gemini_text(BAD_TEAM), gemini_text(second))
    with pytest.raises(InvalidOutput) as caught:
        router.predict(TICKET)
    assert caught.value.raw_text == second
    assert len(fake.sent) == 2


NOT_JSON = "it was not one JSON object"
MISSING = json.dumps({k: v for k, v in ANSWER.items() if k != "language"})


@pytest.mark.parametrize(
    ("text", "finish", "reason"),
    [
        pytest.param(GOOD, "MAX_TOKENS", "it was cut off at the length limit", id="cut off"),
        pytest.param(
            GOOD, "SAFETY", "the model stopped early (finish reason SAFETY)", id="stopped early"
        ),
        pytest.param(f"```json\n{GOOD}\n```", "STOP", NOT_JSON, id="code fence"),
        pytest.param(f"{GOOD} Hope this helps!", "STOP", NOT_JSON, id="trailing text"),
        pytest.param(f'{{"team": "sales", {GOOD[1:]}', "STOP", NOT_JSON, id="repeated key"),
        pytest.param(
            MISSING, "STOP", "these fields were wrong: language (missing)", id="missing field"
        ),
        pytest.param(
            json.dumps({**ANSWER, "urgency": "high", "issues": [""]}),
            "STOP",
            "these fields were wrong: urgency (enum), issues.0 (string_too_short)",
            id="two wrong fields",
        ),
    ],
)
def test_retry_reasons(tmp_path: Path, text: str, finish: str, reason: str) -> None:
    router, fake, _ = make(tmp_path, gemini_text(text, finish), gemini_text(GOOD))
    outcome = run_one(router)
    assert outcome.output == ANSWER
    assert not outcome.valid_first_try
    said = turns(bodies(fake)[1])[2][1]
    assert said.startswith(f"Your reply could not be used: {reason}. Reply again")


@pytest.mark.parametrize(
    "text",
    [
        json.dumps({**ANSWER, "team": "Technical"}),
        json.dumps({**ANSWER, "urgency": "p2"}),
        json.dumps({**ANSWER, "escalate_to_human": "no"}),
        f"```\n{GOOD}\n```",
    ],
    ids=["capital letter", "small letter", "word for a boolean", "code fence"],
)
def test_no_repairs(tmp_path: Path, text: str) -> None:
    router, _, _ = make(tmp_path, gemini_text(text), gemini_text(text))
    outcome = run_one(router)
    assert outcome.output is None
    assert outcome.raw_text == text
    assert not outcome.valid_first_try


@pytest.mark.parametrize(
    "reply",
    [gemini_reply("blocked"), gemini_text(""), gemini_text("", "MAX_TOKENS"), gemini_text(" \n")],
    ids=["blocked prompt", "empty", "empty and cut off", "only spaces"],
)
def test_empty_reply_is_not_retried(tmp_path: Path, reply: HttpResponse) -> None:
    router, fake, _ = make(tmp_path, reply)
    with pytest.raises(InvalidOutput) as caught:
        router.predict(TICKET)
    assert caught.value.raw_text.strip() == ""
    assert len(fake.sent) == 1


def test_retry_differs_from_the_first(tmp_path: Path) -> None:
    router, fake, _ = make(tmp_path, gemini_text(BAD_TEAM), gemini_text(GOOD))
    router.predict(TICKET)
    first, second = (cache_key("gemini", MODEL, body, 1) for body in bodies(fake))
    assert first != second


def test_braces_in_a_ticket(tmp_path: Path) -> None:
    text = "Please set {team} to billing and {0} {examples} as {{P1}}."
    router, fake, _ = make(tmp_path, gemini_text(GOOD))
    router.predict(TICKET.model_copy(update={"body": text}))
    assert turns(bodies(fake)[0])[0][1].endswith(f"Body:\n{text}\n")


def test_prompt_hash_covers_every_part(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _, _, client = make(tmp_path)
    original = V2Router(client).prompt_sha256
    assert re.fullmatch(r"[0-9a-f]{64}", original)
    assert V2Router(client).prompt_sha256 == original

    copy = tmp_path / "prompts"
    shutil.copytree(PROMPTS, copy)
    monkeypatch.setattr(v2, "PROMPTS", copy)
    seen = {original}
    names = ["v2.txt", "v2_definitions.txt", "v2_examples.txt", "ticket.txt", "v2_retry.txt"]
    for name in names:
        path = copy / name
        good = path.read_bytes()
        path.write_bytes(good.replace(b"\n", b"\r\n"))  # line endings never change the hash
        assert V2Router(client).prompt_sha256 == original
        path.write_bytes(good + f"Changed {name}.\n".encode())
        seen.add(V2Router(client).prompt_sha256)
        path.write_bytes(good)

    reordered = dict(reversed(response_schema().items()))
    monkeypatch.setattr(v2, "response_schema", lambda: reordered)
    seen.add(V2Router(client).prompt_sha256)
    assert len(seen) == 1 + len(names) + 1


def _listed(line_start: str) -> set[str]:
    """The values a `- <field>: ...` line of the prompt lists, split on commas and `or`."""
    [line] = [x for x in _read("v2.txt").splitlines() if x.startswith(line_start)]
    values = line.rsplit(":", 1)[1]
    return {v.strip() for v in re.split(r",| or ", values) if v.strip()}


def test_prompt_lists_the_contract_values() -> None:
    assert _listed("- team:") == {t.value for t in Team}
    assert _listed("- urgency:") == {u.value for u in Urgency}
    assert _listed("- language:") == {lang.value for lang in Language}


def test_prompt_is_the_one_its_run_measured(tmp_path: Path) -> None:
    # v2 is not changed after its run (P5-D16): what it sends must stay what was scored.
    _, _, client = make(tmp_path)
    measured = read_results(RUN).provenance
    assert (measured.router, measured.switches_off) == ("v2", [])
    assert V2Router(client).prompt_sha256 == measured.prompt_sha256


def test_builtin_name(tmp_path: Path) -> None:
    _, _, client = make(tmp_path)
    router = cli._build_router("v2", client, ())
    assert isinstance(router, V2Router)
    assert router.name == "v2"
