# Scheduling the daily run

Read this when running `learning setup`, or when `learning status` must say
whether the daily run is set up.

## Setup steps

1. Check `git`, `uv`, and `gh auth status`; report anything missing with the
   exact fix.
2. Run the helper's `status` once. It confirms the helper works.
3. Ask the user for the daily time. Do not create anything before they
   confirm it.
4. Create one daily automation as described below and tell the user its name
   and how to pause or remove it.
5. Tell the user what to expect: runs appear under that automation; a run
   that has fixes to offer ends with a question, and they answer in that run.

## In the client's own scheduler (preferred)

When the client lets you create a recurring scheduled task that the user can
see and manage in the application, use it. Create exactly one task for the
whole machine:

- name `learning-harvest`, daily at the confirmed time;
- prompt, exactly:
  `learning-harvest-run: Run the learning skill's harvest operation. If fixes
  are waiting for my answer, end by asking me about the first one.`

Each run of such a task is its own session, listed under the task. That is
expected: the run is where the user answers. A run with nothing to ask
archives itself when the client offers that (see `learning review`).

Before creating it, look for an existing task with this name and update it
instead of adding a second one.

The run uses the agent's current sign-in and usage limits. When the sign-in
has expired or the limit is reached, runs fail until that is resolved;
`learning status` shows the last successful run, so a gap is visible. Do not
create or store a separate token.

## Without a client scheduler

Where the client has no scheduler the agent can use, offer the operating
system's scheduler running the agent headless once a day (launchd on macOS, a
systemd user timer or cron on Linux, Task Scheduler on Windows). A headless
run cannot ask questions, so the user answers later with `learning review` in
any session.

With Claude Code, replacing `<helper>` with the absolute path of
`scripts/harvest.py`, and `<state>` with the `state_dir` that `status` prints:

```text
claude -p "learning-harvest-run: Run the learning skill's harvest operation." --no-session-persistence --model sonnet --permission-mode acceptEdits --add-dir "<state>/worktrees" --allowedTools "Bash(uv run --no-project --python 3.12 <helper> *)" Read Glob Grep Edit Write Agent
```

- Run it from an empty folder made for this purpose, such as `<state>/run`,
  never from the home directory: the folder the agent starts in is readable
  and editable by the run.
- The allow-list is the whole permission of the unattended run: the helper at
  its exact path, file tools, and subagents. It has no general shell, `git`,
  or `gh` access; the helper performs those operations itself. Do not widen
  the list.
- `--no-session-persistence` keeps the run from being saved as a session.
- Use the absolute path of the agent executable; a scheduler runs with a
  minimal `PATH`.
- Name the entry `learning-harvest`.
