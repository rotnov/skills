# Learning

Learning runs in the background. Once a day it reads the Claude Code and Codex
transcripts already on your machine, in every project, records what went wrong
or worked well in one local journal, and, when a pattern recurs, prepares a
fix for the project where it happened. It then asks you about each fix, one at
a time, and opens a draft pull request only when you say yes. There is nothing
to start or stop.

## Install the skill

Paste this into your agent:

```text
Set up Learning for me: fetch and follow this guide https://github.com/rotnov/skills/blob/main/skills/learning/README.md
```

Or install it yourself, once per machine, and then ask your agent for
`learning setup`:

```bash
npx --yes "skills@>=1.7.4" add rotnov/skills --skill learning -a claude-code codex --global --copy -y
```

## Requirements

Git, `uv`, and an authenticated `gh` CLI. A client that can run a daily
scheduled task, or a headless agent command for the operating system's
scheduler. Transcripts are read from the machine they were written on;
sessions that ran elsewhere are not seen.

## What it does and does not do

- Reads the sessions of every project on the machine, taking projects in
  turn, in batches of 30 and up to 150 sessions a run. What is left, and any
  session that aged out of the 14-day window unread, is shown in the run
  summary and in `learning status`. It never copies transcript text into the
  journal or a pull request.
- Keeps the journal on this machine, outside every repository.
- Prepares a fix only when a pattern recurs in 2 or more sessions, in any of
  your projects, or once when a single error was serious.
- Publishes nothing on its own. Each fix is shown to you with its diff, and
  you answer yes, no, or never for this project.
- On yes, opens one draft pull request for that fix. It never merges.
- Changes only the project where the pattern happened; a lesson whose owner
  is elsewhere is reported, not edited.

This version replaces the manual recorder: starting, resuming, flushing, and
ending a recording no longer exist.

## Use

- `learning status` shows the last run, the patterns found, and what is
  waiting for your answer.
- `learning review` asks about the waiting fixes now, one at a time.
- `learning harvest` runs the harvest now instead of waiting for the daily
  run.

For agent instructions, see [SKILL.md](SKILL.md).

## Setup guide for agents

You are an AI agent asked to set up this skill.

1. Install it globally for Claude Code and Codex with the skills CLI 1.7.4 or newer:
   `npx --yes "skills@>=1.7.4" add rotnov/skills --skill learning -a claude-code codex --global --copy -y`.
2. Read the installed [SKILL.md](SKILL.md) and run its `learning setup`
   operation. Create the daily automation in the client's own scheduler when
   it has one, so the user sees and manages it in the application; ask for the
   time first.
3. Report anything missing with the exact fix, then run `learning status` and
   show the result.
