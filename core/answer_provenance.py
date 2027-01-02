"""Bounded, turn-local answer receipts; no new facts or learning authority."""
import re

from core.semantic_verifier import SemanticVerifier
from core.approved_reasoning import verified_bundle_claims
from core.premise_reasoning import parse_premise

KEY = "last_answer_provenance"


def normalize(text):
    from core.persian_text import normalize_prose
    from core.persian_numbers import DIGITS
    return normalize_prose(text,joiners="space").translate(DIGITS)


def is_source_query(text):
    q=normalize(text).strip("؟?!.،")
    return bool(re.fullmatch(
        r"(?:از کجا (?:مطمئنی|مطمئن هستی|می دونی|میدونی|می دانی|میدانی|فهمیدی|می فهمی|میفهمی)"
        r"|(?:منبع|مدرک|سند)(?:ت|ش| (?:این|اون|آن|همین|پاسخ قبلی|جواب قبلی)(?: جواب| پاسخ)?)? (?:چیست|چیه|چی بود|چیه؟|کجاست)"
        r"|دلیل اطمینانت (?:چیه|چیست)|(?:این|اونو|این رو) از کجا آوردی"
        r"|(?:منبع|مدرک|سند)(?:ش| این جواب)? رو بگو)",q))


def prior_comparison_claim(runtime, text):
    """Find a closely anchored user declaration, not a verified world fact.

    Only factual comparative alternatives with an exact named first token and
    another shared content word enter this narrow route. We do not infer which
    alternative follows or store such claims in the world knowledge graph.
    """
    q=normalize(text)
    if not (q.endswith(("؟","?")) and re.search(r"\sیا\s",q)
            and re.search(r"(?:بهتر|بیشتر|کمتر|سریع تر|کندتر|قوی تر|ضعیف تر)",q)):
        return []
    words=q.split()
    anchor=words[0].strip("،")
    if anchor in {"آیا","کدام","کدوم","چرا","چه","اگر","برای","من","این","اون"} or not re.fullmatch(r"[\w-]{2,40}",anchor):
        return []
    # If the next word looks like a name/modifier rather than a preposition
    # or operator, require the whole two-word subject prefix.
    if len(words)>1 and words[1] not in {"در","توی","تو","روی","از","با","به","برای","بهتر","بیشتر","کمتر","سریع","کندتر","قوی","ضعیف","می","است","هست","دارد"}:
        anchor += " " + words[1].strip("،")
    ignored={"بهتر","بیشتر","کمتر","سریع","تر","کندتر","قوی","ضعیف","می","کند","کنه","دارد","داره","است","هست","توی","روی","دمای","هوای","شد","بود"}
    relation=re.search(r"(?:بهتر|بیشتر|کمتر|سریع تر|کندتر|قوی تر|ضعیف تر)\s+(.+?)\s+یا\s",q)
    if not relation: return []
    terms=SemanticVerifier.tokens(relation[1])-ignored
    if not terms: return []
    out=[]
    for row in reversed(runtime.memory.recent(60)):
        if row[0]!="user": continue
        statement=normalize(row[1])
        if (not statement or statement==q or len(statement)>300
                or re.search(r"[؟?]|(?:^|\s)(?:اگر|شاید|فرض|آیا|احتمالا|کدام|چیه|چیست)(?:\s|$)",statement)
                or not re.search(r"(?<!\w)"+re.escape(anchor)+r"(?!\w)",statement)):
            continue
        if not terms.intersection(SemanticVerifier.tokens(statement)):
            continue
        if statement not in out: out.append(statement)
        if len(out)>=2: break
    return out


def _sections(answer):
    markers=list(re.finditer(r"(?m)^\s*([0-9۰-۹٠-٩]+)\)\s+",answer))
    return {int(m[1]):answer[m.end():markers[i+1].start() if i+1<len(markers) else len(answer)]
            for i,m in enumerate(markers)}


def _sources(fact):
    return list(dict.fromkeys([str(fact.get("source") or "stored_fact")]
        +[str(row["source"]) for row in fact.get("source_observations",[])
          if isinstance(row,dict) and row.get("source")]))


