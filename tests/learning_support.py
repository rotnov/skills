from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1] / "skills" / "learning" / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))


def write_jsonl(path: Path, rows: list[dict]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
    return path


def git_repo(root: Path, origin: str | None = None) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    if origin:
        subprocess.run(
            ["git", "-C", str(root), "remote", "add", "origin", origin], check=True
        )
    return root


def claude_rows(
    cwd: str, turns: list[dict], branch: str = "main", session_id: str = "s"
) -> list[dict]:
    """turns: {"user": str} | {"call": (name, input)} | {"result": (text, is_error)}
    | {"say": str}; optional "ts" on each."""
    rows: list[dict] = []
    call_number = 0
    for index, turn in enumerate(turns):
        base = {
            "cwd": cwd,
            "gitBranch": branch,
            "sessionId": session_id,
            "timestamp": turn.get("ts", f"2026-12-01T10:{index:02d}:00.000Z"),
        }
        if "user" in turn:
            rows.append({**base, "type": "user", "message": {"content": turn["user"]}})
        elif "say" in turn:
            rows.append(
                {
                    **base,
                    "type": "assistant",
                    "message": {"content": [{"type": "text", "text": turn["say"]}]},
                }
            )
        elif "call" in turn:
            call_number += 1
            name, tool_input = turn["call"]
            rows.append(
                {
                    **base,
                    "type": "assistant",
                    "message": {
                        "content": [
                            {
                                "type": "tool_use",
                                "id": f"t{call_number}",
                                "name": name,
                                "input": tool_input,
                            }
                        ]
                    },
                }
            )
        elif "result" in turn:
            text, is_error = turn["result"]
            rows.append(
                {
                    **base,
                    "type": "user",
                    "message": {
                        "content": [
                            {
                                "type": "tool_result",
                                "tool_use_id": f"t{call_number}",
                                "content": text,
                                "is_error": is_error,
                            }
                        ]
                    },
                }
            )
    return rows


def codex_rows(cwd: str, turns: list[dict], **meta: str) -> list[dict]:
    """Same turn shapes as claude_rows; meta adds session_meta fields."""
    rows: list[dict] = [
        {
            "type": "session_meta",
            "timestamp": "2026-12-01T10:00:00.000Z",
            "payload": {"id": "codex-s", "cwd": cwd, **meta},
        }
    ]
    call_number = 0
    for index, turn in enumerate(turns):
        stamp = turn.get("ts", f"2026-12-01T10:{index + 1:02d}:00.000Z")
        if "user" in turn:
            payload = {
                "type": "message",
                "role": "user",
                "content": [{"type": "input_text", "text": turn["user"]}],
            }
        elif "say" in turn:
            payload = {
                "type": "message",
                "role": "assistant",
                "content": [{"type": "output_text", "text": turn["say"]}],
            }
        elif "call" in turn:
            call_number += 1
            name, tool_input = turn["call"]
            payload = {
                "type": "function_call",
                "name": name,
                "call_id": f"c{call_number}",
                "arguments": json.dumps(tool_input),
            }
        else:
            text, is_error = turn["result"]
            payload = {
                "type": "function_call_output",
                "call_id": f"c{call_number}",
                "output": json.dumps(
                    {"output": text, "metadata": {"exit_code": 1 if is_error else 0}}
                ),
            }
        rows.append({"type": "response_item", "timestamp": stamp, "payload": payload})
    return rows
