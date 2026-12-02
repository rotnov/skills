# Proposing a fix

Read this when `qualify` returns at least one row in step 7.

Work on one project at a time, with the strongest available model. Each
`qualify` row gives the pattern (`key`, `kind`, `what`), the project `root`,
the `worktree` path to use, the counts `in_project` and `elsewhere`, and
`evidence` from this project only.

## Worktree

Fetch the default branch in the project's main checkout (`root`), then work
only in the row's `worktree` path, never in a checkout the user is using.

- An open pull request from `learning/harvest` exists: add the worktree on
  that branch as fetched from the remote, and push normally.
- None is open: create the worktree with the branch reset to the fetched
  default branch (`git worktree add -B learning/harvest <worktree>
  origin/<default>`), and push with `--force-with-lease`, since an earlier
  merged or closed round may have left the branch behind.

Remove the worktree when the push is done.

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

- One commit per pattern, so a single fix can be dropped in review. The
  commit subject starts with the pattern key; the next run finds the fix in
  the merged pull request by that key.
- Follow the project's own conventions for titles, labels, and required
  checks when its instruction file defines them. Run the project's validation
  before pushing.
- Open the pull request as a draft, or update the open one. Description, per
  fix: the pattern key, what happens, the outcome, and the counts from the
  row as "`in_project` in this project, `elsewhere` in other projects". Then
  the section "Owner outside this project".
- Cite no issue-tracker keys and no other project's name or session id.
