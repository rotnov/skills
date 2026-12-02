"""Resolve the project a session's working directory belongs to."""

from __future__ import annotations

import re
import subprocess
from dataclasses import dataclass
from pathlib import Path


@dataclass
class Project:
    project_id: str
    root: str  # main checkout of a git repository; "" when the folder is not one

    @property
    def is_repo(self) -> bool:
        return bool(self.root)


def git(directory: Path, *args: str) -> str | None:
    try:
        done = subprocess.run(
            ["git", "-C", str(directory), *args],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=10,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    return done.stdout.strip() if done.returncode == 0 else None


def existing_ancestor(path: Path) -> Path | None:
    for candidate in (path, *path.parents):
        if candidate.is_dir():
            return candidate
    return None


def normalize_remote(url: str) -> str:
    text = url.strip().rstrip("/")
    text = re.sub(r"\.git$", "", text)
    scp = re.match(r"^[\w.-]+@([\w.-]+):(.+)$", text)
    if scp:
        text = f"{scp[1]}/{scp[2]}"
    else:
        text = re.sub(r"^\w+://(?:[^@/]+@)?", "", text)
    return text.lower()


def resolve(cwd: str) -> Project | None:
    """The project of a working directory.

    A folder outside any repository is still a project, identified by its
    path: its sessions count toward recurrence, but nothing can be proposed
    there. A folder that no longer exists resolves through its nearest
    existing ancestor only when that ancestor is inside a repository.
    """
    if not cwd:
        return None
    path = Path(cwd)
    start = existing_ancestor(path)
    if start is None:
        return None
    top = git(start, "rev-parse", "--show-toplevel")
    if not top:
        return Project(project_id=str(path.resolve()), root="") if path.is_dir() else None
    worktree_root = Path(top).resolve()
    common = git(worktree_root, "rev-parse", "--path-format=absolute", "--git-common-dir")
    main_root = worktree_root
    if common and Path(common).name == ".git":
        main_root = Path(common).parent.resolve()
    url = git(worktree_root, "config", "--get", "remote.origin.url")
    project_id = normalize_remote(url) if url else str(main_root)
    return Project(project_id=project_id, root=str(main_root))
