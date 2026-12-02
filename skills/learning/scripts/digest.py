"""Bounded, masked digest of a slice of one session."""

from __future__ import annotations

import re

MAX_CHARS = 20000
TIERS = ((600, 300), (300, 150), (150, 80))
DROP_ORDER = ("error", "retry", "user")
MASKS = (
    re.compile(
        r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?(?:-----END [A-Z ]*PRIVATE KEY-----|\Z)", re.S
    ),
    re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{20,}\b"),
    re.compile(r"\bgithub_pat_[A-Za-z0-9_]{20,}\b"),
    re.compile(r"\bsk-[A-Za-z0-9_-]{20,}\b"),
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{10,}\b"),
    re.compile(r"\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{5,}\b"),
    re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._~+/=-]{16,}"),
    re.compile(r"://[^/\s:@]+:[^@\s]+@"),
    re.compile(r"(?i)--(?:password|token|secret|api-key)[= ]\S+"),
    re.compile(
        r"""(?i)(?<![\w-])[\w-]*(?:password|passwd|secret|token|api[_-]?key)[\w-]*["']?\s*[=:]\s*["']?[^\s"']+"""
    ),
)


def mask(text: str) -> str:
    for pattern in MASKS:
        text = pattern.sub("[masked]", text)
    return text


def clip(text: str, limit: int) -> str:
    text = " ".join(mask(text).split())
    return text if len(text) <= limit else text[: limit - 1] + "…"


def collect(session, from_line: int, to_line: int, long: int, short: int) -> list[dict]:
    items: list[dict] = []
    attempts: dict[tuple[str, str], int] = {}
    closing = None
    for event in session.events:
        if not from_line <= event.line < to_line:
            continue
        if event.role == "user":
            items.append(
                {"line": event.line, "ts": event.ts, "kind": "user", "text": clip(event.text, long)}
            )
        elif event.role == "tool_result" and event.is_error:
            text = clip(f"{event.name}: {event.text}", short)
            items.append({"line": event.line, "ts": event.ts, "kind": "error", "text": text})
        elif event.role == "tool_call":
            signature = (event.name, event.text[:200])
            attempts[signature] = attempts.get(signature, 0) + 1
            if attempts[signature] == 3:
                text = clip(f"{event.name} repeated 3 times: {event.text}", short)
                items.append({"line": event.line, "ts": event.ts, "kind": "retry", "text": text})
        elif event.role == "assistant" and event.text.strip():
            closing = event
    if closing is not None:
        items.append(
            {
                "line": closing.line,
                "ts": closing.ts,
                "kind": "closing",
                "text": clip(closing.text, long),
            }
        )
    return items


def size(items: list[dict]) -> int:
    return sum(len(item["text"]) for item in items)


def build(session, from_line: int, to_line: int, max_chars: int = MAX_CHARS) -> dict:
    items: list[dict] = []
    for long, short in TIERS:
        items = collect(session, from_line, to_line, long, short)
        if size(items) <= max_chars:
            break
    for kind in DROP_ORDER:
        while size(items) > max_chars:
            index = next(
                (i for i, item in enumerate(items) if item["kind"] == kind and i > 0),
                None,
            )
            if index is None:
                break
            del items[index]
    while items and size(items) > max_chars:
        items[-1]["text"] = items[-1]["text"][: max(0, max_chars - size(items[:-1]))]
        if not items[-1]["text"]:
            items.pop()
    return {"items": items, "chars": size(items)}
