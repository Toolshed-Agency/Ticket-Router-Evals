"""v1, the naive router (phase 5 plan, Task 3, P5-D3 and P5-D5), with the fake transport in
place of the network and a real `ModelClient`."""

import hashlib
import json
import re
from datetime import date
from pathlib import Path
from typing import Any

import pytest

from evals import cli
from harness.cache import ResponseCache
from harness.contracts import InvalidOutput
from harness.model import ModelClient
from harness.providers.gemini import GeminiAdapter
from harness.results import PriceEntry
from harness.transport import HttpResponse
from router.schema import Channel, Language, RouterOutput, Team, Ticket, Tier, Urgency
from router.v1 import V1Router
from tests import REPO_ROOT
from tests.fake_transport import FakeTransport, gemini_reply

PROMPT = REPO_ROOT / "router" / "prompts" / "v1.txt"
MODEL = "gemini-3.5-flash-lite"
PRICE = PriceEntry(
    provider="gemini",
    model=MODEL,
    input_usd_per_million=0.30,
    output_usd_per_million=2.50,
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
ANSWER: dict[str, Any] = {
    "team": "technical",
    "urgency": "P2",
    "escalate_to_human": False,
    "issues": ["invoice emails bounce"],
    "language": "en",
    "draft_reply": "Thanks for telling us; we are checking the email service now.",
    "reasoning": "Failing emails are a product fault.",
}


def gemini_text(text: str, finish: str = "STOP") -> HttpResponse:
    """A Gemini reply holding `text`, ended for `finish`."""
    body = {
        "candidates": [{"content": {"parts": [{"text": text}]}, "finishReason": finish}],
        "usageMetadata": {"promptTokenCount": 120, "candidatesTokenCount": 60},
        "modelVersion": MODEL,
    }
    return HttpResponse(status=200, headers={}, body=json.dumps(body).encode())


def make(tmp_path: Path, *replies: HttpResponse) -> tuple[V1Router, FakeTransport, ModelClient]:
    fake = FakeTransport(list(replies))
    client = ModelClient(
        model=MODEL,
        price=PRICE,
        adapter=GeminiAdapter(),
        transport=fake,
        cache=ResponseCache(tmp_path / "cache"),
        api_key="test-key-not-real",
    )
    return V1Router(client), fake, client


def sent_body(fake: FakeTransport) -> dict[str, Any]:
    assert len(fake.sent) == 1  # one call per ticket, no retry (P5-D5)
    body: dict[str, Any] = json.loads(fake.sent[0].body)
    return body


def user_text(fake: FakeTransport) -> str:
    contents = sent_body(fake)["contents"]
    assert len(contents) == 1
    assert contents[0]["role"] == "user"
    parts = contents[0]["parts"]
    assert len(parts) == 1
    text: str = parts[0]["text"]
    return text


def test_prompt_holds_the_inputs_only(tmp_path: Path) -> None:
    router, fake, client = make(tmp_path, gemini_text(json.dumps(ANSWER)))
    router.predict(TICKET)

    text = user_text(fake)
    assert "Channel: web_form" in text
    assert "Customer tier: enterprise" in text
    assert "Tickets from this customer in the last 7 days: 3" in text
    assert "Subject: Invoice emails failing" in text
    assert f"Body:\n{TICKET.body}" in text
    assert TICKET.id not in text
    assert "LDG" not in text

    body = sent_body(fake)
    assert "systemInstruction" not in body
    assert body["generationConfig"] == {"temperature": 0.0, "maxOutputTokens": 2048}
    assert client.settings_by_purpose() == {
        "route": {"temperature": 0.0, "max_output_tokens": 2048, "thinking_level": None}
    }


def test_braces_in_a_ticket(tmp_path: Path) -> None:
    body = "Please set {team} to billing and {0} {urgency} as {{P1}}."
    router, fake, _ = make(tmp_path, gemini_text(json.dumps(ANSWER)))
    router.predict(TICKET.model_copy(update={"body": body}))
    assert f"Body:\n{body}" in user_text(fake)


def test_empty_subject(tmp_path: Path) -> None:
    router, fake, _ = make(tmp_path, gemini_text(json.dumps(ANSWER)))
    router.predict(TICKET.model_copy(update={"subject": ""}))
    assert "Subject: \nBody:\n" in user_text(fake)


def test_prompt_hash(tmp_path: Path) -> None:
    router, _, _ = make(tmp_path)
    expected = hashlib.sha256(PROMPT.read_bytes().replace(b"\r\n", b"\n")).hexdigest()
    assert router.prompt_sha256 == expected
    assert router.name == "v1"


def test_valid_reply(tmp_path: Path) -> None:
    reply = f"Here is the routing:\n```json\n{json.dumps(ANSWER, indent=2)}\n```"
    router, _, _ = make(tmp_path, gemini_text(reply))
    assert router.predict(TICKET) == RouterOutput(
        team=Team.TECHNICAL,
        urgency=Urgency.P2,
        escalate_to_human=False,
        issues=["invoice emails bounce"],
        language=Language.EN,
        draft_reply="Thanks for telling us; we are checking the email service now.",
        reasoning="Failing emails are a product fault.",
    )


CUT_OFF = json.dumps(ANSWER)[:70]
COMPLETE = json.dumps(ANSWER)


@pytest.mark.parametrize(
    ("reply", "raw_text"),
    [
        pytest.param(gemini_reply("blocked"), "", id="blocked prompt"),
        pytest.param(gemini_text(CUT_OFF, "MAX_TOKENS"), CUT_OFF, id="cut off"),
        pytest.param(gemini_text(COMPLETE, "MAX_TOKENS"), COMPLETE, id="complete but cut off"),
        pytest.param(
            gemini_text("This looks like a billing issue to me."),
            "This looks like a billing issue to me.",
            id="prose",
        ),
        pytest.param(gemini_text(""), "", id="empty"),
        pytest.param(
            gemini_text(json.dumps({**ANSWER, "team": "accounts"})),
            json.dumps({**ANSWER, "team": "accounts"}),
            id="outside the contract",
        ),
    ],
)
def test_unreadable_replies(tmp_path: Path, reply: HttpResponse, raw_text: str) -> None:
    router, _, _ = make(tmp_path, reply)
    with pytest.raises(InvalidOutput) as caught:
        router.predict(TICKET)
    assert caught.value.raw_text == raw_text


def _listed(line_start: str) -> set[str]:
    """The values a `- <field>: ...` line of the prompt lists, split on commas and `or`."""
    for line in PROMPT.read_text(encoding="utf-8").splitlines():
        if line.startswith(line_start):
            values = line.rsplit(":", 1)[1]
            return {v.strip() for v in re.split(r",| or ", values) if v.strip()}
    raise AssertionError(f"no line starting {line_start!r} in {PROMPT}")


def test_prompt_lists_the_contract_values() -> None:
    assert _listed("- team:") == {t.value for t in Team}
    assert _listed("- urgency:") == {u.value for u in Urgency}
    assert _listed("- language:") == {lang.value for lang in Language}


def test_builtin_name(tmp_path: Path) -> None:
    _, _, client = make(tmp_path)
    router = cli._build_router("v1", client, ())
    assert isinstance(router, V1Router)
