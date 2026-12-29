# Offline sequence tutoring

**Scope:** explicit Persian teaching requests about arithmetic/geometric
sequences and recurrence indexing, not a general tutor or a new reasoning
authority. The canonical CognitiveSystem checks the bounded tutor parser
before the autonomous mission and tool adapters; the pipeline ingests the
natural turn normally and persists the reply and trace once. Lesson and
exercise state lives in the existing conversation references and is not
approved knowledge or evidence of the system learning a skill.

Examples of supported requests:
- می‌خوام اول فرق دنباله حسابی و هندسی رو یاد بگیرم
- به من دنباله هندسی را درس بده
- روابط بازگشتی را توضیح بده
- با مثال ساده‌ترش کن
- حالا یک تمرین بده ولی جوابش رو نگو
- تمرین دنباله هندسی با جمله اول ۷ و نسبت ۳ و شماره جمله ۶ بده
- راهنمایی کن / جوابم ۱۷۰۱ / جوابش رو بگو / تمرین بعدی بده

Examples and practice parameters vary with turn number; custom exercises use
the supplied signed integers, distinguish additive difference from
multiplicative ratio, and limit first term to ±100, difference/ratio to ±10
and index to 2–12. The result is computed exactly; a wrong answer receives a
hint, including common indexing or wrong operation errors where detectable,
rather than the solution. Correct answers and explicit solution requests show
the derivation and can record calculation provenance. Review and human
approval remain untouched; tutoring itself cannot grant learning credit.

The state survives runtime restart, but expires on unrelated turns, commands,
and system learning missions. Bare numbers are grades only with an active
exercise. This intentionally doesn't parse arbitrary math prose, fractional
ratios, general recurrences, arbitrary education subjects, or compound tutor
requests. It does not establish broad natural-language understanding.

Tests exercise the public IranRuntime, offline restart, exact provenance,
actual previous failure transcript, unrelated intent isolation, and independent
iterative recurrence oracles across varied signed inputs.
