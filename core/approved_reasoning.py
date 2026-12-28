"""Use double-approved categorical knowledge to solve new local problems.

No generated responses, unapproved bundles, or user history are proof
sources. Current hypothetical premises are used for one question only.
The existing categorical solver owns the proof; this module selects
bounded, provenance-checked input, not a parallel reasoning authority.
"""
from collections import defaultdict, deque
from dataclasses import dataclass
import re

from core.premise_reasoning import parse_premise, solve_premises
from persistence import load_critical_json


@dataclass(frozen=True)
class ApprovedDeduction:
    status: str
    answer: str
    proof: tuple = ()
    source_ids: tuple = ()


def _normalize(text):
    return str(text or "").replace("ي", "ی").replace("ك", "ک").strip()


def _query(text):
    # Explicit scope or a complete hypothetical question avoids turning
    # ordinary factual yes/no questions into categorical claims. "تأیید" and "تایید" are both common spellings.
    text = _normalize(text)
    prefix = re.match(r"^(?:با|طبق|بر اساس)\s+دانش\s+ت[اأ]یید(?:‌| )?شده\s*[،,]?\s*", text)
    explicit = prefix is not None
    if not explicit and not text.startswith("اگر "):
        return None
    rest = text[prefix.end():] if explicit else text
    if len(rest) > 4000 or not rest.endswith(("؟", "?")):
        return ((), None) if explicit else None
    rest = re.sub(r"^اگر\s+", "", rest)
    parts = re.split(r"\s*(?:[.؛;،,]|\s+و\s+)\s*", rest[:-1])
    parts = [p.strip() for p in parts if p.strip()]
    if not parts or len(parts) > 65:
        return ((), None) if explicit else None
    target = re.fullmatch(r"(?:پس\s+)?آیا\s+(.+)", parts[-1])
    premises = tuple(parts[:-1])
    if not target or not all(parse_premise(p) for p in premises):
        return ((), None) if explicit else None
    parsed_target = parse_premise(target.group(1))
    if not explicit and (not premises or parsed_target is None):
        return None
    return premises, parsed_target


def _approved_claims(runtime):
    """Read committed bundle claims, cross-check each against its approved gate."""
    bundles = load_critical_json(runtime.trusted_knowledge_path, [])
    records = {}
    candidates = []
    for bundle in bundles:
        if not isinstance(bundle, dict):
            continue
        pid = bundle.get("gate_proposal_id")
        # Reduce gate reads to categorical candidates only.
        categorical = []
        for agreement in bundle.get("agreements") or []:
            if not isinstance(agreement, dict):
                continue
            claim = _normalize(agreement.get("claim")).rstrip(".").strip()
            if parse_premise(claim):
                categorical.append(claim)
        if pid and categorical:
            candidates.append((bundle, str(pid), categorical))
    gate_ids = {pid for _, pid, _ in candidates}
    approved = runtime.learning_gate.approved_page(limit=len(gate_ids), proposal_ids=gate_ids)
    decisions = {row["proposal_id"]: row for row in approved["items"]}
    reviews = load_critical_json(runtime._chatgpt_review_path(), [])
    reviewed_and_approved = {
        str(row.get("gate_proposal_id") or row.get("proposal_id"))
        for row in reviews if isinstance(row, dict)
        and row.get("review_status") == "reviewed"
        and row.get("chatgpt_decision") == "learn"
        and row.get("human_decision") == "approved"
        and row.get("status") == "approved"
    }
    for bundle, pid, categorical in candidates:
        row = decisions.get(pid)
        if (pid not in reviewed_and_approved or not row or row.get("status") != "approved"
                or row.get("kind") != "trusted_knowledge.bootstrap"):
            continue
        payload = row.get("payload") or {}
        if (payload.get("proposal_id") != bundle.get("proposal_id")
                or payload.get("status") != "ready_for_review"):
            continue
        authorized = {_normalize(a.get("claim")).rstrip(".").strip()
                      for a in payload.get("agreements", []) if isinstance(a, dict)}
        for claim in categorical:
            if claim not in authorized:
                continue
            # Older bootstrap versions could cluster inverse rules just by
            # word overlap. Require the approved payload's two independent
            # extracted source claims to agree structurally as well.
            proposition = parse_premise(claim)
            corroboration = set()
            for source in payload.get("sources") or []:
                if not isinstance(source, dict) or not source.get("extraction_complete"):
                    continue
                domain = source.get("domain")
                if domain and any(parse_premise(_normalize(value).rstrip(".؛")) == proposition
                                  for value in (source.get("claims") or [])):
                    corroboration.add(domain)
            if len(corroboration) >= 2:
                records.setdefault(claim, set()).add(str(pid))
    return records


def _select(premises, learned, target, max_rules=512):
    """Keep the entire relevant connected component, never silently truncate.

    Unrelated learned people and categories cannot contaminate a proof.
    Exclusion/contrapositive need edges in both directions for selection,
    but the solver itself preserves logical direction.
    """
    subject_kind, subject, category, _ = target
    relevant = set(premises)
    edges = defaultdict(list)
    seeds = {category}
    if subject_kind == "rule":
        seeds.add(subject)
    for line in set(premises) | set(learned):
        kind, a, b, _ = parse_premise(line)
        if kind == "rule":
            edges[a].append((b, line))
            edges[b].append((a, line))
        elif subject_kind == "fact" and a == subject:
            seeds.add(b)
            relevant.add(line)
    if len(relevant) > max_rules:
        return None
    visited = set(seeds)
    queue = deque(sorted(seeds))
    while queue:
        node = queue.popleft()
        for other, line in sorted(edges[node]):
            relevant.add(line)
            if len(relevant) > max_rules:
                return None
            if other not in visited:
                visited.add(other)
                queue.append(other)
    return tuple(sorted(relevant))


def deduce_approved(runtime, text):
    parsed = _query(text)
    if parsed is None:
        return None
    premises, target = parsed
    if target is None:
        return ApprovedDeduction("UNKNOWN", "UNKNOWN: یک سؤال منطقی صریح بعد از «با دانش تأییدشده» لازم است.")
    learned = _approved_claims(runtime)
    selected = _select(premises, learned, target)
    if selected is None:
        return ApprovedDeduction("UNKNOWN", "UNKNOWN: زنجیرهٔ دانش مرتبط بیش از حد پردازش مطمئن این سؤال است.")
    result = solve_premises(selected, target)
    if result is None:
        return ApprovedDeduction("UNKNOWN", "UNKNOWN: شواهد تأییدشدهٔ کافی ندارم.")
    # A proof made entirely from current hypothetical inputs is not learned
    # transfer. Even if its answer is true, do not attach learned provenance.
    proof = result.proof
    source_ids = tuple(sorted({pid for line in proof if line not in premises
                               for pid in learned.get(line, ())}))
    if not source_ids:
        if result.status == "CONFLICT":
            return ApprovedDeduction("CONFLICT", result.answer, proof)
        return ApprovedDeduction("UNKNOWN", "UNKNOWN: برای این نتیجه زنجیره‌ای از دانش قبلاً تأییدشده ندارم.")
    if result.status == "CONFLICT":
        answer = result.answer.replace("فرض‌ها", "شواهد")
    elif result.status == "UNKNOWN":
        answer = "UNKNOWN: دانش تأییدشده برای تعیین نتیجه کافی نیست."
    else:
        answer = result.answer.replace("طبق فرض‌ها", "طبق دانش تأییدشده و فرض‌های فعلی")
    return ApprovedDeduction(result.status, answer, proof, source_ids)
