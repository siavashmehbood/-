# Knowledge acquired once, used on new problems

Previously a categorical rule that was learned from source documents was
stored as text, not available to the runtime's categorical proof engine. In
addition, short complete rules were discarded by source extraction and
word-overlap clustering could mistake a converse rule for corroboration.

This upgrade connects the existing learning gate to the existing premise
solver. It does not add a brain or language model. A short, complete
categorical claim is eligible for review; two sources must agree on the
direction, entities and polarity, not merely share words. Before reasoning,
the runtime checks the approved bundle, exact gate payload, two independent
source claims, and completed reviewer/human decisions. Legacy overlap-only
claims do not become categorical inference rules.

Example (fictional categories):
1. Two independent sources state «هر نوا یک رانا است».
2. Two independent sources state «هر رانا یک تارا است».
3. Each proposal passes the reviewer and explicit human approval.
4. With internet disabled, ask «اگر آوا یک نوا است، آیا آوا یک تارا است؟».
   IRAN uses the new premise and both approved implications to prove the
   answer. The same approach works for a novel individual without reteaching
   the rules. Use «با دانش تأییدشده، آیا ...؟» to explicitly scope a query.

At no point do raw user statements or generated answers become approved
rules. Hypothetical premises are turn-local. Unapproved/missing evidence
yields UNKNOWN, inverse implications do not follow, and conflicting approved
rules produce a conflict instead of choosing the newest. Provenance is
recorded in the trace and event; quoting a proof is not itself awarded XP.

Evaluation: public IranRuntime before and after actual fixture reviewer +
human approval; 30 novel individuals after restart; negative queries,
inverse rules, conflict, pending/reviewer-only learning, tampered bundles,
legacy overlap, direct gate flag without reviewer/human record. Fixtures
simulate the reviewer, not a live provider. The first two learned rules are
real persisted approval objects in the test runtime. The existing 250-case
hypothetical proof oracle continues to guard the shared solver.

Limits: explicit single-token category/entity grammar, bounded relevant
component of 512 premises, not unrestricted learning or open-ended
language understanding. Live provider access and the user's device are
not exercised by these tests.