def capture(runtime, question, answer, checked, evidence, trace, *, claim_notes=(), proof=None):
    """Capture the actual final answer, not a draft or global retrieval pool."""
    packet={"turn":runtime.dialogue.state.turns,"status":"insufficient","records":[]}
    if claim_notes:
        packet.update(status="user_claim",claims=list(claim_notes)[:2])
        return packet
    if str(answer).startswith("UNKNOWN:") or not checked.accepted:
        return packet
    if proof and trace and trace.reasoning_status.startswith(("PREMISE_","LEARNED_PREMISE_")):
        lines=list(proof.get("lines",[]))
        packet.update(status="proof",proof=lines[:12],truncated=len(lines)>12,approved=[])
        ids=set(proof.get("approved_ids",[]))
        if ids:
            records=[r for r in verified_bundle_claims(runtime,categorical_only=True)
                     if r["gate_id"] in ids and r["claim"] in lines]
            if not records or not ids <= {r["gate_id"] for r in records}:
                return {"turn":packet["turn"],"status":"insufficient","records":[]}
            packet["approved"]=records[:12]
        return packet
    if checked.evidence_status!="SUPPORTED":
        return packet
    q_terms=SemanticVerifier.tokens(question)
    sections=_sections(answer)
    seen=set()
    trusted=None
    for fact in evidence or []:
        if not isinstance(fact,dict) or fact.get("superseded") or fact.get("contradicted_by"):
            continue
        obj=normalize(fact.get("object",fact.get("value","")))
        subject=normalize(fact.get("subject","")); predicate=normalize(fact.get("predicate",""))
        if not obj or len(obj)>700: continue
        idx=fact.get("unit_index")
        part=sections.get(idx,"") if idx is not None else answer
        if not part or not re.search(r"(?<!\w)"+re.escape(obj)+r"(?!\w)",normalize(part),re.I): continue
        anchor=SemanticVerifier.tokens(subject+" "+predicate)
        if not fact.get("resolved") and not (anchor and anchor <= q_terms): continue
        key=(idx,subject,predicate,obj)
        if key in seen: continue
        seen.add(key)
        sources=_sources(fact)
        categories=[]
        approved=[]
        references=[]
        for source in sources:
            source=source.removeprefix("semantic_resolver:")
            if source.startswith("trusted_knowledge:"):
                if trusted is None: trusted=verified_bundle_claims(runtime)
                match=[r for r in trusted if r["bundle_id"]==source.split(":",1)[1]
                       and normalize(r["claim"]).rstrip(".؛")==obj.rstrip(".؛")]
                if match: approved.extend(match)
                else: categories.append("local")
            elif source.startswith("curated_concept_seed:"):
                from core.concept_seeds import seed_reference
                reference=seed_reference(fact)
                if reference and reference==fact.get("concept_reference"):
                    categories.append("curated"); references.append(reference)
                else:categories.append("local")
            elif source=="verified_local_seed": categories.append("seed")
            elif source.startswith("explicit_user") or source in {"user_statement","conversation_state","user_profile","durable_explicit_memory"}:
                categories.append("user")
            elif source in {"local_calculate_tool","local_quantity_proof","local_sequence_calculation","local_statistics_calculation","local_algebra_calculation","local_probability_calculation"}: categories.append("calculation")
            elif source in {"local_tool_observation","local_time_tool"}: categories.append("observation")
            else: categories.append("local")
        packet["records"].append({"unit":idx,"subject":subject,"predicate":predicate,
                                  "value":obj,"categories":list(dict.fromkeys(categories)),
                                  "approved":approved[:4],"references":references})
        if len(packet["records"])>=12: break
    if packet["records"]:
        packet["status"]="supported"
        packet["partial"] = bool(getattr(trace,"missing_units",[]))
    return packet


