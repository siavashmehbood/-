"""General local conversational understanding for the canonical IRAN brain.

This module does not answer users. It represents utterance meaning so CognitiveSystem's
existing pipeline can reason, plan, generate and verify without treating every turn as a
fact question.
"""
from dataclasses import dataclass,asdict,field
import re

@dataclass
class UtteranceMeaning:
    raw_text:str
    normalized_text:str
    language:str="unknown"
    dialogue_act:str="unknown"
    intents:list=field(default_factory=list)
    entities:list=field(default_factory=list)
    references:list=field(default_factory=list)
    topic:str=""
    requested_action:str=""
    requested_answer_type:str=""
    ambiguity:float=0.0
    confidence:float=0.0
    tone_cues:list=field(default_factory=list)
    temporal:list=field(default_factory=list)
    incomplete:bool=False
    # Classifier evidence, not execution or factual confidence.
    action_role:str="none"
    learning_role:str="none"
    route:str="conversation"
    role_evidence:str=""
    role_details:dict=field(default_factory=dict)
    input:dict=field(default_factory=dict)
    def to_dict(self): return asdict(self)

class ConversationalUnderstanding:
    """Small deterministic mechanics layer; classifications feed cognition, never bypass it."""
    SOCIAL={"سلام":"greeting","درود":"greeting","خداحافظ":"farewell","مرسی":"gratitude","ممنون":"gratitude",
            "ببخشید":"apology","باشه":"acknowledgement","اوکی":"acknowledgement","آره":"acknowledgement","خب":"acknowledgement"}
    STYLE_MARKERS={
        "short":("کوتاه","مختصر","فقط جواب"),
        "long":("بیشتر توضیح","کامل توضیح","بازتر توضیح","مفصل","با جزئیات","جزئیات بیشتر","شرح کامل"),
        "simple":("ساده‌تر","ساده تر"),
        "natural":("طبیعی","رسمی حرف نزن","رسمی نباش","دستیار عادی"),
        "stepwise":("مرحله به مرحله","قدم به قدم"),
        "example":("مثال بزن","با مثال"),
        "technical":("فنی‌تر","فنی تر"),
        "no_repeat":("تکراری","تکرار نکن","جور دیگه","جور دیگری"),
        "persian":("فارسی جواب","فارسی حرف"),
    }
    FOLLOW={"چرا":"explanation_request","چطور":"follow_up","چگونه":"follow_up","بعدش":"continuation",
            "ادامه بده":"continuation","مثال بزن":"example_request","یعنی چی":"clarification",
            "ساده تر بگو":"simplify","ساده‌تر بگو":"simplify","کوتاه بگو":"length_control",
            "کامل توضیح بده":"length_control","بعدش":"continuation","بعدش؟":"continuation"}
    def __init__(self,language_engine=None): self.language_engine=language_engine
    def normalize(self,text):
        from core.persian_text import normalize_prose, map_prose
        t=normalize_prose(text)
        # meaning-preserving colloquial canonicalization, not response selection
        forms=((r"\bمیخام\b","می‌خواهم"),(r"\bمیخوام\b","می‌خواهم"),(r"\bمی خواهم\b","می‌خواهم"),
               (r"\bنمیدونم\b","نمی‌دانم"),(r"\bنمی دونم\b","نمی‌دانم"),(r"\bچجوری\b","چطور"))
        def canonical_words(segment):
            for pattern,value in forms:segment=re.sub(pattern,value,segment)
            return segment
        return map_prose(t,canonical_words)
    @classmethod
    def style_request(cls,text):
        low=cls(None).normalize(text).rstrip("؟?!., ").lower()
        found=[name for name,markers in cls.STYLE_MARKERS.items() if any(marker in low for marker in markers)]
        if not found:return []
        # A style marker is only a control when it asks how the assistant should answer.
        control=any(x in low for x in ("جواب","بگو","حرف","توضیح","مثال","مرحله","قدم","رسمی","طبیعی","فنی","فارسی","تکرار"))
        return found if control else []

    @staticmethod
    def temporal_scope(text):
        low=str(text or "").replace("ي","ی").replace("ك","ک").lower()
        if any(x in low for x in ("از این به بعد","از حالا به بعد")):return "persistent"
        if any(x in low for x in ("فعلاً","فعلا","همین الان","الان")):return "temporary"
        return "conversation"

    def analyze(self,text,state=None,parsed=None,*,preflight=None,route="conversation"):
        from core.turn_input import TurnInput
        request = preflight.request if preflight is not None and preflight.request is not None else TurnInput.coerce(text)
        raw=request.raw_text; norm=self.normalize(str(text or "")); bare=norm.rstrip("؟?!., ").strip(); low=bare.lower()
        parsed=parsed or {}; act="unknown"; answer_type=""
        if preflight is not None:
            action, learning = preflight.action, preflight.learning
        else:
            from core.tool_router import classify_action
            from learning.intent import classify_learning
            action, learning = classify_action(raw), classify_learning(raw)
        from core.read_intent import classify_read
        read = preflight.read if preflight is not None and preflight.read is not None else classify_read(raw)
        action_role = action.kind if action else "none"
        learning_role = learning.kind if learning else "none"
        # The selected side route is supplied by the sole decision owner.
        # A syntactically valid candidate alone does not imply execution.
        if route == "voice_confirmation":
            act = "confirmation_required"
        elif route == "computer_action":
            act = "tool_request"
        elif route == "learning_mission":
            act = "learning_control" if learning_role == "control" else "learning_request"
        elif preflight is not None and preflight.tutorial is not None:
            route = "tutorial"
        elif preflight is not None and preflight.support is not None:
            route = "support"
        elif preflight is not None and preflight.compound is not None:
            route = "compound"
            if preflight.compound.question_scoped:
                kinds={unit.kind for unit in preflight.compound.units}
                if kinds <= {"reported","declined","social"}:
                    act="nonrequest_scope"
                elif "question" in kinds:
                    act="factual_question"
        elif learning_role == "user_study":
            act = "study_request"
        elif learning_role == "mention":
            act = "learning_mention"
        elif read.kind=="request":act="observation_request"
        elif read.kind=="clarify":act="clarification"
        from core.calculation_intent import classify_calculation
        calculation = preflight.calculation if preflight is not None and preflight.calculation is not None else classify_calculation(raw)
        expression = calculation.expression if calculation.kind=="request" and act=="unknown" and route=="conversation" else None
        if expression is not None:act="calculation_request"
        from core.compound_turn import standalone_greeting
        if act == "unknown" and route == "conversation" and standalone_greeting(norm):
            act = "greeting"
        for marker,label in self.SOCIAL.items():
            if act=="unknown" and (low==marker or low.startswith(marker+" ")):act=label; break
        if act=="unknown":
            for marker,label in self.FOLLOW.items():
                if low==marker or low.startswith(marker+" "):act=label; break
        if act=="unknown" and re.match(r"^(نه|منظورم|اشتباه فهمیدی|نه منظورم)",low):act="correction"
        if act=="unknown" and any(x in low for x in ("برگردیم","برگرد بحث","بحث قبلی","موضوع قبلی")):act="return_to_topic"
        if act=="unknown" and any(x in low for x in ("فرق ","تفاوت ","مقایسه")):act="comparison"
        if act=="unknown" and any(x in low for x in ("مطمئنی","از کجا فهمیدی","چرا این جواب","تو چی جواب دادی","من چی پرسیدم","بحثمون سر چی بود","آخرین چیزی که گفتم","قبل از این درباره چی","قبل از این درباره چه")):act="meta_conversation"
        if route=="conversation" and act not in {"study_request","learning_mention"} and any(x in low for x in ("یعنی چی","یعنی چه","منظورت چیه","منظورت چیست")):act="clarification"
        if act=="unknown" and any(x in low for x in ("اون یکی","کدوم یکی","کدام یکی")):act="clarification"
        if act=="unknown" and self.style_request(norm):act="response_style"
        if act=="unknown" and any(x in low for x in ("واقعیت","اطلاعات","بگو","توضیح بده")) and not any(x in low for x in ("همون","قبلی","ادامه","بیشتر")) and ("؟" not in norm and "?" not in norm):act="information_request"
        if act=="unknown" and re.match(r"^(و\s+)?برای\s+.+[؟?]?$",norm):act="follow_up"
        if act=="unknown" and any(x in low for x in ("چرا سیستم","چطور حافظه","چگونه حافظه")):act="factual_question"
        if act=="unknown" and ("؟" in norm or "?" in norm or any(low.startswith(x) for x in ("چرا","چی","چه ","کدام","کدوم","آیا","کی ","کجا"))):act="factual_question"
        if act=="unknown" and any(x in low for x in ("حوصله ندارم","خوشحالم","ناراحتم","خسته ام","خسته‌ام")):act="emotional_expression"
        if act=="unknown":
            spoken = re.sub(r"\s+", " ", low.replace("\u200c", " "))
            if re.search(r"(?:^|\s)(?:کی ام|کی هستم|چند|کجاست|میتونی|می تونی|می شناسی|میشناسی)(?:\s|$)", spoken):
                act="factual_question"
        from core.question_form import recognize_question
        form = preflight.question if preflight is not None and preflight.question is not None else recognize_question(raw)
        if act in {"unknown","correction"} and form.kind=="question":act="factual_question"
        fallback = act == "unknown"
        if fallback:act="casual_statement"
        answer_type={"explanation_request":"explanation","example_request":"example","simplify":"simpler",
                     "comparison":"comparison","tool_request":"action","learning_request":"learning","information_request":"information",
                     "greeting":"social","meta_conversation":"meta","response_style":"style",
                     "study_request":"study","learning_mention":"information","calculation_request":"calculation","observation_request":"observation"}.get(act,"")
        refs=[x for x in ("این","اون","آن","همین","همون","همینو","همونو","قبلی","بعدی","اولی","دومی","اون یکی","این قسمت","اون بخش","همین موضوع","اون پروژه","بحث قبلی") if x in low]
        incomplete=bool(len(bare.split())<=3 and act in {"follow_up","continuation","explanation_request","clarification","example_request","simplify"})
        language="unknown"
        if self.language_engine:
            try: language=self.language_engine.detect_language(norm)
            except Exception: pass
        confidence=.35 if fallback else .95
        # Presence of a topic is not proof that a pronoun is resolved.
        ambiguity=.65 if refs and not (state and (getattr(state,"current_topic","") or getattr(state,"references",{}))) else .35 if refs else 0.0
        if refs:confidence=min(confidence,1-ambiguity)
        role_evidence = "unclassified_fallback" if fallback else "dialogue_rule"
        if route != "conversation":role_evidence = "canonical_route"
        elif learning_role in {"user_study","mention"}:role_evidence = "learning_intent"
        elif action_role != "none":role_evidence = "action_intent"
        details = {"question_form":{"kind":form.kind,"type":form.question_type,"marker":form.marker,"scope":form.scope}}
        if preflight is not None and preflight.compound is not None and preflight.compound.question_scoped:
            details["question_scopes"]=[{"text":unit.text,"role":unit.kind} for unit in preflight.compound.units]
        if preflight is not None and preflight.preamble is not None:
            details["social_preamble"]={"kind":preflight.preamble.kind,"text":preflight.preamble.text,"body":preflight.preamble.body}
        if expression is not None:details["calculation_candidate"]={"expression":expression}
        if read.kind!="none":details["read_intent"]={"kind":read.kind,"tool":read.tool,"arguments":dict(read.arguments),"slot":read.slot}
        if action_role == "request":
            details["action_candidate"] = {"tool":action.tool, "arguments":dict(action.arguments)}
        if learning_role != "none":
            details["learning_candidate"] = {"topic":learning.topic, "action":learning.action,
                                             "scope":learning.scope, "reason":learning.reason}
        return UtteranceMeaning(raw,norm,language,act,[parsed.get("intent","general")],
            list(parsed.get("entities") or []),refs,getattr(state,"current_topic","") if state else "",
            action.tool if route=="computer_action" and action_role=="request" else "",answer_type,ambiguity,confidence,
            [],list(parsed.get("temporal") or []),incomplete,action_role,learning_role,route,role_evidence,details,request.observed())
