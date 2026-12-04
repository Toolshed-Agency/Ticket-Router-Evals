"""Gemini's `models/{model}:generateContent` (v1beta), plan P4-D6. The body's field names were
confirmed by a live call on 2026-12-04 (plan Task 5); `tests/fixtures/gemini/ok.json` is that
reply."""

import json
from typing import Any

from pydantic import JsonValue

from harness.messages import ModelRequest, ProviderFailure, Reply
from harness.transport import HttpResponse

BASE_URL = "https://generativelanguage.googleapis.com/v1beta"
RETRIED = frozenset({500, 502, 503, 504})


class GeminiAdapter:
    provider = "gemini"

    def build(
        self, request: ModelRequest, model: str, api_key: str
    ) -> tuple[str, dict[str, str], dict[str, JsonValue]]:
        if not model or model.endswith("-latest"):
            raise ValueError(f"use an exact model id, not {model!r} (plan P4-D6)")
        config: dict[str, JsonValue] = {}
        if request.temperature is not None:
            config["temperature"] = request.temperature
        if request.max_output_tokens is not None:
            config["maxOutputTokens"] = request.max_output_tokens
        if request.response_schema is not None:
            config["responseMimeType"] = "application/json"
            config["responseJsonSchema"] = dict(request.response_schema)
        if request.thinking_level is not None:
            config["thinkingConfig"] = {"thinkingLevel": request.thinking_level}
        body: dict[str, JsonValue] = {
            "contents": [{"role": m.role, "parts": [{"text": m.text}]} for m in request.messages],
            "generationConfig": config,
        }
        if request.system is not None:
            body["systemInstruction"] = {"parts": [{"text": request.system}]}
        headers = {"x-goog-api-key": api_key, "Content-Type": "application/json"}
        return f"{BASE_URL}/models/{model}:generateContent", headers, body

    def parse(self, response: HttpResponse) -> Reply | ProviderFailure:
        try:
            data: Any = json.loads(response.body)
            if response.status == 200:
                return _reply(data)
            return _failure(response.status, data)
        except ValueError, TypeError, KeyError, AttributeError:
            text = response.body[:300].decode("utf-8", errors="replace")
            message = f"HTTP {response.status}: unreadable reply: {text}"
            if response.status in (200, 429) or response.status in RETRIED:
                return ProviderFailure("retry", None, message)
            return ProviderFailure("fatal", None, message)


def _reply(data: Any) -> Reply:
    # No prompt count is an unreadable reply (KeyError, retried), never a silent $0 cost. The
    # other two counts are left out when they are 0 (no text, or no thinking).
    usage = data["usageMetadata"]
    input_tokens = int(usage["promptTokenCount"])
    output_tokens = int(usage.get("candidatesTokenCount", 0)) + int(
        usage.get("thoughtsTokenCount", 0)
    )
    candidates = data.get("candidates") or []
    if not candidates:
        reason = data.get("promptFeedback", {}).get("blockReason", "NO_CANDIDATES")
        text, finish = "", f"BLOCKED:{reason}"
    else:
        first = candidates[0]
        parts = first.get("content", {}).get("parts", [])
        text = "".join(p.get("text", "") for p in parts if not p.get("thought"))
        finish = first.get("finishReason", "UNKNOWN")
    return Reply(text, input_tokens, output_tokens, str(finish), data.get("modelVersion"))


def _failure(status: int, data: Any) -> ProviderFailure:
    error = data["error"]
    message = f"HTTP {status}: {error.get('message', '')}"
    if status == 429:
        details = error.get("details", [])
        quota_ids = [
            v.get("quotaId", "")
            for d in details
            if d.get("@type", "").endswith("QuotaFailure")
            for v in d.get("violations", [])
        ]
        if any("PerDay" in q for q in quota_ids):
            return ProviderFailure("daily_quota", None, message)
        delays = [
            float(d["retryDelay"].removesuffix("s"))
            for d in details
            if d.get("@type", "").endswith("RetryInfo") and "retryDelay" in d
        ]
        return ProviderFailure("retry", delays[0] if delays else None, message)
    if status in RETRIED:
        return ProviderFailure("retry", None, message)
    return ProviderFailure("fatal", None, message)
