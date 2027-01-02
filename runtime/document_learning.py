"""Local-only, source-bound conditional-rule candidates.

The existing reviewer and LearningGate are the only approval path. A selected
document line is not a fact, and selecting it does not authorize transmission.
The Gate's approved payload is the durable premise; no separate learned store.
"""
import hashlib
import json
import re

from core.approved_reasoning import _select
from core.document_logic import CitedPremise, parse_selected, reason_cited
from core.premise_reasoning import is_explicit_categorical, parse_premise
from persistence import StateCorruptionError, load_critical_json
from runtime.document_answers import completed_snapshot
from security.review_privacy import DOCUMENT_PREMISE_KIND

KIND = DOCUMENT_PREMISE_KIND


def source_payload(runtime, goal, line):
    if type(goal) is not int or type(line) is not int or goal < 1 or line < 1:
        raise ValueError("شناسهٔ هدف و سطر معتبر لازم است.")
    snapshot = completed_snapshot(runtime, goal)
    if snapshot.count != len(snapshot.lines):
        raise ValueError("شاهد محدود شده؛ جستجوی دقیق‌تری لازم است.")
    if line not in dict(snapshot.lines):
        raise ValueError("سطر انتخابی در شاهد موجود نیست.")
    raw = dict(snapshot.lines)[line]
    statement = parse_selected(raw)
    if parse_premise(statement)[0] != "rule":
        raise ValueError("در این مرحله فقط قاعدهٔ کلی دسته‌ای قابل پیشنهاد است.")
    return {"source": "local_document", "local_only": True,
            "goal": "فرض دسته‌ای مستند", "domain": "general",
            "goal_id": goal, "line": line, "scope": snapshot.scope,
            "digest": snapshot.digest, "text": raw, "statement": statement}


def valid_payload(runtime, payload):
    try:
        return payload == source_payload(runtime, payload["goal_id"], payload["line"])
    except (ValueError, TypeError, KeyError, ArithmeticError, StateCorruptionError):
        return False


def select_candidate(runtime, goal, line, *, create=True):
    payload = source_payload(runtime, goal, line)
    # The same source bytes and line observed by a different search are not
    # another learning request; preserve the original provenance and decision.
    key = lambda p: tuple(p.get(k) for k in ("scope", "digest", "line", "text", "statement"))
    for row in load_critical_json(runtime._chatgpt_review_path(), []):
        if row.get("kind") == KIND and row.get("source") == "learning_candidate":
            old = row.get("payload") or {}
            if key(old) == key(payload):
                if not valid_payload(runtime,old) or not valid_candidate_identity(row,old):
                    raise ValueError("رسید پیشنهاد قبلی معتبر نیست.")
                return row
    if not create:
        return None
    row=runtime.queue_learning_candidate(KIND, payload, "قاعدهٔ مشروط از سند محلی؛ ارسال خارجی مجاز نیست.")
    if (row.get("payload")!=payload or row.get("kind")!=KIND
            or row.get("source")!="learning_candidate" or not valid_candidate_identity(row,payload)):
        raise ValueError("رسید پیشنهاد قبلی معتبر نیست.")
    return row


def valid_candidate_identity(row, payload):
    canonical = json.dumps({"kind": KIND, "payload": payload}, ensure_ascii=False, sort_keys=True, default=str)
    return row.get("proposal_id") == "candidate_" + hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:20]


def valid_gate_identity(pid, payload):
    canonical = json.dumps(payload, ensure_ascii=False, sort_keys=True, default=str)
    return pid == "learn_" + hashlib.sha256((KIND+"|"+canonical).encode("utf-8")).hexdigest()[:20]


def approved_premises(runtime):
    from runtime.local_document_reviewer import valid_local_review
    reviews = load_critical_json(runtime._chatgpt_review_path(), [])
    candidates = [r for r in reviews if r.get("kind") == KIND and r.get("source") == "learning_candidate"
                  and r.get("status") == "approved"]
    if len(candidates) > 256:
        raise ValueError("تعداد فرض‌های مستند بیش از حد بررسی مطمئن است.")
    ids = {r.get("gate_proposal_id") for r in candidates if r.get("gate_proposal_id")}
    if len(ids) != len(candidates):
        raise ValueError("رسید تأیید فرض‌های مستند ناقص است.")
    gates = runtime.learning_gate.approved_page(limit=len(ids), proposal_ids=ids)["items"]
    by_id = {r["proposal_id"]: r for r in gates}
    records = {}
    for review in candidates:
        pid = review["gate_proposal_id"]
        gate = by_id.get(pid)
        p = review.get("payload") or {}
        human_event=runtime._review_decision_journal_store().decision_event(review["proposal_id"],"human")
        if (not valid_local_review(runtime,review) or not human_event or human_event.get("decision")!="approved"
                or review.get("human_decision") != "approved" or not review.get("human_source")
                or not review.get("human_decided_at") or not gate
                or gate.get("kind") != KIND or gate.get("payload") != p
                or not valid_payload(runtime, p) or not valid_candidate_identity(review,p)
                or not valid_gate_identity(pid,p)):
            raise ValueError("رسید تأیید فرض مستند معتبر نیست.")
        records.setdefault(p["statement"], []).append((pid, p))
    return records


