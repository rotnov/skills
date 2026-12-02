"""Resolve a session's project and whether it opted in to learning."""

from __future__ import annotations

import json
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path


@dataclass
class Project:
    project_id: str
    root: str
    opted_in: bool


def git(directory: Path, *args: str) -> str | None:
    try:
        done = subprocess.run(
            ["git", "-C", str(directory), *args],
            capture_output=True,
            text=True,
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


def is_opted_in(root: Path) -> bool:
    if (root / ".agents" / "skills" / "learning").exists():
        return True
    if (root / ".claude" / "skills" / "learning").exists():
        return True
    lock = root / "skills-lock.json"
    if lock.is_file():
        try:
            skills = json.loads(lock.read_text(encoding="utf-8")).get("skills")
        except (ValueError, OSError):
            return False
        return isinstance(skills, dict) and "learning" in skills
    return False


def resolve(cwd: str) -> Project | None:
    if not cwd:
        return None
    start = existing_ancestor(Path(cwd))
    if start is None:
        return None
    top = git(start, "rev-parse", "--show-toplevel")
    if not top:
        return None
    worktree_root = Path(top).resolve()
    common = git(worktree_root, "rev-parse", "--path-format=absolute", "--git-common-dir")
    main_root = worktree_root
    if common and Path(common).name == ".git":
        main_root = Path(common).parent.resolve()
    url = git(worktree_root, "config", "--get", "remote.origin.url")
    project_id = normalize_remote(url) if url else str(main_root)
    opted_in = is_opted_in(worktree_root) or is_opted_in(main_root)
    return Project(project_id=project_id, root=str(main_root), opted_in=opted_in)
