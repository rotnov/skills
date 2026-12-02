# Root-Cause Tracing

Read this when a failure has more than one plausible cause or the origin is
not established by a single evidence-backed hop.

## Provenance

The backward-tracing method is adapted from
[`obra/superpowers`](https://github.com/obra/superpowers/blob/b36e0829c6d0140e93cfef2ca599b1b07d4a7797/skills/systematic-debugging/root-cause-tracing.md)
at commit `b36e0829c6d0140e93cfef2ca599b1b07d4a7797`, distributed under the
MIT License and copyright Jesse Vincent. The confidence and fix-placement
framing was also informed by internal iEvo evolution guidance used with author
permission; no source text is redistributed and no MIT license is implied for
that internal source.

## Trace to the source

1. State the observable symptom and cite where it surfaced.
2. Identify the code, instruction, decision, or tool output that directly
   produced it.
3. Inspect that source and ask what produced its behavior.
4. Repeat one evidence-backed hop at a time until reaching the earliest point
   where a different enforceable decision would have prevented the failure.

Write the chain earliest to latest:

```text
origin <- intermediate decision <- immediate cause <- symptom
```

Do not stop at a reviewer who missed the problem, an agent that followed an
instruction, or a call site that merely exposed bad upstream state. Those are
observation or execution points unless the evidence shows they owned the
preventive contract.

## Choose the owner

Terminate the trace at one of these owners:

- a root session-wide instruction;
- a routed repository governance document;
- a project-local skill or agent;
- upstream behavior that requires a verified local adaptation;
- user discipline or an external constraint.

The owner is the earliest point that both caused the behavior and can enforce
the correction. A user-discipline termination is informational: it does not
justify changing repository governance.

## Handle uncertainty

Rate confidence from the evidence, not from how attractive the proposed fix
looks:

- **High:** one supported origin remains after inspecting the chain.
- **Medium:** alternatives exist, but evidence clearly favors one earlier
  owner.
- **Low:** multiple origins remain equally plausible or a required hop cannot
  be verified.

Recommend a single edit only at medium or high confidence. At low confidence,
show the competing chains and identify the evidence needed to distinguish
them. Never convert uncertainty into a new rule.

## Return a falsifiable result

Report the symptom, immediate cause, backward chain, origin, confidence,
canonical owner, rejected alternatives, and the smallest correction at that
owner. Every hop must cite evidence that another reviewer can inspect.
