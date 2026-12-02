"""Git and pull-request operations of the harvester.

They live here, not in the agent's shell, so every call is built from fixed
argument lists. One fix is one pattern in one project: its own worktree, its
own branch `learning/<pattern key>`, and, after the user says yes, its own
draft pull request.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from pathlib import Path

import journal

BRANCH_PREFIX = "learning/"
LINK_RE = re.compile(r"^https://[^\s/]+/[^\s/]+/[^\s/]+/pull/\d+$")
DIFF_LIMIT = 6000


class PublishError(journal.JournalError):
    """A git or pull-request operation failed or was refused."""


def gh_command() -> str:
    return os.environ.get("LEARNING_GH") or "gh"


def run(argv: list[str], cwd: Path | None = None, check: bool = True) -> str:
    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0", "GH_PROMPT_DISABLED": "1"}
    try:
        done = subprocess.run(
            argv,
            cwd=str(cwd) if cwd else None,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            stdin=subprocess.DEVNULL,
            env=env,
            timeout=300,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        raise PublishError(f"{describe(argv)} failed: {error}") from error
    if check and done.returncode != 0:
        detail = (done.stderr or done.stdout).strip().splitlines()
        raise PublishError(
            f"{describe(argv)} failed: {detail[-1] if detail else done.returncode}"
        )
    return done.stdout.strip()


def describe(argv: list[str]) -> str:
    words = [Path(argv[0]).name, *argv[1:]]
    if len(words) > 2 and words[1] == "-C":
        words = [words[0], *words[3:]]
    return " ".join(words[:3])


def slug(project: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", project.lower()).strip("-")


def branch(key: str) -> str:
    return f"{BRANCH_PREFIX}{key}"


def worktree_path(state: Path, project: str, key: str) -> Path:
    return state / "worktrees" / slug(project) / key


def body_path(state: Path, project: str, key: str) -> Path:
    return state / "worktrees" / slug(project) / f"{key}.body.md"


def entry(state: Path, project: str, key: str) -> tuple[dict, dict]:
    if not journal.KEY_RE.match(key):
        raise PublishError(f"invalid pattern key: {key!r}")
    pattern = journal.load(state, key)
    if pattern is None or project not in pattern["projects"]:
        raise PublishError(f"unknown pattern or project: {key} / {project}")
    state_entry = pattern["projects"][project]
    root = state_entry.get("root") or ""
    if not root or not Path(root).is_dir():
        raise PublishError(f"project is not a git checkout on this machine: {project}")
    return pattern, state_entry


def default_branch(root: Path) -> str:
    output = run(["git", "-C", str(root), "ls-remote", "--symref", "origin", "HEAD"])
    match = re.search(r"ref: refs/heads/(\S+)\s+HEAD", output)
    if not match:
        raise PublishError("cannot determine the default branch of origin")
    return match[1]


def remove_worktree(root: Path, path: Path) -> None:
    if path.exists():
        run(["git", "-C", str(root), "worktree", "remove", "--force", str(path)], check=False)
        shutil.rmtree(path, ignore_errors=True)
    run(["git", "-C", str(root), "worktree", "prune"], check=False)


def cleanup(state: Path, project: str, key: str, root: Path) -> None:
    remove_worktree(root, worktree_path(state, project, key))
    body_path(state, project, key).unlink(missing_ok=True)


def prepare(state: Path, project: str, key: str) -> dict:
    pattern, state_entry = entry(state, project, key)
    if project in journal.muted(state):
        raise PublishError(f"project is muted: {project}")
    if project not in journal.qualifying_projects(pattern):
        raise PublishError("this pattern does not qualify in this project")
    root = Path(state_entry["root"])
    path = worktree_path(state, project, key)
    run(["git", "-C", str(root), "fetch", "-q", "--prune", "origin"])
    base = default_branch(root)
    cleanup(state, project, key, root)
    path.parent.mkdir(parents=True, exist_ok=True)
    run(["git", "-C", str(root), "worktree", "add", "-q", "--detach", str(path), f"origin/{base}"])
    return {
        "worktree": str(path),
        "body_file": str(body_path(state, project, key)),
        "base": base,
    }


def commit(state: Path, project: str, key: str, message: str) -> dict:
    entry(state, project, key)
    path = worktree_path(state, project, key)
    if not path.is_dir():
        raise PublishError("no worktree for this fix; run prepare-fix first")
    if not body_path(state, project, key).is_file():
        raise PublishError(
            f"write the pull-request description to {body_path(state, project, key)} first"
        )
    for setting in ("user.name", "user.email"):
        if not run(["git", "-C", str(path), "config", setting], check=False):
            raise PublishError("no git identity configured for this project")
    run(["git", "-C", str(path), "add", "-A"])
    if not run(["git", "-C", str(path), "status", "--porcelain"]):
        raise PublishError("nothing to commit")
    subject = f"{key}: {journal.one_line(message)}"
    run(["git", "-C", str(path), "commit", "-q", "-m", subject])
    journal.set_status(state, key, project, "ready")
    return {"commit": run(["git", "-C", str(path), "rev-parse", "HEAD"])}


def discard(state: Path, project: str, key: str) -> dict:
    _, state_entry = entry(state, project, key)
    cleanup(state, project, key, Path(state_entry["root"]))
    return {"ok": True}


def pending(state: Path) -> dict:
    """Fixes that are committed locally and wait for the user's answer."""
    rows = []
    for row in journal.with_status(state, "ready"):
        project, key = row["project"], row["key"]
        pattern = journal.load(state, key)
        path = worktree_path(state, project, key)
        body = body_path(state, project, key)
        if pattern is None or not path.is_dir() or not body.is_file():
            # The prepared fix was lost; let the next harvest prepare it again.
            journal.set_status(state, key, project, "open")
            continue
        items = journal.counted(pattern, project)
        diff = run(["git", "-C", str(path), "show", "--format=", "--patch", "HEAD"])
        rows.append(
            {
                "key": key,
                "project": project,
                "what": pattern["what"],
                "title": run(["git", "-C", str(path), "log", "-1", "--format=%s"]),
                "in_project": len(
                    {(i["client"], i["session"]) for i in items if i["project"] == project}
                ),
                "elsewhere": len(
                    {(i["client"], i["session"]) for i in items if i["project"] != project}
                ),
                "description": body.read_text(encoding="utf-8"),
                "diff": diff[:DIFF_LIMIT],
                "diff_truncated": len(diff) > DIFF_LIMIT,
            }
        )
    return {"pending": rows}


