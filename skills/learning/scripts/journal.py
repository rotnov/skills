"""Machine-wide learning journal: patterns, cursors, run log, locks."""

from __future__ import annotations

import json
import os
import re
import time
from datetime import datetime, timezone
from pathlib import Path

KINDS = ("correction", "recovery", "technique")
STATUSES = ("open", "ready", "proposed", "resolved", "declined")
KEY_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+){2,5}$")
RUN_LOCK_STALE_SECONDS = 6 * 3600
WRITE_LOCK_STALE_SECONDS = 60


class JournalError(Exception):
    """A journal operation was refused."""


def state_dir(override: str | None = None) -> Path:
    if override:
        return Path(override)
    if os.name == "nt":
        base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
    else:
        base = os.environ.get("XDG_STATE_HOME") or str(Path.home() / ".local" / "state")
    return Path(base) / "learning"


def normalize_time(value: str) -> str:
    text = value.strip().replace("Z", "+00:00")
    try:
        moment = datetime.fromisoformat(text)
    except ValueError as error:
        raise JournalError(f"not an ISO timestamp: {value!r}") from error
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def one_line(text: str) -> str:
    return " ".join(str(text).split())


def atomic_write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    temporary.write_text(text, encoding="utf-8")
    os.replace(temporary, path)


def write_json(path: Path, value: object) -> None:
    atomic_write(path, json.dumps(value, indent=1, sort_keys=True) + "\n")


def read_json(path: Path, default: object) -> object:
    if not path.is_file():
        return default
    return json.loads(path.read_text(encoding="utf-8"))


class WriteLock:
    def __init__(self, root: Path, timeout: float = 10.0) -> None:
        self.path = root / "write.lock"
        self.timeout = timeout

    def __enter__(self) -> "WriteLock":
        self.path.parent.mkdir(parents=True, exist_ok=True)
        deadline = time.monotonic() + self.timeout
        while True:
            try:
                os.close(os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY))
                return self
            except FileExistsError:
                try:
                    age = time.time() - self.path.stat().st_mtime
                except FileNotFoundError:
                    continue
                if age > WRITE_LOCK_STALE_SECONDS:
                    self.path.unlink(missing_ok=True)
                    continue
                if time.monotonic() > deadline:
                    raise JournalError("the journal is locked by another writer")
                time.sleep(0.05)

    def __exit__(self, *_: object) -> None:
        self.path.unlink(missing_ok=True)


def pattern_path(root: Path, key: str) -> Path:
    return root / "patterns" / f"{key}.json"


def load(root: Path, key: str) -> dict | None:
    value = read_json(pattern_path(root, key), None)
    return value if isinstance(value, dict) else None


def load_all(root: Path) -> list[dict]:
    folder = root / "patterns"
    if not folder.is_dir():
        return []
    return [json.loads(p.read_text(encoding="utf-8")) for p in sorted(folder.glob("*.json"))]


def counted(pattern: dict, project: str) -> list[dict]:
    since = pattern["projects"][project].get("since", "")
    return [item for item in pattern["occurrences"] if not since or item["when"] > since]


def qualifying_projects(pattern: dict) -> list[str]:
    result = []
    for project, state in pattern["projects"].items():
        if state["status"] in ("ready", "proposed") or not state.get("root"):
            continue
        items = counted(pattern, project)
        if not any(item["project"] == project for item in items):
            continue
        sessions = {(item["client"], item["session"]) for item in items}
        serious = pattern["kind"] != "technique" and any(item["serious"] for item in items)
        if len(sessions) >= 2 or serious:
            result.append(project)
    return result


def record(
    root: Path,
    *,
    key: str,
    kind: str,
    what: str,
    project: str,
    project_root: str,
    client: str,
    session: str,
    path: str,
    line: int,
    when: str,
    effect: str,
    serious: bool,
) -> dict:
    if not KEY_RE.match(key):
        raise JournalError(f"invalid pattern key: {key!r}")
    if kind not in KINDS:
        raise JournalError(f"invalid kind: {kind!r}")
    if not project or not session or not client:
        raise JournalError("project, client and session are required")
    stamp = normalize_time(when)
    with WriteLock(root):
        pattern = load(root, key)
        created = pattern is None
        if pattern is None:
            if not one_line(what):
                raise JournalError("a new pattern needs a description")
            pattern = {
                "key": key,
                "kind": kind,
                "what": one_line(what),
                "occurrences": [],
                "projects": {},
            }
        earlier = [
            item
            for item in pattern["occurrences"]
            if item["client"] == client and item["session"] == session
        ]
        seen = bool(earlier)
        if seen and serious:
            earlier[0]["serious"] = True
        if not seen:
            pattern["occurrences"].append(
                {
                    "when": stamp,
                    "project": project,
                    "client": client,
                    "session": session,
                    "path": path,
                    "line": int(line),
                    "effect": one_line(effect),
                    "serious": bool(serious),
                }
            )
        state = pattern["projects"].setdefault(
            project, {"status": "open", "link": "", "since": "", "root": project_root}
        )
        state["root"] = project_root
        write_json(pattern_path(root, key), pattern)
    return {
        "key": key,
        "created": created,
        "added": not seen,
        "qualifying": qualifying_projects(pattern),
    }


