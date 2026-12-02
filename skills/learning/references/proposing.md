# Proposing a fix

Read this when `qualify` returns at least one row in step 7.

Work on one project at a time, with the strongest available model. Each
`qualify` row gives the pattern (`key`, `kind`, `what`), the project `root`,
the `worktree` path to use, the counts `in_project` and `elsewhere`, and
`evidence` from this project only.

## Worktree

Run `prepare-worktree --project <project>`. The helper fetches the project,
creates the worktree under the journal folder, never in a checkout the user
is using, and starts it from the open `learning/harvest` pull request if
there is one, otherwise from the default branch. It returns `worktree`,
`body_file`, `base`, and `open_pull_request`. Edit files only inside
`worktree`.

## Resolve the owner

View the evidence only through the helper: `digest` with the evidence
`client` and `path`, and a window of about 40 lines around its `line`. Never
open a transcript directly, and never look at another project's sessions.
Then find where a different
enforceable rule would have prevented the behaviour (or, for a technique,
where the procedure belongs): the project's root instruction file, a document
it routes to, or a project skill or agent. Prefer an existing topic owner over
growing the root file, and a mechanical check (a hook, lint, test, or CI gate)
over prose where one is possible.

If the owner is outside the project, such as an installed third-party skill or
a global instruction, make no edit. List the lesson in the pull request under
"Owner outside this project" if the project has one this run, and run
`set-status` with `declined` and the link text `owner outside project`, so the
pattern is offered again only after it recurs.

## Audit existing coverage

1. Does a current rule already cover it?
2. Is the wording ambiguous, contradictory, duplicated, or on the wrong
   trigger?
3. Would a stricter rule conflict with another workflow?
4. Can compliance be checked mechanically?

Choose one outcome: **add**, **replace**, **consolidate**, or **no edit** (the
rule was adequate and merely ignored). Replacing or consolidating keeps every
existing requirement. For **no edit**, run `set-status declined` and mention
it in the run summary.

## Write the lesson

General enough to stop the pattern, actionable without the original session,
testable, and minimal. Keep canonical commands and names that are part of the
rule; drop incident-only detail.

## Commit and pull request

- One `commit-fix --project --key --message` per pattern, so a single fix can
  be dropped in review. The helper starts the commit subject with the pattern
  key; the next run's `reconcile` finds the fix by that key. It refuses an
  empty change and a project without a git identity.
- Follow the project's own conventions for titles and labels when its
  instruction file defines them. The unattended run has no shell, so it does
  not run the project's checks; they run in the project's CI on the draft
  pull request, which is why it stays a draft until the user reviews it.
- Write the description to `body_file`, then run `publish --project --title`.
  It pushes, opens the draft pull request or updates the open one, removes
  the worktree, and returns the link. Description, per
  fix: the pattern key, what happens, the outcome, and the counts from the
  row as "`in_project` in this project, `elsewhere` in other projects". Then
  the section "Owner outside this project".
- Cite no issue-tracker keys and no other project's name or session id.
