"""Bounded learning-request roles; a mention is not a mission command.

Pure classification, no curriculum mutation and no learning authority.
Existing mission-manager dictionary API is projected only for explicit commands.
"""
from dataclasses import dataclass
import re
from core.semantic_intelligence import normalize_fa

@dataclass(frozen=True)
class LearningIntent:
    kind: str = "none"  # mission, control, user_study, mention, none
    topic: str = ""
    action: str = ""
    scope: str = "full"
    explicit_add: bool = False
    explicit_mission: bool = False
    reason: str = ""

    def mission_payload(self):
        if self.kind not in {"mission", "control"}:
            return None
        data={"action":self.action,"topic":self.topic}
        if self.action=="create":
            data.update(scope=self.scope,explicit_add=self.explicit_add)
        return data


# Keep noun phrases bounded; reject whole clauses, quoted speech, conditions
# and explicit mention/negation. This is conservative grammar, not general NLU.
_OBJECT=r"(?:را|رو)"
_POLITE=r"(?:لطفا|خواهش می کنم|please)"
_RANGE=r"(?:از صفر تا صد|از پایه تا پیشرفته|از پایه|از صفر|از ابتدا|کامل|from scratch|from the beginning|from basics to advanced|full course)"
_SCOPE=r"(?:فقط|صرفا|only|just)"
_MISSION=r"(?:ماموریت|مأموریت)(?: یادگیری)?"
_SELF=r"(?:خودت|خود شما)"
_STUDY_PREFIX=r"(?:می خواهم|میخوام|می خوام|میخواهم|دوست دارم|می خواستم|میخواستم)"
_STUDY_VERB=r"(?:یاد بگیرم|یادش بگیرم|یاد بگیریم)"
_TEACH=r"(?:یادش بده|یاد بده|یاد بدهید|آموزش بده|آموزش بدهید)"
_LEARN=r"(?:یاد بگیر|یاد بگیرید)"
_CONTINUE=r"(?:ادامه بده|ادامه ش بده|ادامه اش بده|ادامه کن|ادامه بدهید)"
_PAUSE=r"(?:متوقف کن|بس کن)"
_MENTION=re.compile(r"(?<!\w)(?:یاد (?:بگیر\w*|بده\w*)|یادش بده|آموزش بده|به یادگیری اضافه|تا کجا یاد|چقدر یاد|وضعیت مأ?موریت|mission status|teach me|learn|(?:pause|resume) mission)(?!\w)",re.I)
_BAD_TOPIC=re.compile(r"(?<!\w)(?:اگر|اگه|وقتی|چون|آیا|چطور|چگونه|چجوری|چرا|چیست|چیه|"
                      r"نمی|نمیخوام|نمیخواهم|نمی خوام|نمی خواهم|می خوام|میخوام|می خواهم|"
                      r"گفت|گفتم|گفتی|گفتند|بگو|بنویس|ترجمه|معنی|عبارت|می تونی|میتونی|می توانی|میتوانی|"
                      r"به من|به ما|بهم|خودت|خواهش می کنم|لطفا|"
                      r"if|not|don't|said|say|meaning|translate|how|why)(?!\w)", re.I)
_REFERENCE={"این موضوع","همین موضوع","موضوع فعلی","this topic"}
_NO_TOPIC={"موضوع قبلی","همون قبلی","همان قبلی","همونو","همان","اون","آن","قبلی","یادگیری","موضوع","مأموریت","ماموریت","previous topic","the previous one","that","همین","همین موضوع"}


def _topic(value, *, references=False):
    t=re.sub(r"\s+", " ", value).strip()
    if references and t.lower() in _REFERENCE:return t
    if (not t or len(t)>120 or len(t.split())>12 or t.lower() in _NO_TOPIC
            or _BAD_TOPIC.search(t) or not re.fullmatch(r"[\wآ-ی+#./() -]+",t)
            or not re.search(r"[A-Za-zآ-ی]",t)):
        return ""
    # A trailing sentence verb or first/second-person pronoun isn't a subject.
    if re.search(r"(?:^| )(?:من|تو|ما|شما|ایشان|او)(?: |$)",t):
        return ""
    return t


def _finish_topic(value, *, references=False):
    return _topic(re.sub(rf" +{_OBJECT}$","",value.strip()),references=references)