def muted(root: Path) -> list[str]:
    value = read_json(root / "muted.json", [])
    return value if isinstance(value, list) else []


def set_muted(root: Path, project: str, on: bool) -> None:
    with WriteLock(root):
        current = [item for item in muted(root) if item != project]
        if on:
            current.append(project)
        write_json(root / "muted.json", sorted(current))


def with_status(root: Path, status: str) -> list[dict]:
    rows = []
    for pattern in load_all(root):
        for project, state in pattern["projects"].items():
            if state["status"] == status:
                rows.append(
                    {"key": pattern["key"], "project": project, "link": state["link"]}
                )
    return rows


def qualifying(root: Path) -> list[dict]:
    rows = []
    silenced = set(muted(root))
    for pattern in load_all(root):
        for project in qualifying_projects(pattern):
            if project in silenced:
                continue
            items = counted(pattern, project)
            own = [item for item in items if item["project"] == project]
            rows.append(
                {
                    "key": pattern["key"],
                    "kind": pattern["kind"],
                    "what": pattern["what"],
                    "project": project,
                    "root": pattern["projects"][project]["root"],
                    "in_project": len({(i["client"], i["session"]) for i in own}),
                    "elsewhere": len(
                        {(i["client"], i["session"]) for i in items if i["project"] != project}
                    ),
                    "evidence": [
                        {"client": i["client"], "path": i["path"], "line": i["line"]}
                        for i in own
                    ],
                }
            )
    return rows


def set_status(
    root: Path, key: str, project: str, status: str, link: str = "", since: str = ""
) -> None:
    if status not in STATUSES:
        raise JournalError(f"invalid status: {status!r}")
    with WriteLock(root):
        pattern = load(root, key)
        if pattern is None or project not in pattern["projects"]:
            raise JournalError(f"unknown pattern or project: {key} / {project}")
        state = pattern["projects"][project]
        state["status"] = status
        state["link"] = one_line(link)
        if status in ("resolved", "declined"):
            state["since"] = normalize_time(since) if since else now()
        write_json(pattern_path(root, key), pattern)


def list_patterns(root: Path) -> list[dict]:
    return [
        {"key": p["key"], "kind": p["kind"], "what": p["what"]} for p in load_all(root)
    ]


def read_cursors(root: Path) -> dict:
    return read_json(root / "cursors.json", {})  # type: ignore[return-value]


def get_cursor(root: Path, path: str) -> dict:
    entry = read_cursors(root).get(path) or {}
    return {"line": int(entry.get("line", 0)), "size": int(entry.get("size", 0))}


def commit_cursor(root: Path, path: str, line: int, size: int) -> None:
    with WriteLock(root):
        cursors = read_cursors(root)
        cursors[path] = {"line": int(line), "size": int(size)}
        write_json(root / "cursors.json", cursors)


def remembered_project(root: Path, cwd: str) -> dict | None:
    entry = read_json(root / "projects.json", {}).get(cwd)  # type: ignore[union-attr]
    return entry if isinstance(entry, dict) else None


def remember_project(root: Path, cwd: str, project_id: str, project_root: str) -> None:
    known = remembered_project(root, cwd)
    if known == {"project_id": project_id, "root": project_root}:
        return
    with WriteLock(root):
        projects = read_json(root / "projects.json", {})
        projects[cwd] = {"project_id": project_id, "root": project_root}  # type: ignore[index]
        write_json(root / "projects.json", projects)


def run_lock_held(root: Path) -> bool:
    path = root / "run.lock"
    try:
        return time.time() - path.stat().st_mtime <= RUN_LOCK_STALE_SECONDS
    except FileNotFoundError:
        return False


def begin_run(root: Path) -> bool:
    root.mkdir(parents=True, exist_ok=True)
    path = root / "run.lock"
    if path.exists() and not run_lock_held(root):
        path.unlink(missing_ok=True)
    try:
        descriptor = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except FileExistsError:
        return False
    with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
        handle.write(now())
    return True


def end_run(root: Path, summary: dict) -> None:
    entry = {"finished": now(), **summary}
    with WriteLock(root):
        with (root / "runs.jsonl").open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(entry, sort_keys=True) + "\n")
    (root / "run.lock").unlink(missing_ok=True)


def last_run(root: Path) -> dict | None:
    path = root / "runs.jsonl"
    if not path.is_file():
        return None
    lines = [line for line in path.read_text(encoding="utf-8").splitlines() if line]
    return json.loads(lines[-1]) if lines else None


def status(root: Path) -> dict:
    patterns = []
    for pattern in load_all(root):
        patterns.append(
            {
                "key": pattern["key"],
                "kind": pattern["kind"],
                "what": pattern["what"],
                "occurrences": len(pattern["occurrences"]),
                "sessions": len(
                    {(o["client"], o["session"]) for o in pattern["occurrences"]}
                ),
                "projects": {p: s["status"] for p, s in pattern["projects"].items()},
                "qualifying": qualifying_projects(pattern),
            }
        )
    previous = last_run(root) or {}
    return {
        "state_dir": str(root),
        "muted": muted(root),
        "run_in_progress": run_lock_held(root),
        "last_run": previous or None,
        "backlog": {
            "remaining": previous.get("remaining"),
            "expired": previous.get("expired"),
        },
        "patterns": patterns,
    }
