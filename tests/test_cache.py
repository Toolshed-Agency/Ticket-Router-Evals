"""The response cache (spec section 5, plan P4-D15)."""

import os
from pathlib import Path
from typing import Any

import pytest
from pydantic import JsonValue

from harness.cache import CacheCorrupt, CacheEntry, ResponseCache, cache_key
from harness.messages import Reply

BODY: dict[str, JsonValue] = {
    "contents": [{"role": "user", "parts": [{"text": "hi"}]}],
    "generationConfig": {},
}
ENTRY = CacheEntry(Reply("{}", 10, 5, "STOP", "gemini-3.5-flash-lite"), latency_ms=812.5)


def test_key_is_a_sha256() -> None:
    key = cache_key("gemini", "m", BODY, 1)
    assert len(key) == 64
    assert key == cache_key("gemini", "m", dict(reversed(BODY.items())), 1)  # canonical JSON


@pytest.mark.parametrize(
    ("provider", "model", "body", "repeat"),
    [
        ("other", "m", BODY, 1),
        ("gemini", "m2", BODY, 1),
        ("gemini", "m", BODY | {"generationConfig": {"temperature": 0.0}}, 1),
        ("gemini", "m", BODY, 2),
    ],
)
def test_key_changes_with_every_part(
    provider: str, model: str, body: dict[str, Any], repeat: int
) -> None:
    assert cache_key(provider, model, body, repeat) != cache_key("gemini", "m", BODY, 1)


def test_a_miss_is_none(tmp_path: Path) -> None:
    assert ResponseCache(tmp_path).get("a" * 64) is None


def test_put_then_get(tmp_path: Path) -> None:
    cache = ResponseCache(tmp_path / "responses")  # the folder is made on first write
    cache.put("a" * 64, ENTRY)
    assert cache.get("a" * 64) == ENTRY


def test_write_leaves_no_temporary_file(tmp_path: Path) -> None:
    ResponseCache(tmp_path).put("a" * 64, ENTRY)
    assert [p.name for p in tmp_path.iterdir()] == ["a" * 64 + ".json"]


def test_a_failed_write_leaves_the_old_entry_untouched(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cache = ResponseCache(tmp_path)
    cache.put("a" * 64, ENTRY)
    before = (tmp_path / ("a" * 64 + ".json")).read_bytes()

    def broken(src: str, dst: str) -> None:
        raise OSError("disk full")

    monkeypatch.setattr(os, "replace", broken)
    other = CacheEntry(Reply("changed", 1, 1, "STOP", None), latency_ms=1.0)
    with pytest.raises(OSError, match="disk full"):
        cache.put("a" * 64, other)
    assert (tmp_path / ("a" * 64 + ".json")).read_bytes() == before
    assert len(list(tmp_path.iterdir())) == 1


@pytest.mark.parametrize("content", [b"", b"{not json", b'{"reply": {}}', b"[]"])
def test_corrupt_entry_is_named(tmp_path: Path, content: bytes) -> None:
    # Review focus 2: never read as a miss or a hit.
    (tmp_path / ("b" * 64 + ".json")).write_bytes(content)
    with pytest.raises(CacheCorrupt, match="b" * 64):
        ResponseCache(tmp_path).get("b" * 64)


def test_urdu_text_round_trips(tmp_path: Path) -> None:
    entry = CacheEntry(Reply("شکریہ", 3, 2, "STOP", None), latency_ms=0.0)
    cache = ResponseCache(tmp_path)
    cache.put("c" * 64, entry)
    assert cache.get("c" * 64) == entry
