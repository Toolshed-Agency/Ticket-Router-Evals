"""The response cache (spec section 5, plan P4-D15). One JSON file per key. Only successful
replies are stored, with the successful attempt's latency, so a cached rerun reports the
original tokens, latency and cost. Never errors, never the key."""

import hashlib
import json
import os
import tempfile
from collections.abc import Mapping
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Final

from pydantic import JsonValue

from harness.messages import Reply

CACHE_DIR: Final = Path(".cache") / "responses"


class CacheCorrupt(Exception):
    """An entry that cannot be read. Never treated as a miss or a hit."""


@dataclass(frozen=True)
class CacheEntry:
    reply: Reply
    latency_ms: float


def cache_key(provider: str, model: str, body: Mapping[str, JsonValue], repeat: int) -> str:
    """SHA-256 of canonical JSON of what decides the answer: provider, model, the exact request
    body and the repeat number."""
    canonical = json.dumps(
        {"provider": provider, "model": model, "body": body, "repeat": repeat},
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


class ResponseCache:
    def __init__(self, root: Path = CACHE_DIR) -> None:
        self.root = root

    def _path(self, key: str) -> Path:
        return self.root / f"{key}.json"

    def get(self, key: str) -> CacheEntry | None:
        path = self._path(key)
        if not path.exists():
            return None
        try:
            data = json.loads(path.read_bytes())
            return CacheEntry(Reply(**data["reply"]), float(data["latency_ms"]))
        except (ValueError, TypeError, KeyError) as e:
            raise CacheCorrupt(f"unreadable cache entry {path}: delete it to re-run") from e

    def put(self, key: str, entry: CacheEntry) -> None:
        """Written beside the entry and renamed over it, so a killed run leaves no half entry."""
        self.root.mkdir(parents=True, exist_ok=True)
        text = json.dumps(asdict(entry), ensure_ascii=False, indent=1) + "\n"
        fd, tmp = tempfile.mkstemp(dir=self.root, prefix=f".{key}.", suffix=".tmp")
        try:
            with os.fdopen(fd, "wb") as f:
                f.write(text.encode("utf-8"))
            os.replace(tmp, self._path(key))
        except BaseException:
            os.unlink(tmp)
            raise