def classify_learning(text):
    raw=str(text or "").strip()
    t=normalize_fa(raw)
    from core.persian_text import ambiguous_action_text
    if ambiguous_action_text(raw):
        return LearningIntent("mention",reason="ambiguous_control_text") if _MENTION.search(t) else LearningIntent()
    if not t:return LearningIntent()
    # Quotation is data, not a command, whether standalone or embedded.
    # A comma following politeness is only a separator, not another clause.
    t=re.sub(rf"^{_POLITE}[،,] +", "", t, flags=re.I)
    if any(ch in t for ch in '«»"“”') or any(ch in t for ch in '؛;,،'):
        return LearningIntent("mention",reason="quoted_or_compound") if _MENTION.search(t) else LearningIntent()
    qmark=t.endswith(("؟","?"))
    s=t.rstrip("؟?!.").strip()
    s=re.sub(rf"^{_POLITE} +","",s,flags=re.I)
    s=re.sub(rf" +{_POLITE}$","",s,flags=re.I)
    # Explicit first-person learner or addressee: do not create a system
    # learning mission. Existing supported tutors run before this recognizer.
    m=re.fullmatch(rf"(?:من )?{_STUDY_PREFIX} (?:اول )?(.+?) (?:{_OBJECT} )?(?:{_RANGE} )?{_STUDY_VERB}",s,re.I)
    if not m:
        m=re.fullmatch(rf"(?:به من|بهم|به ما) (.+?) (?:{_OBJECT} )?(?:{_RANGE} )?{_TEACH}",s,re.I)
    if not m:
        m=re.fullmatch(rf"(.+?) (?:{_OBJECT} )?(?:{_RANGE} )?(?:به من|بهم|به ما) {_TEACH}",s,re.I)
    if not m:
        m=re.fullmatch(rf"(?:چطور|چجوری|چگونه|چه جوری) (.+?) (?:{_OBJECT} )?{_STUDY_VERB}",s,re.I)
    if not m:
        m=re.fullmatch(rf"(?:می تونی|میتونی|می توانی|میتوانی) (?:به من |بهم )?(.+?) (?:{_OBJECT} )?(?:بهم |به من )?(?:یاد بدی|آموزش بدی|یاد بدهی|آموزش بدهی)",s,re.I)
    if not m:
        m=re.fullmatch(r"teach me (.+)",s,re.I)
    if m:
        topic=_finish_topic(m[1])
        if topic:return LearningIntent("user_study",topic=topic)
    # Status is read-only, but must name learning progress explicitly.
    m=re.fullmatch(rf"(?:(?:وضعیت {_MISSION}|mission status) (.+)|(.+?) (?:تا کجا|چقدر) یاد (?:گرفته|گرفتی|گرفته ای|گرفته است|گرفته اید))",s,re.I)
    if m:
        topic=_finish_topic(m[1] or m[2])
        if topic:return LearningIntent("control",topic,"status",explicit_mission=bool(m[1]))
    # A question about pausing/continuing is not an imperative.
    if not qmark:
        for action,verb in (("pause",_PAUSE),("continue",_CONTINUE)):
            m=re.fullmatch(rf"(?:(?:فعلا|موقتا) )?({_MISSION} )?(.+?) (?:{_OBJECT} )?{verb}",s,re.I)
            if m:
                topic=_finish_topic(m[2])
                if topic:return LearningIntent("control",topic,action,explicit_mission=bool(m[1]))
            m=re.fullmatch(rf"{'pause' if action=='pause' else '(?:resume|continue)'} mission (.+)",s,re.I)
            if m and (topic:=_topic(m[1])):return LearningIntent("control",topic,action,explicit_mission=True)
        m=re.fullmatch(rf"(.+?) (?:{_OBJECT} )?(?:هم )?به یادگیری اضافه کن",s,re.I)
        if not m:m=re.fullmatch(r"add (.+?) to (?:my )?learning",s,re.I)
        if m:
            topic=_finish_topic(m[1],references=True)
            if topic:return LearningIntent("mission",topic,"create",explicit_add=True,explicit_mission=True)
        m=re.fullmatch(rf"(?P<self>{_SELF} )?(?P<scope>{_SCOPE} )?(?P<topic>.+?) (?:{_OBJECT} )?(?P<range>{_RANGE} )?(?P<verb>{_LEARN}|{_TEACH})",s,re.I)
        if m:
            topic=_finish_topic(m["topic"])
            if topic:
                # Explicit self-learn or a deliberately scoped legacy
                # curriculum request. Unscoped teach asks for user instruction.
                if re.fullmatch(_LEARN,m["verb"],re.I) or m["self"] or m["scope"] or m["range"]:
                    scope="narrow" if m["scope"] and not m["range"] else "full"
                    return LearningIntent("mission",topic,"create",scope)
                return LearningIntent("user_study",topic=topic)
        m=re.fullmatch(r"learn (.+)",s,re.I)
        if m and (topic:=_topic(m[1])):return LearningIntent("mission",topic,"create")
    if _MENTION.search(t):
        reason="negated" if re.match(r"^(?:من )?(?:نمی|نمیخوام|نمیخواهم|نه)",s) else "not_explicit"
        return LearningIntent("mention",reason=reason)
    return LearningIntent()
