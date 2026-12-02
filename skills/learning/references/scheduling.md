# Scheduling the daily run

Read this when running `learning setup`, or when `learning status` must say
whether the daily run is installed.

## Requirement

The daily run must not create a new chat for every run. Install a headless
run that saves no session; its result is the draft pull request and
`learning status`, not a conversation.

## Setup steps

1. Check `git`, `uv`, and `gh auth status`; report anything missing with the
   exact fix.
2. Run the helper's `status` once. It confirms the helper works and prints
   `state_dir`, the journal folder used below as `<state>`.
3. Ask the user for the daily time. Do not install anything before they
   confirm it.
4. Install one entry in the operating system's scheduler that runs the command
   below. Tell the user the entry's name and how to remove it.
5. Tell the user that a project joins by a project-level install of this
   skill, and give the install command from the README.

## The command

With Claude Code, replacing `<helper>` with the absolute path of
`scripts/harvest.py` and `<state>` with the journal folder:

```text
claude -p "learning-harvest-run: Run the learning skill's harvest operation and report one line." --no-session-persistence --model sonnet --permission-mode acceptEdits --add-dir "<state>/worktrees" --allowedTools "Bash(uv run --no-project --python 3.12 <helper> *)" Read Glob Grep Edit Write Agent
```

- The prompt comes directly after `-p`; the tool list is last because it
  takes any number of values.
- `--no-session-persistence` is what keeps the run from appearing as a chat.
- The allow-list is the whole permission of the unattended run: the helper
  at its exact path, file tools, and subagents. The run has no general shell,
  `git`, or `gh` access; the helper performs those operations itself with
  fixed arguments. `--add-dir` limits accepted edits to the harvest
  worktrees. Do not widen the list.
- `--model sonnet` sets the mid tier for the run; the skill requests the
  strongest model explicitly for the propose step.
- Run it from the user's home directory and use the absolute path of the
  agent executable; a scheduler runs with a minimal `PATH`.
- An interactive sign-in expires. For a scheduled run, create a long-lived
  token with `claude setup-token` and give it to the scheduler entry as the
  `CLAUDE_CODE_OAUTH_TOKEN` environment variable, stored where only the user
  can read it. Never write the token into the skill, the journal, or a log.

For another client, use its headless mode with session saving turned off and
an equivalent restriction. If it has none, tell the user and do not install a
run that opens a chat daily.

## Scheduler entry

- **macOS**: a launchd agent in the user's `Library/LaunchAgents` with
  `StartCalendarInterval`; load it with `launchctl bootstrap`. launchd runs a
  missed job at the next wake.
- **Linux**: a systemd user timer with `Persistent=true`, or a crontab line
  where systemd is unavailable (cron skips a missed run).
- **Windows**: a Task Scheduler task with "run as soon as possible after a
  missed start".

Name the entry `learning-harvest` everywhere so `learning status` can find it:
`launchctl print gui/<uid>/learning-harvest`, `systemctl --user status
learning-harvest.timer`, or `schtasks /Query /TN learning-harvest`.

## A client's own scheduler

Use the client's scheduled tasks only when the user asks for it, and only if
every run stays in one conversation; turn completion notifications off. If it
can only start a fresh chat per run, say so and offer the headless entry
instead.
