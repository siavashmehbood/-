# Persian categorical language and proof scope

The existing CognitiveSystem reasoning path now accepts natural, explicit
Persian quantification and nominal inflection without a model or another
decision owner. The proof engine and its consequences remain the same.

Before: the public-runtime audit could not parse this case:
«تمام گنجشک‌ها پرنده‌اند و هیچ پرنده‌ای پستاندار نیست. سهره یک گنجشک است. آیا سهره پستاندار است؟»
After: the result is REFUTED, with all three original premises as evidence,
not animal-specific knowledge. It does not insert the hypothetical into memory.

- Universal: هر / همه / تمام / تمامی / کلیه, with marked plural suffix
  ها / های (ZWNJ or space), singular or plural copulas, and explicit exclusions
  with هیچ, including marked indefinite suffix ای. An explicit negative
  singular هر clause retains its previous exact implication meaning.
- Nominal classes/names with up to four lexical words can use explicit یک
  to separate subject and predicate. Modifiers are retained exactly; being
  a پرنده does not establish being a پرنده مهاجر.
- No guessed stripping of lexical endings ان or ی, or unmarked attached ها.
  Such inflections, irregular plurals, free-form syntax, ambiguous
  multiword boundaries, existential quantifiers, and ambiguous negative
  همه clauses do not become stronger logical claims. No converses or
  inferred generic universals from a bare plural statement.
- The same parser canonicalizes categorical claims in the trusted knowledge
  bootstrap. Only exact matching structured claims share categorical
  corroboration; inverse or differently polarized claims do not.
  The existing independent-source, reviewer, human and durable Learning
  Gate requirements still apply, and source IDs come from the actual proof.
- Compound question routing leaves full quantified premise chains intact.

Verification: public runtime cases include the audit, unseen vocabulary,
multiword classes, false converses, contradictions, universal queries and
explicit scoped continuation; 240 seeded randomized paraphrased finite
problems are checked against exhaustive independent truth valuations.
Separate tests check abstention for ambiguous language, and actual
reviewer/human-gated paraphrase transfer in an isolated runtime. These
controlled-language results are not general Persian understanding or AGI.
