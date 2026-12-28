# Verified read-only autonomous execution

At master 69f40b4a, injecting a failed observation
`{"ok": false, "error": "fixture failure"}` into the actual supervisor
produced `verified=True` and advanced an active goal to step 1. Non-null return
values were mistaken for evidence. A generic five-step checklist could also
mark an unrelated arbitrary objective complete after repeated project reads.

This change distinguishes tool receipt, validated observation, and completed
objective. All three read-only supervisor/recovery paths share result-schema
validation in the existing verification module. Project summaries must have
consistent counts, inventories must have unique relative paths, and memory
search receives the intended query. Explicit failure, error, exceptions,
unapproved action, and wrong result shape do not pass. A valid empty read is
different from failure.

In the chat/GUI, run `/inspect-project` for one bounded inspection with a
verified report or explicit reassessment status. Retrying resumes the same
active inspection. No indefinite background loop is started.

Only a named supported read-only project inspection (e.g. «بررسی ساختار پروژه»
or `inspect project structure`) can complete this particular autonomous
procedure. The five stages now have real success criteria: inventory,
independent summary counts, cross-check, repeat cross-check for changes,
and a verified report. Both cross-checks must agree on total and extension
counts. Report includes count, per-extension counts, path-list digest and
whether the inventory changed. No file contents are changed. Unrelated goals
(e.g. building a new program) remain unsupported, not falsely completed.
No new write/tool authority is granted.

Durable state uses atomic persistence and is bound to the goal and plan.
Old unverified numeric counters for active goals cannot mark it complete;
steps restart with actual evidence. On failed observations or mismatched
counts the step remains pending for reassessment, and a later valid read can
resume. No progress is fabricated across restart. Previously completed
legacy goal records are not rewritten.

Supervisor learning requires a validated result that actually observes the
changed/added/removed paths, plus the existing learning gate and other
requirements. A novel label alone is not evidence.

Tests inject errors, false receipts, malformed data, inconsistent inventory,
permission denial, unknown write goals, legacy counters and recovery after
restart through IranRuntime, plus the real read-only inventory workflow.
Existing test doubles now supply the real result shape rather than generic
"ok" acknowledgments. This validates a specific real read-only procedure;
it is not unrestricted autonomous computer operation.
