"""Bounded, query-local categorical deduction over explicit Persian premises.

This is a proof-producing skill, not a second brain, knowledge importer or
general Persian parser. It only claims conclusions of fully parsed premises.
No answer from the scenario is written into the durable knowledge graph.
"""
from collections import deque
from dataclasses import dataclass
import re

# Deliberately conservative grammar; arbitrary names/categories, not a list of
# benchmark entities. Single-token terms avoid silently misparsing modifiers.
TERM = r"[^\W\d_][\w‌-]{0,39}"
COPULA = r"(?:است|هست|باشد)"
NEG = r"(?:نیست|نباشد)"
UNIVERSAL = re.compile(rf"هر\s+({TERM})\s+(?:یک\s+)?({TERM})\s+({COPULA}|{NEG})$")
EXCLUSION = re.compile(rf"هیچ\s+({TERM})\s+(?:یک\s+)?({TERM})\s+{NEG}$")
MEMBER = re.compile(rf"({TERM})\s+(?:یک\s+)?({TERM})\s+({COPULA}|{NEG})$")
RESERVED = {"هر", "هیچ", "آیا", "اگر", "پس", "یک", "است", "نیست", "هست", "باشد", "نباشد", "همه", "بعضی", "برخی"}

@dataclass(frozen=True)
class PremiseResult:
    status: str
    answer: str
    proof: tuple[str, ...] = ()
    premises: tuple[str, ...] = ()


def parse_premise(clause):
    clause = clause.strip()
    for kind, pattern in (("rule", UNIVERSAL), ("exclude", EXCLUSION), ("fact", MEMBER)):
        match = pattern.fullmatch(clause)
        if not match:
            continue
        a, b = match.group(1), match.group(2)
        if a in RESERVED or b in RESERVED:
            return None
        if kind == "exclude":
            # Persian indefinite suffix is optional in «هیچ ...ای».
            if a.endswith("‌ای"):
                a = a[:-3]
            return "rule", a, b, False
        return kind, a, b, match.group(3) not in ("نیست", "نباشد")
    return None


def _closure(start, positive_rules, negative_rules, negative_start):
    """Breadth-first search returning shortest explicit proof for each class."""
    paths = dict(start)
    queue = deque(paths)
    while queue:
        a = queue.popleft()
        for b, line in positive_rules.get(a, ()):
            if b not in paths:
                paths[b] = paths[a] + (line,)
                queue.append(b)
    negative = dict(negative_start)
    for a, path in paths.items():
        for b, line in negative_rules.get(a, ()):
            negative.setdefault(b, path + (line,))
    # If A implies B and the premises prove not-B, they also prove not-A.
    # This is the contrapositive, not the invalid converse of a rule.
    incoming = {}
    for a, edges in positive_rules.items():
        for b, line in edges:
            incoming.setdefault(b, []).append((a, line))
    queue = deque(negative)
    while queue:
        b = queue.popleft()
        for a, line in incoming.get(b, ()):
            if a not in negative:
                negative[a] = negative[b] + (line,)
                queue.append(a)
    return paths, negative


def deduce(text, prior_premises=()):
    """Return None outside the supported explicit-premise question language."""
    text = str(text).strip().replace("ي", "ی").replace("ك", "ک")
    if len(text) > 4000 or not text.endswith(("؟", "?")):
        return None
    # Only an explicit continuation can reuse premises; a standalone
    # yes/no question is never treated as a hypothetical.
    followup = re.fullmatch(r"(?:با|طبق|در)\s+همین\s+فرض(?:‌ها| ها)\s*[،,]?[ ]*(آیا\s+.+[؟?])", text)
    if followup:
        if not prior_premises or len(prior_premises) > 64:
            return None
        text = ". ".join(prior_premises) + ". " + followup.group(1)
        if len(text) > 4000:
            return None
    text = re.sub(r"^اگر\s+", "", text)
    parts = re.split(r"\s*(?:[.؛;،,]|\s+و\s+)\s*", text[:-1])
    parts = [p.strip() for p in parts if p.strip()]
    if len(parts) < 2 or len(parts) > 65:
        return None
    premises = tuple(parts[:-1])
    query = re.fullmatch(r"(?:پس\s+)?آیا\s+(.+)", parts[-1])
    if not query:
        return None
    target = parse_premise(query.group(1))
    parsed = [parse_premise(p) for p in parts[:-1]]
    if target is None or not all(parsed) or not any(p[0] == "rule" for p in parsed):
        return None

    return solve_premises(premises, target)


def solve_premises(premises, target):
    """Shared proof engine; callers provide already scoped premises and target."""
    parsed = [parse_premise(p) for p in premises]
    if not target or not all(parsed):
        return None
    positive_rules, negative_rules = {}, {}
    positive_facts, negative_facts = {}, {}
    for (kind, a, b, polarity), line in zip(parsed, premises):
        if kind == "rule":
            store = positive_rules if polarity else negative_rules
            store.setdefault(a, []).append((b, line))
            if not polarity:
                store.setdefault(b, []).append((a, line))
        else:
            store = positive_facts if polarity else negative_facts
            store.setdefault(a, {}).setdefault(b, (line,))

    kind, a, b, wants_positive = target
    start = {a: ()} if kind == "rule" else positive_facts.get(a, {})
    negative_start = negative_facts.get(a, {}) if kind == "fact" else {}
    pos, neg = _closure(start, positive_rules, negative_rules, negative_start)
    label = f"هر {a}" if kind == "rule" else a
    claim = f"{label} یک {b}"
    # A universal implication with inconsistent premises on its class is not
    # reported as a meaningful vacuously true answer.
    if pos.keys() & neg.keys():
        conflict = sorted(pos.keys() & neg.keys())[0]
        proof = tuple(dict.fromkeys(pos[conflict] + neg[conflict]))
        return PremiseResult("CONFLICT", f"فرض‌ها دربارهٔ «{conflict}» متناقض‌اند؛ نتیجهٔ قطعی برای «{claim}» نمی‌دهم. شواهد: " + "؛ ".join(proof) + ".", proof, premises)
    positive, negative = pos.get(b), neg.get(b)
    if positive is None and negative is None:
        return PremiseResult("UNKNOWN", f"UNKNOWN: از فرض‌های داده‌شده نمی‌شود تعیین کرد که {claim} است یا نه. نبودِ اثبات، دلیل نادرستی نیست.", premises=premises)
    proven_positive = positive is not None
    proof = positive if proven_positive else negative
    verdict = "بله" if proven_positive == wants_positive else "خیر"
    sentence = f"{claim} {'است' if proven_positive else 'نیست'}"
    explanation = "؛ ".join(proof) if proof else "هر دسته زیرمجموعهٔ خودش است"
    return PremiseResult("ENTAILED" if verdict == "بله" else "REFUTED",
                         f"{verdict}، طبق فرض‌ها {sentence}. دلیل: {explanation}.", proof, premises)
