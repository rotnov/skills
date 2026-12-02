"""Find and parse Claude Code and Codex transcripts into one event model."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterator

MARKER = "learning-harvest-run"
EXIT_RE = re.compile(r"(?i)\bexit(?:ed with)? code:?\s*(-?\d+)")


@dataclass
class Event:
    line: int
    ts: str
    role: str
    text: str = ""
    name: str = ""
    is_error: bool = False
    branch: str = ""


@dataclass
class Session:
    client: str
    session_id: str
    path: Path
    cwd: str = ""
    events: list[Event] = field(default_factory=list)
    line_count: int = 0
    mtime: float = 0.0
    size: int = 0
    parent: str = ""
    group: str = ""


def list_transcripts(home: Path) -> list[tuple[str, Path]]:
    found: list[tuple[str, Path]] = []
    claude = home / ".claude" / "projects"
    if claude.is_dir():
        found += [("claude", path) for path in sorted(claude.glob("*/*.jsonl"))]
    codex = home / ".codex" / "sessions"
    if codex.is_dir():
        found += [("codex", path) for path in sorted(codex.rglob("rollout-*.jsonl"))]
    return found


def read_jsonl(path: Path) -> Iterator[tuple[int, dict | None]]:
    with path.open("r", encoding="utf-8", errors="replace") as handle:
        for index, raw in enumerate(handle):
            try:
                row = json.loads(raw)
            except ValueError:
                row = None
            yield index, row if isinstance(row, dict) else None


def flatten(content: object) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for block in content:
            if isinstance(block, dict) and isinstance(block.get("text"), str):
                parts.append(block["text"])
        return "\n".join(parts)
    return "" if content is None else str(content)


# Context blocks a client adds to the user's turn; they are not the user's words.
INJECTED_PREFIXES = (
    "<",
    "# AGENTS.md",
    "# Response annotations",
    "## Referenced chats",
)


def is_injected(text: str) -> bool:
    return text.lstrip().startswith(INJECTED_PREFIXES)


def peek_cwd(client: str, path: Path) -> str:
    for index, row in read_jsonl(path):
        if index > 50:
            break
        if not row:
            continue
        if client == "claude" and row.get("cwd"):
            return str(row["cwd"])
        if client == "codex" and row.get("type") == "session_meta":
            return str((row.get("payload") or {}).get("cwd") or "")
    return ""


def parse_claude(path: Path) -> Session:
    session = Session(client="claude", session_id=path.stem, path=path)
    names: dict[str, str] = {}
    # A forked or resumed session copies earlier sessions' rows, which keep
    # their original sessionId. Skip a copied row only while the file of its
    # original session still exists, so history is read once and not lost.
    originals: dict[str, bool] = {}
    for index, row in read_jsonl(path):
        session.line_count = index + 1
        if not row or row.get("isSidechain") or row.get("isCompactSummary"):
            continue
        origin = row.get("sessionId")
        if origin and origin != path.stem:
            if origin not in originals:
                originals[origin] = (path.parent / f"{origin}.jsonl").is_file()
            if originals[origin]:
                continue
        if row.get("cwd") and not session.cwd:
            session.cwd = str(row["cwd"])
        kind = row.get("type")
        if kind not in ("user", "assistant"):
            continue
        stamp = str(row.get("timestamp") or "")
        branch = str(row.get("gitBranch") or "")
        content = (row.get("message") or {}).get("content")
        blocks = (
            [{"type": "text", "text": content}] if isinstance(content, str) else content
        )
        if not isinstance(blocks, list):
            continue
        for block in blocks:
            if not isinstance(block, dict):
                continue
            block_type = block.get("type")
            if block_type == "text":
                text = str(block.get("text") or "")
                if kind == "user" and (row.get("isMeta") or is_injected(text)):
                    continue
                role = "user" if kind == "user" else "assistant"
                session.events.append(Event(index, stamp, role, text, branch=branch))
            elif block_type == "tool_use":
                name = str(block.get("name") or "")
                names[str(block.get("id"))] = name
                text = json.dumps(block.get("input"), sort_keys=True)[:400]
                session.events.append(
                    Event(index, stamp, "tool_call", text, name=name, branch=branch)
                )
            elif block_type == "tool_result":
                session.events.append(
                    Event(
                        index,
                        stamp,
                        "tool_result",
                        flatten(block.get("content")),
                        name=names.get(str(block.get("tool_use_id")), ""),
                        is_error=bool(block.get("is_error")),
                        branch=branch,
                    )
                )
    return session


def codex_failed(output: object) -> bool:
    value = output
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except ValueError:
            match = EXIT_RE.search(value)
            return bool(match) and int(match[1]) != 0
    if isinstance(value, dict):
        for holder in (value, value.get("metadata")):
            if isinstance(holder, dict) and "exit_code" in holder:
                try:
                    return int(holder["exit_code"]) != 0
                except (TypeError, ValueError):
                    return False
    return False


def parse_codex(path: Path) -> Session:
    session = Session(client="codex", session_id=path.stem, path=path)
    names: dict[str, str] = {}
    seen_meta = False
    for index, row in read_jsonl(path):
        session.line_count = index + 1
        if not row:
            continue
        payload = row.get("payload")
        if not isinstance(payload, dict):
            continue
        stamp = str(row.get("timestamp") or "")
        if row.get("type") == "session_meta":
            # A subagent that forked its parent's context carries a copy of
            # the parent's meta after its own; only the first one is its own.
            if seen_meta:
                continue
            seen_meta = True
            session.cwd = str(payload.get("cwd") or "")
            session.session_id = str(payload.get("id") or path.stem)
            session.parent = str(payload.get("parent_thread_id") or "")
            session.group = str(payload.get("forked_from_id") or "")
            continue
        if row.get("type") != "response_item":
            continue
        kind = payload.get("type")
        if kind == "message":
            role = payload.get("role")
            text = flatten(payload.get("content"))
            if role == "user" and not is_injected(text):
                session.events.append(Event(index, stamp, "user", text))
            elif role == "assistant":
                session.events.append(Event(index, stamp, "assistant", text))
        elif kind in ("function_call", "custom_tool_call"):
            name = str(payload.get("name") or "")
            names[str(payload.get("call_id"))] = name
            raw = payload.get("arguments", payload.get("input"))
            text = raw if isinstance(raw, str) else json.dumps(raw, sort_keys=True)
            session.events.append(Event(index, stamp, "tool_call", text[:400], name=name))
        elif kind in ("function_call_output", "custom_tool_call_output"):
            output = payload.get("output")
            text = output if isinstance(output, str) else json.dumps(output)
            session.events.append(
                Event(
                    index,
                    stamp,
                    "tool_result",
                    text,
                    name=names.get(str(payload.get("call_id")), ""),
                    is_error=codex_failed(output),
                )
            )
    return session


def parse(client: str, path: Path) -> Session:
    session = parse_claude(path) if client == "claude" else parse_codex(path)
    stat = path.stat()
    session.mtime = stat.st_mtime
    session.size = stat.st_size
    session.group = session.group or session.session_id
    return session


def tool_call_count(session: Session) -> int:
    return sum(1 for event in session.events if event.role == "tool_call")


def first_user_text(session: Session) -> str:
    for event in session.events:
        if event.role == "user":
            return event.text
    return ""


def stable_end(session: Session, now: float, quiet: int = 1800) -> int:
    """Exclusive line bound that is safe to read."""
    if now - session.mtime >= quiet:
        return session.line_count
    user_lines = [event.line for event in session.events if event.role == "user"]
    return user_lines[-1] if user_lines else 0


def is_subagent(session: Session) -> bool:
    return bool(session.parent)


def is_own_session(session: Session) -> bool:
    """A harvest run, scheduled (marker) or started by hand (helper calls)."""
    if MARKER in first_user_text(session):
        return True
    return any(
        event.role == "tool_call"
        and "harvest.py" in event.text
        and "begin-run" in event.text
        for event in session.events
    )
