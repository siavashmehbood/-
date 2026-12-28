# Offline reasoning capability: explicit premises

The prior master (`899ffc1a`) could respond to a novel categorical problem with
UNKNOWN or an unrelated seed fact (Tehran). The cause was not missing knowledge
of those invented names: it did not have a proof procedure for such premises,
and chain synthesis allowed fact confidence to substitute for relevance.

The existing ReasoningPlanningEngine now supports a conservative categorical
grammar with forward implication, exclusion, contrapositive, shortest
premise chains, explicit contradictory premises, and honest unknown outcomes.
Example, with arbitrary class names:

> هر نوا یک رانا است. هر رانا یک تارا است. آوا یک نوا است. آیا آوا یک تارا است؟

The runtime answers yes and lists the three supplied premises. The inverse
does not follow. Negative statements and contradictions do not become positive
answers. An explicit continuation such as «با همین فرض‌ها آیا آوا یک رانا است؟»
can reuse the active problem across a restart. A non-problem turn clears the
active scope. These are hypothetical, not approved durable knowledge or XP.

The existing graph chain reasoner now requires explicit subject and relation
anchors, rejects unresolved competing live values and does not treat a
traversed related edge as a proof of an arbitrary transitive relation.

## Evaluation

- Fresh IranRuntime (symbolic mode, local language backend disabled) before/after
  examples are tested using invented categories and people; no network or model.
- 250 deterministic randomized sets of implications and premises compared to an
  independent exhaustive Boolean-valuation oracle. Definite answers must be
  sound, with no claim when the oracle cannot decide; proof lines must all be
  among the premises. Unknown is allowed for cases requiring reasoning beyond
  this proof procedure. This is a limited-domain check, not 250 human-rated
  conversations or comprehensive intelligence.
- Specific cases cover positive/negative queries, invalid converse, contradictions,
  cycles, alternate chains, punctuation, scope and restart.
- General graph tests cover confidence decoys, incomplete subject matching,
  unrelated relation and unresolved conflict.

Limits: single-token category/entity labels and explicit categorical grammar;
no unrestricted Persian semantics, quantifiers such as "some", general
mathematical proof, or open-ended planning. The normal pipeline handles
unsupported syntax. No new model, parallel brain, or remote reviewer dependency.