def explain(runtime):
    packet=runtime.dialogue.state.references.get(KEY)
    if not isinstance(packet,dict) or packet.get("turn")!=runtime.dialogue.state.turns:
        return "برای پاسخ قبلی رسید قابل اتکایی از منبع ندارم؛ نمی‌توانم منبعی حدس بزنم."
    status=packet.get("status")
    if status=="user_claim":
        return "تنها سرنخ، گفتهٔ قبلی خودت بود: " + "؛ ".join("«"+v+"»" for v in packet["claims"]) + ". این گفته را مستقلاً بررسی نکرده‌ام و نتیجه قطعی ندارم."
    if status=="proof":
        approved=packet.get("approved",[])
        preface="نتیجه از فرض‌های صریح و قواعد منطقی به دست آمد، نه بررسی مستقل در جهان واقعی."
        if approved:
            domains=sorted({d for row in approved for d in row["domains"]})
            preface="نتیجه از فرض‌های مسئله و قواعدی به دست آمد که قبلاً با بازبینی و تأیید انسانی ثبت شده‌اند. منابع ثبت‌شده: "+ "، ".join(domains)+"."
        label=" بخشی از گام‌های استدلال: " if packet.get("truncated") else " گام‌های استدلال: "
        return preface+label+"؛ ".join(packet.get("proof",[]))+"."
    if status!="supported":
        return "برای پاسخ قبلی شاهد کافی و منبع قابل اتکای دقیق ثبت نشد؛ اطمینان قطعی ندارم."
    labels={"seed":"دانش پایهٔ محلی برنامه؛ بررسی بیرونی تازه انجام نشده",
            "curated":"دانش آموزشی پایهٔ محلی؛ بررسی بیرونی تازه انجام نشده",
            "user":"اطلاعاتی که خودت در گفتگو گفته یا اصلاح کرده‌ای؛ تأیید مستقل محسوب نمی‌شود",
            "calculation":"نتیجهٔ محاسبهٔ محلی بر اساس داده‌های سؤال",
            "observation":"مشاهدهٔ محلی ابزار هنگام پاسخ",
            "local":"دادهٔ ثبت‌شدهٔ محلی؛ منبع مستقل تأییدشده را احراز نکرده‌ام"}
    lines=[]
    for row in packet["records"]:
        parts=[labels[k] for k in row["categories"] if k in labels]
        if row.get("references"):parts.append("منبع ثبت‌شده: "+"، ".join(row["references"]))
        if row["approved"]:
            domains=sorted({d for a in row["approved"] for d in a["domains"]})
            parts.append("دانش با بازبینی و تأیید انسانی؛ منابع ثبت‌شده: "+"، ".join(domains))
        prefix=(str(row["unit"])+") " if row["unit"] is not None else "")
        lines.append(prefix+"«"+row["value"]+"»: "+"؛ ".join(parts)+".")
    result = "مبنای پاسخ قبلی:\n"+"\n".join(lines)
    if packet.get("partial"): result += "\nبرای بخش‌های بی‌پاسخ شاهد کافی ثبت نشد."
    return result


def approved_topic_answer(runtime, text):
    """Exact topical recall from gate-authorized corroborated claims only."""
    q=normalize(text).rstrip("؟?!").strip()
    explicit=re.match(r"^(?:با|طبق|بر اساس) دانش ت[اأ]یید ?شده[،,]?\s*",q)
    if explicit: q=q[explicit.end():]
    match=re.fullmatch(r"(?:درباره\s+)?(.{2,100}?)\s+(?:چیست|چیه|چه می دانی|چه میدانی|چه می دونی|چه میدونی)",q)
    if not match: return None
    topic=match[1].strip()
    if not explicit and re.match(r"^(?:اسم|نام|هدف|رنگ|مدل|جنس|وزن|سن|قیمت|محل) (?:من|پروژه|خودم)(?:\s|$)",topic):
        return None  # explicit personal slots belong to UserModel
    # Exact graph topic, never word-overlap with an unrelated claim.
    graph_topics={normalize(f["subject"]) for f in runtime.knowledge.facts
                  if f.get("predicate")=="trusted_claim" and not f.get("superseded")}
    if topic not in graph_topics and not explicit: return None
    records=[r for r in verified_bundle_claims(runtime) if normalize(r["topic"])==topic]
    if not records: return "UNKNOWN: برای این موضوع ادعای دارای دو منبع مستقل و تأیید ثبت‌شده پیدا نکردم.",[]
    claims={}
    for row in records:
        claims.setdefault(row["claim"],row)
    propositions={}
    for claim in claims:
        parsed=parse_premise(claim)
        if parsed: propositions.setdefault(parsed[:3],set()).add(parsed[3])
    if any(len(values)>1 for values in propositions.values()):
        return "UNKNOWN: ادعاهای تأییدشدهٔ ثبت‌شده درباره این موضوع با هم متعارض‌اند.",[]
    if len(claims)>8: return "UNKNOWN: موضوع چند ادعای تأییدشده دارد؛ سؤال را دقیق‌تر مشخص کن.",[]
    text="طبق دانش ثبت‌شده و تأییدشده:\n"+"\n".join(c+"." for c in claims)
    if len(claims)>1:
        text+="\nاین ادعاها جداگانه ثبت شده‌اند؛ سازگاری همه را مستقلاً بررسی نکرده‌ام."
    evidence=[{"subject":topic,"predicate":"trusted_claim","object":claim,
               "source":"trusted_knowledge:"+row["bundle_id"],"resolved":True}
              for claim,row in claims.items()]
    return text,evidence
