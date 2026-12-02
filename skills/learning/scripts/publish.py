"""Git and pull-request operations of the harvester.

They live here, not in the agent's shell, so the unattended run needs no
general git or gh permission: every call is built from fixed argument lists.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

import journal
import projects

BRANCH = "learning/harvest"


class PublishError(journal.JournalError):
    """A git or pull-request operation failed or was refused."""


def run(argv: list[str], cwd: Path | None = None) -> str:
    try:
        done = subprocess.run(
            argv,
            cwd=str(cwd) if cwd else None,
            capture_output=True,
            text=True,
            timeout=300,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        raise PublishError(f"{argv[0]} {argv[1] if len(argv) > 1 else ''} failed: {error}")
    if done.returncode != 0:
        detail = (done.stderr or done.stdout).strip().splitlines()
        raise PublishError(
            f"{' '.join(argv[:3])} failed: {detail[-1] if detail else done.returncode}"
        )
    return done.stdout.strip()


def slug(project: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", project.lower()).strip("-")


def project_root(state: Path, project: str) -> Path:
    for pattern in journal.load_all(state):
        entry = pattern["projects"].get(project)
        if entry:
            root = Path(entry["root"])
            if not projects.is_opted_in(root):
                raise PublishError(f"project has not opted in: {project}")
            return root
    raise PublishError(f"unknown project: {project}")


def worktree_path(state: Path, project: str) -> Path:
    return state / "worktrees" / slug(project)


def body_path(state: Path, project: str) -> Path:
    return state / "worktrees" / f"{slug(project)}.body.md"


def default_branch(root: Path) -> str:
    output = run(["git", "-C", str(root), "ls-remote", "--symref", "origin", "HEAD"])
    match = re.search(r"ref: refs/heads/(\S+)\s+HEAD", output)
    if not match:
        raise PublishError("cannot determine the default branch of origin")
    return match[1]


def open_pull_request(gh: str, root: Path) -> dict | None:
    output = run(
        [gh, "pr", "list", "--head", BRANCH, "--state", "open", "--json", "number,url"],
        cwd=root,
    )
    rows = json.loads(output or "[]")
    return rows[0] if rows else None


def remove_worktree(root: Path, path: Path) -> None:
    if path.exists():
        try:
            run(["git", "-C", str(root), "worktree", "remove", "--force", str(path)])
        except PublishError:
            shutil.rmtree(path, ignore_errors=True)
    run(["git", "-C", str(root), "worktree", "prune"])


def prepare(state: Path, project: str, gh: str) -> dict:
    root = project_root(state, project)
    path = worktree_path(state, project)
    run(["git", "-C", str(root), "fetch", "-q", "origin"])
    base = default_branch(root)
    pull = open_pull_request(gh, root)
    start = f"origin/{BRANCH}" if pull else f"origin/{base}"
    remove_worktree(root, path)
    path.parent.mkdir(parents=True, exist_ok=True)
    run(["git", "-C", str(root), "worktree", "add", "-q", "-B", BRANCH, str(path), start])
    return {
        "worktree": str(path),
        "body_file": str(body_path(state, project)),
        "base": base,
        "open_pull_request": pull["url"] if pull else None,
    }


def commit(state: Path, project: str, key: str, message: str) -> dict:
    if not journal.KEY_RE.match(key):
        raise PublishError(f"invalid pattern key: {key!r}")
    path = worktree_path(state, project)
    if not path.is_dir():
        raise PublishError("no harvest worktree; run prepare-worktree first")
    for setting in ("user.name", "user.email"):
        try:
            run(["git", "-C", str(path), "config", setting])
        except PublishError:
            raise PublishError("no git identity configured for this project") from None
    run(["git", "-C", str(path), "add", "-A"])
    staged = subprocess.run(
        ["git", "-C", str(path), "diff", "--cached", "--quiet"], check=False
    )
    if staged.returncode == 0:
        raise PublishError("nothing to commit")
    subject = f"{key}: {journal.one_line(message)}"
    run(["git", "-C", str(path), "commit", "-q", "-m", subject])
    return {"commit": run(["git", "-C", str(path), "rev-parse", "HEAD"])}


def publish(state: Path, project: str, title: str, gh: str) -> dict:
    root = project_root(state, project)
    path = worktree_path(state, project)
    body = body_path(state, project)
    if not path.is_dir():
        raise PublishError("no harvest worktree; run prepare-worktree first")
    if not body.is_file():
        raise PublishError(f"write the pull-request body to {body} first")
    base = default_branch(root)
    ahead = run(["git", "-C", str(path), "rev-list", "--count", f"origin/{base}..HEAD"])
    if int(ahead or "0") == 0:
        raise PublishError("nothing to publish")
    pull = open_pull_request(gh, root)
    if pull:
        run(["git", "-C", str(path), "push", "-q", "origin", BRANCH])
        run([gh, "pr", "edit", str(pull["number"]), "--body-file", str(body)], cwd=root)
        url = pull["url"]
    else:
        run(["git", "-C", str(path), "push", "-q", "--force-with-lease", "-u", "origin", BRANCH])
        output = run(
            [gh, "pr", "create", "--draft", "--base", base, "--head", BRANCH,
             "--title", journal.one_line(title), "--body-file", str(body)],
            cwd=root,
        )
        url = output.splitlines()[-1].strip()
    remove_worktree(root, path)
    body.unlink(missing_ok=True)
    return {"url": url}


def discard(state: Path, project: str) -> dict:
    root = project_root(state, project)
    remove_worktree(root, worktree_path(state, project))
    body_path(state, project).unlink(missing_ok=True)
    return {"ok": True}


def reconcile(state: Path, gh: str) -> dict:
    changes = []
    for row in journal.proposed(state):
        output = run(
            [gh, "pr", "view", row["link"], "--json", "state,mergedAt,closedAt,commits"]
        )
        view = json.loads(output)
        subjects = [c.get("messageHeadline", "") for c in view.get("commits") or []]
        carried = any(s.startswith(f"{row['key']}:") for s in subjects)
        if view.get("state") == "MERGED":
            status = "resolved" if carried else "declined"
            since = view.get("mergedAt") or ""
        elif view.get("state") == "CLOSED":
            status, since = "declined", view.get("closedAt") or ""
        else:
            continue
        journal.set_status(state, row["key"], row["project"], status, row["link"], since)
        changes.append({"key": row["key"], "project": row["project"], "status": status})
    return {"changes": changes}
