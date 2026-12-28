"""Bounded, query-local categorical deduction over explicit Persian premises.

This is a proof-producing skill, not a second brain, knowledge importer or
general Persian parser. It only claims conclusions of fully parsed premises.
No answer from the scenario is written into the durable knowledge graph.
"""
from collections import deque
from dataclasses import dataclass
import re

# Exact, bounded nominal grammar. A marked plural suffix is inflection,
# not a synonym: arbitrary lexical endings such as «ان» and «ی» remain
# untouched. No inferred unstated universals from bare plural sentences.
TERM = r"[^\W\d_][\w‌-]{0,39}"
COPULA = re.compile(r"(?:\s+|‌)(است|هست|باشد|اند|هستند|نیست|نباشد|نیستند)$")
QUANTIFIER = re.compile(r"^(هر|هیچ|همه(?:ٔ|‌ی)?|تمام(?:ی|ٔ)?|کلیه(?:ٔ|‌ی)?)\s+")
PLURAL = re.compile(r"(?:‌|\s+)(ها(?:ی)?)(?=\s|$)")
INDEFINITE = re.compile(r"(?:‌|\s+)ای$")
RESERVED = {"هر", "هیچ", "آیا", "اگر", "پس", "یک", "است", "نیست", "هست",
            "باشد", "نباشد", "همه", "تمام", "تمامی", "کلیه", "بعضی", "برخی",
            "اند", "هستند", "نیستند", "و", "یا", "که", "نه", "فقط", "تنها",
            "شاید", "احتمالا", "احتمالاً", "ممکن", "معمولا", "معمولاً",
            "بیشتر", "کمتر", "تقریبا", "تقریباً", "گاهی", "اکثر", "چند",
            "جز", "به", "از", "در", "با", "برای", "را", "مثل", "اما", "ولی",
            "آن", "این", "آنها", "آن‌ها", "ها", "های", "ای", "بسیاری", "باید", "نباید", "می‌تواند", "می‌توانند", "نمی‌تواند", "حتی", "تقریباً"}
NEGATIVE = {"نیست", "نباشد", "نیستند"}
PLURAL_COPULA = {"اند", "هستند", "نیستند"}


def _nominal(value, *, category=False, indefinite=False):
    """Return an exact class/name or None; retain every lexical modifier."""
    value = value.strip()
    if indefinite:
        value = INDEFINITE.sub("", value)
    if category:
        value = PLURAL.sub("", value)
    elif PLURAL.search(value):
        return None
    words = value.split()
    if not 1 <= len(words) <= 4 or any(
            word in RESERVED or not re.fullmatch(TERM, word) for word in words):
        return None
    return " ".join(words)


def _pair(body, quantifier):
    # «یک» is an explicit predicate boundary, including multiword terms.
    explicit = re.split(r"\s+یک\s+", body)
    if len(explicit) == 2:
        return tuple(explicit)
    if len(explicit) > 2:
        return None
    words = body.split()
    if len(words) == 2:
        return tuple(words)
    # Without an explicit separator, a marked subject suffix can delimit a
    # *single-token* predicate. Refuse multiple possible splits, rather than
    # flattening e.g. «پرنده مهاجر» into «پرنده».
    if quantifier:
        possibilities = []
        for i in range(1, len(words)):
            left, right = " ".join(words[:i]), " ".join(words[i:])
            if len(right.split()) != 1:
                continue
            if (re.search(r"(?:‌|\s+)ها$", left)
                    or (quantifier in ("هر", "هیچ") and INDEFINITE.search(left))):
                possibilities.append((left, right))
        if len(possibilities) == 1:
            return possibilities[0]
    return None

@dataclass(frozen=True)
class PremiseResult:
    status: str
    answer: str
    proof: tuple[str, ...] = ()
    premises: tuple[str, ...] = ()


def parse_premise(clause):
    clause = re.sub(r"\s+", " ", str(clause).strip().replace("ي", "ی").replace("ك", "ک"))
    if len(clause) > 400:
        return None
    copula = COPULA.search(clause)
    if not copula:
        return None
    ending = copula[1]
    body = clause[:copula.start()].strip()
    q = QUANTIFIER.match(body)
    quantifier = q[1] if q else None
    if q:
        body = body[q.end():]
    positive = ending not in NEGATIVE
    # «همه X، Y نیستند» can mean not-all rather than none. Require
    # unambiguous «هیچ» or the established singular «هر ... نیست».
    if (quantifier == "هیچ" and positive
            or quantifier not in (None, "هر", "هیچ") and not positive
            or quantifier in (None, "هر") and ending in PLURAL_COPULA):
        return None
    pair = _pair(body, quantifier)
    if not pair:
        return None
    raw_a, raw_b = pair
    a = _nominal(raw_a, category=bool(q), indefinite=quantifier in ("هر", "هیچ"))
    b = _nominal(raw_b, category=bool(q))
    if not a or not b:
        return None
    # A marked plural subject is not a single named instance, nor is
    # «هر X‌ها» a supported distributive singular construction.
    if quantifier == "هر" and PLURAL.search(raw_a):
        return None
    return ("rule" if q else "fact", a, b, positive)


def is_explicit_categorical(clause):
    """Scope trusted extraction to explicit categories or «X یک Y» facts."""
    return bool(QUANTIFIER.match(str(clause).strip()) or " یک " in str(clause))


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
