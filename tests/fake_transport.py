"""A transport that replays canned replies and records what was sent, so no test calls the
network (plan, Task 5)."""

import json
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path

from harness.transport import HttpResponse

GEMINI_FIXTURES = Path(__file__).parent / "fixtures" / "gemini"


def gemini_reply(name: str, status: int = 200) -> HttpResponse:
    """A canned Gemini reply from `tests/fixtures/gemini/<name>.json`."""
    body = (GEMINI_FIXTURES / f"{name}.json").read_bytes()
    return HttpResponse(status=status, headers={"content-type": "application/json"}, body=body)


def google_error(status: int, message: str, code_name: str = "UNAVAILABLE") -> HttpResponse:
    """Google's error body, with no details."""
    body = {"error": {"code": status, "message": message, "status": code_name}}
    return HttpResponse(status=status, headers={}, body=json.dumps(body).encode())


@dataclass(frozen=True)
class Sent:
    url: str
    headers: dict[str, str]
    body: bytes
    timeout_s: float


@dataclass
class FakeTransport:
    """Each `post` takes the next item: a reply is returned, an exception raised."""

    replies: list[HttpResponse | Exception]
    sent: list[Sent] = field(default_factory=list)

    def post(
        self, url: str, headers: Mapping[str, str], body: bytes, timeout_s: float
    ) -> HttpResponse:
        self.sent.append(Sent(url, dict(headers), body, timeout_s))
        if not self.replies:
            raise AssertionError("the fake transport has no reply left")
        item = self.replies.pop(0)
        if isinstance(item, Exception):
            raise item
        return item
