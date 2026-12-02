# Evo

Turn a coding-agent mistake into the smallest durable correction. Evo captures
the failure with evidence, traces it backward to the earliest point where a
different enforceable decision would have prevented it, finds the instruction
file or skill that owns that point, checks existing coverage, and proposes one
minimal diff (add, replace, consolidate, or no edit). It edits only after you
approve the exact diff.

## Install the skill

Paste this into your agent:

```text
Set up Evo for me: fetch and follow this guide https://github.com/rotnov/skills/blob/main/skills/evo/README.md
```

Or install it yourself:

```bash
npx --yes "skills@>=1.7.4" add rotnov/skills --skill evo -a claude-code codex --global --copy -y
```

## Requirements

A project with agent instructions under version control (for example
`AGENTS.md`, `CLAUDE.md`, or project-local skills). No network access or
external tools are required. Evo never changes an issue tracker, commits,
pushes, or publishes on its own; it follows the project's own review and
pull-request workflows.

## Use

Ask your agent, for example:

> evo: you called the branch merge-ready while it was behind main. Make sure this does not happen again.

For agent instructions, see [SKILL.md](SKILL.md).

## Setup guide for agents

You are an AI agent asked to set up this skill.

1. Install it globally for Claude Code and Codex with the skills CLI 1.7.4 or newer:
   `npx --yes "skills@>=1.7.4" add rotnov/skills --skill evo -a claude-code codex --global --copy -y`.
2. Read the installed [SKILL.md](SKILL.md).
3. Tell the user it is ready and give one example request from the Use section.
