# Transcript sources

Read this when `discover` or `digest` fails on a transcript, returns nothing
for a client you know was used, or reports paths under `not_located`.

`<home>` is the user's home directory. The helper reads these layouts; this
file is for diagnosing a mismatch, not for reading transcripts by hand.

## Claude Code

One JSONL file per session at
`<home>/.claude/projects/<encoded working directory>/<session id>.jsonl`.
Lines of type `user` and `assistant` carry `cwd`, `gitBranch`, `timestamp`,
`isSidechain`, and `message.content`: a string, or blocks of type `text`,
`tool_use` (`id`, `name`, `input`), and `tool_result` (`tool_use_id`,
`content`, `is_error`). Other line types are ignored. A forked or resumed
session contains rows copied from earlier sessions, which keep their original
`sessionId`; the helper skips a copied row while the original session's file
still exists, so one event is not counted twice and history whose original
file was removed is still read.
Subagent transcripts live in `<session id>/subagents/` and are not harvested
separately in this version.

## Codex

Sessions at `<home>/.codex/sessions/<YYYY>/<MM>/<DD>/rollout-*.jsonl`. Each
line has `type`, `timestamp`, and `payload`. The `session_meta` line carries
the session id and working directory. `response_item` payloads are `message`
(roles `user`, `assistant`, `developer`), `function_call` or
`custom_tool_call`, and their `..._output` counterparts. A tool call counts as
failed when its output carries a non-zero exit code. User-role messages that
begin with a client context block (`# AGENTS.md`, `# Response annotations`,
`## Referenced chats`, or a tag) are not the user's words and are skipped. A rollout whose
`session_meta` has `parent_thread_id` is a subagent and is skipped; one with
`forked_from_id` is counted as the same session as its origin.

## When the layout differs

Layouts change between client versions. `discover` counts under `unparsed`
the transcripts that have lines but yield no events. When that count is not
zero, list the folder, read the keys of one line (not its content), and
compare with the above. Report the difference in the run summary as a
source-map gap and continue with what did parse. Never patch the helper
during a harvest run and never read whole transcripts into the conversation;
the fix is a helper change with a fixture test, made in a normal session.

`not_located` counts transcripts whose working directory no longer exists and
was never seen inside a repository; `not_located_sample` shows a few paths.
They are skipped; report the count. A session started in an existing folder
that is not a repository is read and recorded under that folder's path.
`unparsed` counts transcripts of at least 20 lines that yield no events.
