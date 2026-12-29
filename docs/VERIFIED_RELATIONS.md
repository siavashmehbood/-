# Verified relation question answering

Before this change, independently corroborated, reviewed and human-approved
claims were available through exact topical recall, but the runtime could
not answer the concrete relation or combine them. For example, approved
claims "آریا در شهر بندری نوتار متولد شده است" and "شهر بندری نوتار در کشور
فرانسه قرار دارد" did not answer "پایتخت کشور محل تولد آریا کجاست؟".
The canonical pipeline now parses bounded explicit relational sentences,
resolves typed edges with exact subject matching and combines uniquely
established birth/build location → country → capital. The final answer
includes each actual source claim and the already existing local seed, and
source follow-ups retain those receipts across restart.

Supported direct relations include material, birthplace, place of manufacture,
country, capital, maker, and direct causes. Explicit causal statements
("قطع جریان الکتریکی باعث خاموش شدن دستگاه نوا می‌شود") can answer a
cause query, including a controlled nominalization for "چرا دستگاه نوا
خاموش می‌شود؟". Multiple independently recorded causes are not assumed to
be mutually exclusive. A cause and explicit negation of that cause, or
competing values of a uniquely requested path, make the answer uncertain.
No causal transitivity, inverse, scientific mechanism, synonym invention,
or out-of-scope inference occurs. Unsupported real-world why queries
(including water evaporation absent supported facts) remain unknown.
No facts were added to the existing local seed allowlist.

Authority is the same verified_bundle_claims gate: matching durable approved
payload, reviewer and human approval, and at least two independent source
claims. Only the original local seed tuples can supply seed edges, not
arbitrary mutable graph labels. The ordinary preexisting direct graph route
is preserved where no approved relation is present. Explicit scoped
approved-relation, causal, and nested queries do not use history or
untrusted graph labels. A final receipt must actually select an approved
topical claim before retrieval credit is recorded; path witnesses are not
evidence of retrieval mastery.

Tests compare real offline runtime failures with actual approved-bundle
transfers, held-out named relations, missing/contradictory/forged evidence,
compound answers, source provenance/restart and no false skill credit.
This does not supply a broad world-knowledge database or general semantic
parser.
