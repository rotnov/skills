# Learning

Learning runs in the background. Once a day it reads the Claude Code and Codex
transcripts already on your machine, records what went wrong or worked well in
one local journal, and, when a pattern recurs, proposes a fix as a draft pull
request in the project where it happened. There is nothing to start or stop;
you review a pull request.

## Install the skill

Paste this into your agent:

```text
Set up Learning for me: fetch and follow this guide https://github.com/rotnov/skills/blob/main/skills/learning/README.md
```

Or install it yourself, once per machine:

```bash
npx --yes "skills@>=1.7.4" add rotnov/skills --skill learning -a claude-code codex --global --copy -y
```

Then turn it on for a project with a project-level install, run inside that
project:

```bash
npx --yes "skills@>=1.7.4" add rotnov/skills --skill learning -a claude-code codex --copy -y
```

Only projects with a project-level install are harvested. The global install
provides the daily run; it harvests nothing by itself.

## Requirements

Git, `uv`, and an authenticated `gh` CLI. A headless agent command for the
daily run (with Claude Code: `claude -p`). Transcripts are read from the
machine they were written on; sessions that ran elsewhere are not seen.

## What it does and does not do

- Reads sessions of opted-in projects only, and never copies transcript text
  into the journal or a pull request.
- Keeps the journal on this machine, outside every repository.
- Proposes a fix only when a pattern recurs in 2 or more sessions, in any of
  your projects, or once when a single error was serious.
- Opens one draft pull request per project on the branch `learning/harvest`
  and adds to it while it is open. It never merges.
- Lists lessons whose owner is outside the project instead of editing them.

This version replaces the manual recorder: starting, resuming, flushing, and
ending a recording no longer exist.

## Use

- `learning status` shows the last run, the patterns found, and what is
  waiting for review.
- `learning harvest` runs the harvest now instead of waiting for the daily
  run.

For agent instructions, see [SKILL.md](SKILL.md).

## Setup guide for agents

You are an AI agent asked to set up this skill.

1. Install it globally for Claude Code and Codex with the skills CLI 1.7.4 or newer:
   `npx --yes "skills@>=1.7.4" add rotnov/skills --skill learning -a claude-code codex --global --copy -y`.
2. Read the installed [SKILL.md](SKILL.md) and run its `learning setup`
   operation. It installs one daily headless run; the run must not create a
   new chat every day, so do not use a scheduler that starts a fresh
   conversation per run.
3. Ask which projects to turn on and run the project-level install in each.
4. Report anything missing with the exact fix, then run `learning status` and
   show the result.
