"""Command-line entry point of the learning harvester."""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import digest
import journal
import projects
import publish
import transcripts

LOOKBACK_SECONDS = 14 * 86400
MIN_TOOL_CALLS = 3
DEFAULT_LIMIT = 30
UNPARSED_MIN_LINES = 20


def resolve_project(root: Path, cwd: str) -> projects.Project | None:
    """Resolve a working directory, remembering it for when it is removed."""
    if cwd and Path(cwd).is_dir():
        project = projects.resolve(cwd)
        if project is not None:
            journal.remember_project(root, cwd, project.project_id, project.root)
        return project
    known = journal.remembered_project(root, cwd) if cwd else None
    if known:
        return projects.Project(
            project_id=known["project_id"],
            root=known["root"],
            opted_in=projects.is_opted_in(Path(known["root"])),
        )
    return projects.resolve(cwd)


def transcript_path(home: Path, value: str) -> Path:
    path = Path(value).resolve()
    allowed = (home / ".claude" / "projects", home / ".codex" / "sessions")
    if not any(path.is_relative_to(folder.resolve()) for folder in allowed):
        raise journal.JournalError("not a transcript of this machine")
    return path


def discover(home: Path, root: Path, project_filter: str | None,
             since: str | None, limit: int) -> dict:
    now = time.time()
    floor = None
    if since:
        floor = datetime.strptime(since, "%Y-%m-%d").replace(tzinfo=timezone.utc).timestamp()
    cursors = journal.read_cursors(root)
    resolved: dict[str, projects.Project | None] = {}
    candidates: list[tuple[float, dict]] = []
    not_located: list[str] = []
    unparsed = {"claude": 0, "codex": 0}
    for client, path in transcripts.list_transcripts(home):
        stat = path.stat()
        entry = cursors.get(str(path))
        if entry and int(entry.get("size", -1)) == stat.st_size:
            continue
        if entry is None:
            limit_age = floor if floor is not None else now - LOOKBACK_SECONDS
            if stat.st_mtime < limit_age:
                continue
        cwd = transcripts.peek_cwd(client, path)
        if cwd not in resolved:
            resolved[cwd] = resolve_project(root, cwd)
        project = resolved[cwd]
        if project is None:
            not_located.append(str(path))
            continue
        if not project.opted_in:
            continue
        if project_filter and project_filter not in (project.project_id, project.root):
            continue
        session = transcripts.parse(client, path)
        if not session.events and session.line_count >= UNPARSED_MIN_LINES:
            unparsed[client] += 1
            continue
        if transcripts.is_subagent(session) or transcripts.is_own_session(session):
            continue
        if transcripts.tool_call_count(session) < MIN_TOOL_CALLS:
            continue
        start = int((entry or {}).get("line", 0))
        end = transcripts.stable_end(session, now)
        if end <= start:
            continue
        if not any(start <= event.line < end for event in session.events):
            continue
        candidates.append(
            (
                stat.st_mtime,
                {
                    "client": client,
                    "session_id": session.session_id,
                    "path": str(path),
                    "project_id": project.project_id,
                    "project_root": project.root,
                    "from_line": start,
                    "to_line": end,
                },
            )
        )
    candidates.sort(key=lambda pair: pair[0])
    chosen = [item for _, item in candidates[:limit]]
    return {
        "sessions": chosen,
        "not_located": not_located,
        "unparsed": unparsed,
        "remaining": max(0, len(candidates) - limit),
    }


def record(home: Path, root: Path, args: argparse.Namespace) -> dict:
    """Derive project and session from the transcript itself, never from arguments."""
    path = transcript_path(home, args.path)
    project = resolve_project(root, transcripts.peek_cwd(args.client, path))
    if project is None or not project.opted_in:
        raise journal.JournalError("the session's project has not opted in")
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


