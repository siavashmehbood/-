"""Offline review of a conditional premise, never a factual-world review.

A second, deliberately narrower token grammar must agree with the reasoning
parser on the exact observed source. The certificate is recomputed at apply
and use. It is evidence of structural validity, not evidence a claim is true.
"""
import hashlib
import json
import unicodedata
from datetime import datetime

from core.premise_reasoning import parse_premise
from persistence import StateCorruptionError, json_transaction

REVIEW_STATUS = "local_conditional_verified"
DECISION = "conditional_verified"
PROVIDER = "local_conditional"
VERSION = 1


def digest(value):
    raw=json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(",",":")).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def _independent_rule(raw):
    # Lexically independent of premise_reasoning: explicit quantifier,
    # separated "یک", and singular copula; no inferred plural boundaries.
    if not isinstance(raw,str) or len(raw)>405 or any(c in raw for c in "\r\n\t"):
        return None
    clause=raw.strip()
    if clause[:4]=="فرض:":clause=clause[4:].strip()
    if clause[-1:]==".":clause=clause[:-1].strip()
    tokens=clause.replace("ي","ی").replace("ك","ک").split()
    if len(tokens)<5 or tokens[0] not in {"هر","هیچ"} or tokens[-1] not in {"است","نیست"} or tokens.count("یک")!=1:
        return None
    boundary=tokens.index("یک")
    a,b=tokens[1:boundary],tokens[boundary+1:-1]
    if not 1<=len(a)<=4 or not 1<=len(b)<=4 or (tokens[0]=="هیچ" and tokens[-1]!="نیست"):
        return None
    # Letter-only labels with internal ZWNJ/hyphen, no digit or control
    # boundaries. Primary parser is separately checked, including reserved words.
    def nominal(token):
        return (1<=len(token)<=40 and token[0].isalpha() and token[-1].isalpha()
                and all(unicodedata.category(c).startswith("L") or c in "\u200c-" for c in token))
    if not all(nominal(t) for t in a+b):
        return None
    return clause,["rule"," ".join(a)," ".join(b),tokens[-1]=="است"]


def certificate(runtime,row):
    # Local import avoids a cycle: selection and existing source/Gate checks
    # remain owned by document_learning.
    from runtime.document_learning import KIND,valid_payload,valid_candidate_identity
    if (row.get("kind")!=KIND or row.get("source")!="learning_candidate"
            or row.get("chatgpt_decision") is not None):
        raise ValueError("فقط پیشنهاد فرض مستند محلی قابل بازبینی است.")
    p=row.get("payload") or {}
    if not valid_payload(runtime,p) or not valid_candidate_identity(row,p):
        raise ValueError("رسید و هویت پیشنهاد معتبر نیست.")
    parsed=_independent_rule(p["text"])
    if parsed is None or parsed[0]!=p["statement"] or tuple(parsed[1])!=parse_premise(p["statement"]):
        raise ValueError("بازبینی مستقل تنها قواعد صریح «هر X یک Y است» یا نفی صریح را می‌پذیرد؛ فرض تأیید نشد.")
    body={"version":VERSION,"decision":DECISION,"provider":PROVIDER,
          "scope":"conditional_only","factual_validation":False,
          "candidate_id":row["proposal_id"],"payload_digest":digest(p),
          "source_digest":p["digest"],"proposition":parsed[1]}
    return {**body,"proof_digest":digest(body)}


def valid_local_review(runtime,row,*,require_journal=True):
    if (row.get("review_status")!=REVIEW_STATUS or row.get("provider")!=PROVIDER
            or not row.get("reviewed_at")):
        return False
    try:
        proof=certificate(runtime,row)
        if row.get("local_review")!=proof:
            return False
        if require_journal:
            event=runtime._review_decision_journal_store().decision_event(row["proposal_id"],"reviewer")
            return bool(event and event.get("decision")==DECISION and event.get("provider")==PROVIDER
                        and event.get("review_digest")==proof["proof_digest"])
        return True
    except (ValueError,TypeError,KeyError,ArithmeticError,StateCorruptionError):
        return False


def review_candidate(runtime,row):
    if row.get("review_status")==REVIEW_STATUS and row.get("status") in {"human_pending","approved","rejected"}:
        if not valid_local_review(runtime,row,require_journal=False):
            raise ValueError("رسید بازبینی محلی معتبر نیست.")
        runtime._sync_review_decision_journal()
        if not valid_local_review(runtime,row):
            raise ValueError("ثبت رسید بازبینی محلی کامل نیست.")
        return row
    if row.get("status")!="pending" or row.get("review_status")!="not_reviewed":
        raise ValueError("پیشنهاد در وضعیت قابل بازبینی محلی نیست.")
    proof=certificate(runtime,row)
    with json_transaction(runtime._chatgpt_review_path(),[]) as rows:
        current=next((r for r in rows if r.get("proposal_id")==row["proposal_id"]),None)
        if current is None or current!=row:
            raise ValueError("پیشنهاد تغییر کرده؛ بازبینی انجام نشد.")
        current.update(review_status=REVIEW_STATUS,status="human_pending",provider=PROVIDER,
                       local_review=proof,reviewed_at=datetime.now().isoformat(timespec="seconds"))
        result=dict(current)
    runtime._sync_review_decision_journal()
    if not valid_local_review(runtime,result):
        raise ValueError("ثبت رسید بازبینی محلی کامل نیست.")
    return result
