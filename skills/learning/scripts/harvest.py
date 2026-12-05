"""Command-line entry point of the learning harvester.

Locations come from the environment, never from arguments, so a run that is
only allowed to call this file cannot redirect it:
  LEARNING_HOME       home directory holding the transcripts (default: the user's)
  LEARNING_STATE_DIR  journal directory (default: the user's state directory)
  LEARNING_GH         GitHub CLI executable (default: gh)
"""

from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import argparse  # noqa: E402
import json  # noqa: E402
import os  # noqa: E402
import time  # noqa: E402
from datetime import datetime, timezone  # noqa: E402
from pathlib import Path  # noqa: E402

import digest  # noqa: E402
import journal  # noqa: E402
import projects  # noqa: E402
import publish  # noqa: E402
import transcripts  # noqa: E402

LOOKBACK_SECONDS = 14 * 86400
MIN_TOOL_CALLS = 3
DEFAULT_LIMIT = 30
UNPARSED_MIN_LINES = 20
NOT_LOCATED_SAMPLE = 5


def home_dir() -> Path:
    return Path(os.environ.get("LEARNING_HOME") or Path.home())


def state_dir() -> Path:
    return journal.state_dir(os.environ.get("LEARNING_STATE_DIR"))


def resolve_project(root: Path, cwd: str) -> projects.Project | None:
    """Resolve a working directory, remembering it for when it is removed."""
    if cwd and Path(cwd).is_dir():
        project = projects.resolve(cwd)
        if project is not None and project.is_repo:
            journal.remember_project(root, cwd, project.project_id, project.root)
        return project
    known = journal.remembered_project(root, cwd) if cwd else None
    if known:
        return projects.Project(project_id=known["project_id"], root=known["root"])
    return projects.resolve(cwd)


def transcript_path(home: Path, value: str) -> Path:
    path = Path(value).resolve()
    allowed = (home / ".claude" / "projects", home / ".codex" / "sessions")
    if not any(path.is_relative_to(folder.resolve()) for folder in allowed):
        raise journal.JournalError("not a transcript of this machine")
    return path


def eligible(client: str, path: Path, start: int, now: float,
             counts: dict | None = None) -> dict | None:
    """Return the unread span of a readable, non-trivial session, or None."""
    session = transcripts.parse(client, path)
    if not session.events and session.line_count >= UNPARSED_MIN_LINES:
        if counts is not None:
            counts[client] += 1
        return None
    if transcripts.is_subagent(session) or transcripts.is_own_session(session):
        return None
    if transcripts.tool_call_count(session) < MIN_TOOL_CALLS:
        return None
    end = transcripts.stable_end(session, now)
    if not any(start <= event.line < end for event in session.events):
        return None
    return {
        "client": client,
        "session_id": session.session_id,
        "path": str(path),
        "from_line": start,
        "to_line": end,
    }


def interleave(candidates: list[tuple[float, dict]]) -> list[dict]:
    """Take projects in turn, the oldest session of each project first.

    Projects are visited in the order of their oldest unread session, so a
    project with many sessions cannot hold back every other project.
    """
    by_project: dict[str, list[tuple[float, dict]]] = {}
    for mtime, item in sorted(candidates, key=lambda pair: pair[0]):
        by_project.setdefault(item["project_id"], []).append((mtime, item))
    queues = list(by_project.values())
    ordered: list[dict] = []
    for turn in range(max((len(queue) for queue in queues), default=0)):
        ordered.extend(queue[turn][1] for queue in queues if turn < len(queue))
    return ordered


def last_finished(root: Path) -> float | None:
    previous = journal.last_run(root)
    if not previous or not previous.get("finished"):
        return None
    try:
        return datetime.fromisoformat(
            journal.normalize_time(previous["finished"]).replace("Z", "+00:00")
        ).timestamp()
    except (ValueError, journal.JournalError):
        return None


def discover(home: Path, root: Path, project_filter: str | None,
             since: str | None, limit: int) -> dict:
    """List unread sessions of every project, taking projects in turn.

    `expired` counts sessions that were never read and left the lookback
    window since the previous run finished: they will not be read unless a
    run is started with `--since`.
    """
    if limit < 1:
        raise journal.JournalError("--limit must be at least 1")
    now = time.time()
    floor = None
    if since:
        floor = datetime.strptime(since, "%Y-%m-%d").replace(tzinfo=timezone.utc).timestamp()
    horizon = now - LOOKBACK_SECONDS
    previous = last_finished(root) if floor is None else None
    expiry_floor = previous - LOOKBACK_SECONDS if previous is not None else None
    cursors = journal.read_cursors(root)
    resolved: dict[str, projects.Project | None] = {}
    candidates: list[tuple[float, dict]] = []
    not_located: list[str] = []
    unparsed = {"claude": 0, "codex": 0}
    expired = 0
    for client, listed in transcripts.list_transcripts(home):
        path = listed.resolve()
        stat = path.stat()
        entry = cursors.get(str(path))
        if entry and int(entry.get("size", -1)) == stat.st_size:
            continue
        aged_out = False
        if entry is None:
            if floor is not None and stat.st_mtime < floor:
                continue
            if floor is None and stat.st_mtime < horizon:
                if expiry_floor is None or stat.st_mtime < expiry_floor:
                    continue
                aged_out = True
        cwd = transcripts.peek_cwd(client, path)
        if cwd not in resolved:
            resolved[cwd] = resolve_project(root, cwd)
        project = resolved[cwd]
        if project is None:
            if not aged_out:
                not_located.append(str(path))
            continue
        if project_filter and project_filter not in (project.project_id, project.root):
            continue
        start = int((entry or {}).get("line", 0))
        item = eligible(client, path, start, now, None if aged_out else unparsed)
        if item is None:
            continue
        if aged_out:
            expired += 1
            continue
        item["project_id"] = project.project_id
        candidates.append((stat.st_mtime, item))
    ordered = interleave(candidates)
    return {
        "sessions": ordered[:limit],
        "remaining": max(0, len(ordered) - limit),
        "projects": len({item["project_id"] for item in ordered}),
        "expired": expired,
        "not_located": len(not_located),
        "not_located_sample": not_located[:NOT_LOCATED_SAMPLE],
        "unparsed": unparsed,
    }