def open_pull_request(key: str, path: Path, base: str, title: str, body: Path) -> str:
    gh = gh_command()
    head = branch(key)
    ref = f"refs/heads/{head}"
    remote = run(["git", "-C", str(path), "ls-remote", "origin", ref]).split()
    lease = f"--force-with-lease={ref}:{remote[0] if remote else ''}"
    run(["git", "-C", str(path), "push", "-q", lease, "origin", f"HEAD:{ref}"])
    listed = run(
        [gh, "pr", "list", "--head", head, "--state", "open", "--json", "url"], cwd=path
    )
    existing = json.loads(listed or "[]")
    if existing:
        return existing[0]["url"]
    output = run(
        [gh, "pr", "create", "--draft", "--base", base, "--head", head,
         "--title", title, "--body-file", str(body)],
        cwd=path,
    )
    return output.splitlines()[-1].strip()


def answer(state: Path, project: str, key: str, decision: str) -> dict:
    if decision not in ("yes", "no", "mute"):
        raise PublishError("decision must be yes, no, or mute")
    _, state_entry = entry(state, project, key)
    if state_entry["status"] != "ready":
        raise PublishError("this fix is not waiting for an answer")
    root = Path(state_entry["root"])
    if decision == "yes":
        path = worktree_path(state, project, key)
        body = body_path(state, project, key)
        if not path.is_dir() or not body.is_file():
            journal.set_status(state, key, project, "open")
            raise PublishError("the prepared fix was lost; it will be prepared again")
        title = run(["git", "-C", str(path), "log", "-1", "--format=%s"])
        url = open_pull_request(key, path, default_branch(root), title, body)
        journal.set_status(state, key, project, "proposed", url)
        cleanup(state, project, key, root)
        return {"decision": "yes", "url": url}
    declined = [key]
    if decision == "mute":
        journal.set_muted(state, project, True)
        declined = [
            row["key"] for row in journal.with_status(state, "ready") if row["project"] == project
        ]
    for item in declined:
        cleanup(state, project, item, root)
        note = "project muted by user" if decision == "mute" else "declined by user"
        journal.set_status(state, item, project, "declined", note)
    return {"decision": decision, "declined": declined}


def reconcile(state: Path) -> dict:
    gh = gh_command()
    changes, failures = [], []
    for row in journal.with_status(state, "proposed"):
        link = row["link"]
        try:
            if not LINK_RE.match(link):
                raise PublishError("not a pull-request link")
            view = json.loads(
                run([gh, "pr", "view", link, "--json", "state,mergedAt,closedAt"])
            )
        except (PublishError, ValueError) as error:
            failures.append({"key": row["key"], "project": row["project"], "error": str(error)})
            continue
        if view.get("state") == "MERGED":
            status, since = "resolved", view.get("mergedAt") or ""
        elif view.get("state") == "CLOSED":
            status, since = "declined", view.get("closedAt") or ""
        else:
            continue
        journal.set_status(state, row["key"], row["project"], status, link, since)
        changes.append({"key": row["key"], "project": row["project"], "status": status})
    return {"changes": changes, "failures": failures}
