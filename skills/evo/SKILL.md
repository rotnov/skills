---
name: evo
description: Analyze a coding-agent mistake, trace it to the earliest preventable governance owner, and propose a minimal durable correction. Use when the user identifies an agent error, invokes evo, or asks to prevent a recurring failure.
---

# Evo

Turn a demonstrated failure into the smallest correction that prevents its
recurrence. The project's current instructions and skills are authoritative;
issue trackers and version-control history carry historical rationale.

## 1. Capture the failure

Identify the observable symptom and evidence. If the failure is unclear, ask
for the missing example before proposing governance changes. Classify it as a
code, process, communication, safety, or style error.

Do not treat a review comment, user interpretation, or remembered event as
proof. Re-read the relevant source and reproduce or verify the condition when
possible.

## 2. Trace the root cause

Trace backward through the actual decision and execution chain. Start at the
observable symptom, identify its immediate cause, then repeatedly ask what
produced that behavior. Inspect the cited code, instruction, review, or tool
output at every hop. Do not stop at the place where the problem surfaced, the
reviewer who missed it, or the agent that executed an earlier instruction.
Stop only at the earliest point where a different enforceable decision would
have prevented the failure.

For a non-trivial or branching investigation, read
[references/root-cause-tracing.md](references/root-cause-tracing.md) before
choosing the owner.

The trace must report:

- the symptom and immediate cause;
- the backward chain to the earliest preventable point;
- the canonical owner of that point;
- error classification and confidence;
- plausible alternatives and why they are not the primary owner.

Confidence describes the evidence supporting the trace. Recommend one owner
only when confidence is medium or high. If evidence leaves equally plausible
origins, show the competing traces and ask the user to choose; do not turn an
uncertain diagnosis into a governance edit.

Valid termination owners are a root session-wide rule, a routed governance
document, a project-local skill or agent, an upstream behavior requiring a
local adaptation, or user discipline. User-discipline findings are
informational and do not authorize repository edits.

## 3. Formulate the lesson

Draft a rule that is:

- general enough to prevent the failure pattern rather than narrate one event;
- actionable without access to the original conversation;
- testable through an observable check;
- minimal, with no redundant examples or historical prose.

Remove incident-only identifiers. Retain canonical commands, paths, API names,
and invocation names when they are part of the reusable contract.

## 4. Resolve the canonical owner

Read the project's root instruction file (such as `AGENTS.md` or `CLAUDE.md`)
and the routing it defines, then open the source that owns the failed
behavior. Prefer an existing routed document or invocable skill over expanding
the root file. Refer to skills by invocation name, not by their storage path.

Audit existing coverage before drafting a change:

1. Does a current rule already prohibit the failure?
2. Is the wording ambiguous, contradictory, duplicated, or attached to the
   wrong trigger?
3. Would a stricter rule conflict with another workflow or permission model?
4. Can compliance be checked mechanically or through a precise review test?

Choose exactly one outcome:

- **add** when no rule covers the pattern;
- **replace** when the owning rule is incomplete or ambiguous;
- **consolidate** when overlapping rules can drift;
- **no governance edit** when the existing contract was adequate and merely
  ignored.

Replacement and consolidation must preserve every existing prohibition and
requirement. When the owner is upstream behavior, verify the source, immutable
revision, and license, then use the project's skill-authoring workflow for the
local adaptation.

## 5. Proposal gate

Before editing, show the user:

- the trace, confidence, and canonical owner;
- existing overlap or contradiction;
- the exact proposed diff and chosen outcome;
- why weaker wording would not prevent recurrence;
- the repository-wide diagnostic and any remediation it finds;
- alternatives and remaining uncertainty.

Get explicit approval for the diff. Approval of the lesson alone does not
authorize deleting or merging existing rules.

## 6. Apply and validate

Edit only the approved canonical owner. When the project keeps equivalent
instructions for several agent clients, update every semantic sibling
together. Edit one client adapter only when the divergence is genuinely
client-specific and documented in that adapter.

Run the proposed diagnostic across the repository. Report every existing
violation, but do not silently expand the approved remediation scope. Fix
approved instances; otherwise leave an explicit follow-up or justified
carve-out in the owning rule.

Follow the validation, review, and pull-request workflows the project's
instructions define. Evo grants no independent authority to change an issue
tracker, commit, push, or publish.

## 7. Hand off

Report the lesson, canonical owner, changed files, diagnostic result,
validation, and any approved follow-up. Keep the summary concise; durable
history already lives in the issue tracker and version control.
