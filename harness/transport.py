"""HTTP behind a small interface (spec S4, plan P4-D1), so tests replay canned replies and no
provider SDK is needed. An error status is a response, not an exception: the adapter decides
what it means. Only a timeout or a failed connection raises."""

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Protocol

import requests


class TransportError(Exception):
    """The request got no HTTP response: a refused or dropped connection, DNS, TLS."""


class TransportTimeout(TransportError):
    """The server did not answer within the timeout."""


@dataclass(frozen=True)
class HttpResponse:
    status: int
    headers: Mapping[str, str]
    body: bytes


class Transport(Protocol):
    def post(
        self, url: str, headers: Mapping[str, str], body: bytes, timeout_s: float
    ) -> HttpResponse: ...


class RequestsTransport:
    """One keep-alive session; one call at a time (P4-D1)."""

    def __init__(self) -> None:
        self._session = requests.Session()

    def post(
        self, url: str, headers: Mapping[str, str], body: bytes, timeout_s: float
    ) -> HttpResponse:
        try:
            r = self._session.post(url, headers=dict(headers), data=body, timeout=timeout_s)
        except requests.Timeout as e:
            raise TransportTimeout(f"no answer within {timeout_s} s") from e
        except requests.RequestException as e:
            raise TransportError(type(e).__name__) from e
        # requests' headers ignore case; a plain dict with lower-case names keeps that.
        return HttpResponse(
            status=r.status_code,
            headers={k.lower(): v for k, v in r.headers.items()},
            body=r.content,
        )