def deduce(runtime, query):
    # A separate explicit scope prevents conditional local premises from
    # becoming trusted world knowledge or silently influencing other answers.
    m = re.fullmatch(r"(?:اگر (.+?)[،,] )?آیا (.+?)[؟?]", query)
    if not m:
        raise ValueError("پرسش دسته‌ای صریح با «آیا» و علامت سؤال لازم است.")
    given = ()
    if m[1]:
        given = (parse_selected(m[1]),)
    target = parse_premise(m[2])
    if target is None or not is_explicit_categorical(m[2]):
        raise ValueError("نتیجهٔ دسته‌ای صریح لازم است.")
    records = approved_premises(runtime)
    selected = _select(given, records, target, max_rules=8)
    if selected is None:
        return "UNKNOWN: بیش از ۸ مقدمهٔ مرتبط وجود دارد؛ نتیجه‌ای اعلام نمی‌کنم.", "UNKNOWN"
    pool = []
    for s in selected:
        if s in given:
            pool.append(CitedPremise(0, "فرض فعلی", "", 0, s, s))
        else:
            _, p = records[s][0]
            pool.append(CitedPremise(p["goal_id"], p["scope"], p["digest"], p["line"], p["text"], s))
    if not pool or not any(p.goal_id for p in pool):
        return "UNKNOWN: فرض مستند تأییدشدهٔ مرتبطی در دسترس نیست.", "UNKNOWN"
    result, _ = reason_cited(tuple(pool), m[2])
    used = [p for p in pool if p.goal_id and p.statement in result.proof]
    if not used or result.status == "UNKNOWN":
        return "UNKNOWN: فرض‌های مستند تأییدشده برای این نتیجه کافی نیستند.", "UNKNOWN"
    rows = ["نتیجه فقط مشروط به فرض‌های مستند تأییدشده و فرض فعلی است؛ حقیقت بیرونی تأیید نشده.", result.answer]
    for p in used:
        for pid, source in records[p.statement]:
            rows.append(f"• {source['scope']}، سطر {source['line']} (هدف {source['goal_id']}، شاهد {source['digest'][:16]}، تأیید {pid}): {source['text']}")
    rows.append("شواهد تاریخی‌اند؛ فایل‌ها دوباره خوانده نشدند.")
    return "\n".join(rows), "PASS" if result.status in {"ENTAILED", "REFUTED"} else "UNKNOWN"


def handle_document_learning(runtime, intent):
    if intent.action == "document_learning_invalid":
        return "برای پیشنهاد قاعده بنویس: «پیشنهاد یادگیری از هدف ۱ سطر ۲».", "NOT_EXECUTED"
    if intent.action == "document_learned_query_invalid":
        return "بنویس: «استنتاج از فرض‌های مستند تأییدشده: اگر آوا یک نوا است، آیا آوا یک تارا است؟».", "NOT_EXECUTED"
    try:
        if intent.action == "document_learned_query":
            return deduce(runtime, intent.query)
        if intent.action not in {"document_learning","document_learning_status","document_learning_cancel","document_learning_review"}:
            return None
        row = select_candidate(runtime, intent.goal_id, intent.line_refs[0][1],create=intent.action=="document_learning")
        if row is None:
            return "پیشنهاد یادگیری برای این شاهد ثبت نشده.", "NOT_EXECUTED"
        if intent.action=="document_learning_review":
            from runtime.local_document_reviewer import review_candidate
            row=review_candidate(runtime,row)
        if intent.action=="document_learning_cancel":
            if row.get("status")=="approved":
                return "پیشنهاد قبلاً تأیید شده؛ لغو پیشنهاد، دانش تأییدشده را حذف نمی‌کند.", "NOT_EXECUTED"
            if row.get("status")!="rejected":
                result=runtime.reject_learning(row["proposal_id"])
                if not result.get("ok"):
                    return "لغو پیشنهاد انجام نشد.", "NOT_EXECUTED"
                row=runtime.chatgpt_learning_review_status(row["proposal_id"])["row"]
        p = row["payload"]
        status = row.get("status")
        if status in {"human_pending","approved"}:
            from runtime.local_document_reviewer import valid_local_review
            if not valid_local_review(runtime,row):
                return "رسید بازبینی محلی معتبر نیست؛ فرض قابل تأیید یا استفاده نیست.", "NOT_EXECUTED"
        if status=="approved":
            if p["statement"] not in approved_premises(runtime):
                return "رسید تأیید فرض مستند معتبر نیست.", "NOT_EXECUTED"
        states = {"approved": "تأییدشده برای استنتاج مشروط، نه حقیقت عمومی.",
                  "rejected": "این پیشنهاد رد شده و دوباره ثبت نشد.",
                  "human_pending": "بازبینی ساختاری آفلاین ثبت شد؛ منتظر تأیید صریح انسان. هنوز یادگرفته نشده؛ حقیقت گزاره بررسی نشده."}
        message = states.get(status, "در صف محلی، منتظر بازبینی مجاز و سپس تأیید انسان؛ هنوز یادگرفته نشده.")
        return (f"پیشنهاد {row['proposal_id']}: {p['statement']}\n"
                f"منشأ: {p['scope']}، سطر {p['line']} (هدف {p['goal_id']}، شاهد {p['digest'][:16]}).\n"
                f"{message}\nارسال به ناظر خارجی مجاز نیست؛ این انتخاب به تنهایی تأیید نیست.",
                "PASS")
    except ValueError as exc:
        return str(exc), "NOT_EXECUTED"
    except (ArithmeticError, TypeError, KeyError, StateCorruptionError):
        return "UNKNOWN: شاهد یا تأیید قابل بررسی نیست؛ نتیجه‌ای اعلام نمی‌کنم.", "UNKNOWN"
