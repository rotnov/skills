# Proposing a fix

Read this when `qualify` returns at least one row in step 7.

Work on one row at a time, with the strongest available model. A row is one
pattern in one project: `key`, `kind`, `what`, `project`, the counts
`in_project` and `elsewhere`, and `evidence` from this project only. One row
becomes one fix: its own worktree, its own commit, and, if the user says yes
later, its own draft pull request.

## Worktree

Run `prepare-fix --project <project> --key <key>`. The helper fetches the
project and creates a worktree under the journal folder, from the project's
default branch, never in a checkout the user is using. It returns `worktree`,
`body_file`, and `base`. Edit files only inside `worktree`.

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
a global instruction, make no edit: run `discard-fix`, then `decline` with
the reason `owner outside project`, so the pattern is offered again only
after it recurs. Name the lesson and its owner in the run summary.

## Audit existing coverage

1. Does a current rule already cover it?
2. Is the wording ambiguous, contradictory, duplicated, or on the wrong
   trigger?
3. Would a stricter rule conflict with another workflow?
4. Can compliance be checked mechanically?

Choose one outcome: **add**, **replace**, **consolidate**, or **no edit** (the
rule was adequate and merely ignored). Replacing or consolidating keeps every
existing requirement. For **no edit**, run `discard-fix`, then `decline` with
the reason `rule exists`, and mention it in the run summary.

## Write the lesson

General enough to stop the pattern, actionable without the original session,
testable, and minimal. Keep canonical commands and names that are part of the
rule; drop incident-only detail.

## Commit and description

- Write the pull-request description to `body_file`: what happens, the
  outcome (add, replace, or consolidate), and the counts as "`in_project` in
  this project, `elsewhere` in other projects". Follow the project's own
  conventions for descriptions when its instruction file defines them. Cite
  no issue-tracker keys and no other project's name or session id.
- Run `commit-fix --project --key --message` with a short imperative message.
  The helper starts the commit subject with the pattern key, uses it as the
  pull-request title, and marks the fix as waiting for the user. It refuses
  an empty change, a missing description, and a project without a git
  identity.
- Nothing is pushed here. The user sees the diff in `learning review`; the
  project's checks run in its CI after the user says yes.