def record(home: Path, root: Path, args: argparse.Namespace) -> dict:
    """Derive project and session from the transcript itself, never from arguments."""
    path = transcript_path(home, args.path)
    project = resolve_project(root, transcripts.peek_cwd(args.client, path))
    if project is None:
        raise journal.JournalError("the session's project could not be located")
    session = transcripts.parse(args.client, path)
    return journal.record(
        root,
        key=args.key,
        kind=args.kind,
        what=args.what,
        project=project.project_id,
        project_root=project.root,
        client=args.client,
        session=session.group,
        path=str(path),
        line=args.line,
        when=args.when,
        effect=args.effect,
        serious=args.serious,
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="harvest.py")
    commands = parser.add_subparsers(dest="command", required=True)

    for name in ("begin-run", "reconcile", "patterns", "qualify", "pending", "status"):
        commands.add_parser(name)

    found = commands.add_parser("discover")
    found.add_argument("--project")
    found.add_argument("--since")
    found.add_argument("--limit", type=int, default=DEFAULT_LIMIT)

    digested = commands.add_parser("digest")
    digested.add_argument("--client", required=True, choices=("claude", "codex"))
    digested.add_argument("--path", required=True)
    digested.add_argument("--from-line", type=int, required=True)
    digested.add_argument("--to-line", type=int, required=True)

    recorded = commands.add_parser("record")
    for name in ("key", "kind", "path", "when", "effect"):
        recorded.add_argument(f"--{name}", required=True)
    recorded.add_argument("--client", required=True, choices=("claude", "codex"))
    recorded.add_argument("--what", default="")
    recorded.add_argument("--line", type=int, required=True)
    recorded.add_argument("--serious", action="store_true")

    cursor = commands.add_parser("commit-cursor")
    cursor.add_argument("--path", required=True)
    cursor.add_argument("--line", type=int, required=True)

    for name in ("prepare-fix", "discard-fix"):
        fix = commands.add_parser(name)
        fix.add_argument("--project", required=True)
        fix.add_argument("--key", required=True)
    committed = commands.add_parser("commit-fix")
    for name in ("project", "key", "message"):
        committed.add_argument(f"--{name}", required=True)
    declined = commands.add_parser("decline")
    for name in ("project", "key", "reason"):
        declined.add_argument(f"--{name}", required=True)
    answered = commands.add_parser("answer")
    answered.add_argument("--project", required=True)
    answered.add_argument("--key", required=True)
    answered.add_argument("--decision", required=True, choices=("yes", "no", "mute"))
    unmuted = commands.add_parser("unmute")
    unmuted.add_argument("--project", required=True)

    ended = commands.add_parser("end-run")
    ended.add_argument("--summary", default="{}")
    return parser


def run(args: argparse.Namespace) -> dict:
    root = state_dir()
    home = home_dir()
    command = args.command
    if command == "begin-run":
        return {"started": journal.begin_run(root)}
    if command == "reconcile":
        return publish.reconcile(root)
    if command == "discover":
        return discover(home, root, args.project, args.since, args.limit)
    if command == "digest":
        session = transcripts.parse(args.client, transcript_path(home, args.path))
        return digest.build(session, args.from_line, args.to_line)
    if command == "patterns":
        return {"patterns": journal.list_patterns(root)}
    if command == "record":
        return record(home, root, args)
    if command == "commit-cursor":
        path = transcript_path(home, args.path)
        size = path.stat().st_size
        with path.open("rb") as handle:
            total = sum(1 for _ in handle)
        journal.commit_cursor(root, str(path), args.line, size if args.line >= total else 0)
        return {"ok": True}
    if command == "qualify":
        return {"qualifying": journal.qualifying(root)}
    if command == "prepare-fix":
        return publish.prepare(root, args.project, args.key)
    if command == "commit-fix":
        return publish.commit(root, args.project, args.key, args.message)
    if command == "discard-fix":
        return publish.discard(root, args.project, args.key)
    if command == "decline":
        journal.set_status(root, args.key, args.project, "declined", args.reason)
        return {"ok": True}
    if command == "pending":
        return publish.pending(root)
    if command == "answer":
        return publish.answer(root, args.project, args.key, args.decision)
    if command == "unmute":
        journal.set_muted(root, args.project, False)
        return {"ok": True}
    if command == "end-run":
        summary = json.loads(args.summary)
        if not isinstance(summary, dict):
            raise journal.JournalError("--summary must be a JSON object")
        journal.end_run(root, summary)
        return {"ok": True}
    return journal.status(root)


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        result = run(args)
    except (journal.JournalError, OSError, ValueError) as error:
        print(json.dumps({"error": str(error)}))
        return 2
    print(json.dumps(result, indent=1, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