def qualify(root: Path) -> list[dict]:
    rows = []
    for row in journal.qualifying(root):
        if not projects.is_opted_in(Path(row["root"])):
            continue
        slug = re.sub(r"[^a-z0-9]+", "-", row["project"].lower()).strip("-")
        rows.append({**row, "worktree": str(root / "worktrees" / slug)})
    return rows


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="harvest.py")
    parser.add_argument("--home", default=str(Path.home()))
    parser.add_argument("--state-dir", default=None)
    parser.add_argument("--gh", default="gh", help=argparse.SUPPRESS)
    commands = parser.add_subparsers(dest="command", required=True)

    commands.add_parser("begin-run")

    found = commands.add_parser("discover")
    found.add_argument("--project")
    found.add_argument("--since")
    found.add_argument("--limit", type=int, default=DEFAULT_LIMIT)

    digested = commands.add_parser("digest")
    digested.add_argument("--client", required=True, choices=("claude", "codex"))
    digested.add_argument("--path", required=True)
    digested.add_argument("--from-line", type=int, required=True)
    digested.add_argument("--to-line", type=int, required=True)

    commands.add_parser("patterns")

    recorded = commands.add_parser("record")
    for name in ("key", "kind", "path", "when", "effect"):
        recorded.add_argument(f"--{name}", required=True)
    recorded.add_argument("--client", required=True, choices=("claude", "codex"))
    recorded.add_argument("--what", default="")
    recorded.add_argument("--line", type=int, required=True)
    recorded.add_argument("--serious", action="store_true")

    commands.add_parser("qualify")
    commands.add_parser("proposed")

    status = commands.add_parser("set-status")
    status.add_argument("--key", required=True)
    status.add_argument("--project", required=True)
    status.add_argument("--status", required=True)
    status.add_argument("--link", default="")
    status.add_argument("--since", default="")

    cursor = commands.add_parser("commit-cursor")
    cursor.add_argument("--path", required=True)
    cursor.add_argument("--line", type=int, required=True)

    ended = commands.add_parser("end-run")
    ended.add_argument("--summary", default="{}")

    commands.add_parser("status")
    commands.add_parser("reconcile")

    for name in ("prepare-worktree", "discard-worktree"):
        commands.add_parser(name).add_argument("--project", required=True)
    committed = commands.add_parser("commit-fix")
    for name in ("project", "key", "message"):
        committed.add_argument(f"--{name}", required=True)
    published = commands.add_parser("publish")
    published.add_argument("--project", required=True)
    published.add_argument("--title", required=True)
    return parser


def run(args: argparse.Namespace) -> dict:
    root = journal.state_dir(args.state_dir)
    home = Path(args.home)
    if args.command == "begin-run":
        return {"started": journal.begin_run(root)}
    if args.command == "discover":
        return discover(home, root, args.project, args.since, args.limit)
    if args.command == "digest":
        session = transcripts.parse(args.client, transcript_path(home, args.path))
        return digest.build(session, args.from_line, args.to_line)
    if args.command == "patterns":
        return {"patterns": journal.list_patterns(root)}
    if args.command == "record":
        return record(home, root, args)
    if args.command == "qualify":
        return {"qualifying": qualify(root)}
    if args.command == "proposed":
        return {"proposed": journal.proposed(root)}
    if args.command == "reconcile":
        return publish.reconcile(root, args.gh)
    if args.command == "prepare-worktree":
        return publish.prepare(root, args.project, args.gh)
    if args.command == "commit-fix":
        return publish.commit(root, args.project, args.key, args.message)
    if args.command == "publish":
        return publish.publish(root, args.project, args.title, args.gh)
    if args.command == "discard-worktree":
        return publish.discard(root, args.project)
    if args.command == "set-status":
        journal.set_status(
            root, args.key, args.project, args.status, args.link, args.since
        )
        return {"ok": True}
    if args.command == "commit-cursor":
        path = transcript_path(home, args.path)
        with path.open("rb") as handle:
            total = sum(1 for _ in handle)
        size = path.stat().st_size if args.line >= total else 0
        journal.commit_cursor(root, str(path), args.line, size)
        return {"ok": True}
    if args.command == "end-run":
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
