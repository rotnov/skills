# Journal

Read this when creating a pattern key in step 5, or when the user asks what
the journal holds.

The journal lives outside every repository, in the user's state directory
(`learning` under `$XDG_STATE_HOME`, by default `.local/state` in the home
directory; under `%LOCALAPPDATA%` on Windows). It never leaves the machine,
so it keeps full references: project, session id, transcript path, and line
number, one JSON file per pattern. It still holds no transcript text. Read it
through the helper (`status`, `patterns`, `qualify`, `pending`), not by
opening files. Line numbers are counted from 0.

## Pattern key

- kebab-case, 3 to 6 words, built as `<area>-<class>-<trigger>`;
- abstract and stable: no names of people, projects, or sessions, no paths,
  hosts, ticket or pull-request numbers, dates, or product names;
- `<area>` is one of `brief`, `docs`, `skill`, `review`, `ci`, `git`, `code`,
  `test`, `deploy`, `tooling`.

Synthetic examples: `git-ready-claimed-while-behind`,
`ci-failure-retried-blindly`, `deploy-preview-via-script`.

## Description

Two or three sentences for `--what`: the behaviour, its trigger, and where in
the work it shows. It must let a later run recognise the same pattern from a
differently worded finding, so name the trigger precisely. The description
is copied into pull requests of every affected project, so the key's rules
apply to it too: no names of people, projects, or sessions, no paths, hosts,
or ticket numbers.

## Guard

The helper decides; do not recount by hand. A pattern qualifies in a project
when the occurrences since that project's last resolution or decline come from
2 or more sessions in any projects, or include a serious one, and at least one
of them is from that project. A technique qualifies only by recurrence.
Sessions started in a folder that is not a git repository are recorded and
count toward recurrence, but nothing can be proposed there. A muted project
is still read and counted, and never offered a fix.

## Status per project

`open`, `ready` (a fix is prepared locally and waits for the user's answer),
`proposed` (the user said yes and a pull request carries the fix), `resolved`
(merged), or `declined` (the user said no, the pull request was closed, or no
edit was right). After `resolved` or `declined` only later
occurrences count, and the pattern must qualify again before it is proposed
again.
