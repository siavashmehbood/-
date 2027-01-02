"""Explicit, user-controlled project folder inventory workflow vocabulary.

The CognitiveSystem owns dispatch. No tool is invoked by recognition.
"""
from dataclasses import dataclass, replace
import re

from core.persian_text import ambiguous_action_text, normalize_prose
from core.persian_numbers import DIGITS

# Only project-relative named subfolders; no home, hidden/runtime data or
# path traversal. This lexical guard is repeated by the filesystem adapter.
EXCLUDED = {"data","logs","sandbox","__pycache__","venv","node_modules","credentials","secrets"}
_COMPONENT = re.compile(r"[\wآ-ی -]{1,64}",re.UNICODE)

def valid_scope(path):
    if not isinstance(path,str) or not 1<=len(path)<=160 or "\\" in path or ":" in path:
        return False
    parts=path.split("/")
    return len(parts)<=8 and all(_COMPONENT.fullmatch(x) and x==x.strip()
        and x.casefold() not in EXCLUDED and not x.startswith(".") for x in parts)

def valid_csv_scope(path):
    return isinstance(path,str) and path.lower().endswith(".csv") and valid_scope(path[:-4])

def valid_text_scope(path):
    return (isinstance(path,str) and any(path.lower().endswith(ext) for ext in (".txt",".md"))
            and valid_scope(path.rsplit(".",1)[0]))

def valid_text_query(value):
    if not isinstance(value,str) or not 1<=len(value)<=96 or value!=value.strip() or ambiguous_action_text(value):
        return False
    # Explicit keyword search only, not a regex or general question.
    return bool(re.fullmatch(r"[\wآ-ی\u200c -]+",value)) and 1<=len(re.findall(r"[^\W_]+",normalize_prose(value,joiners="space")))<=6

def valid_column(value):
    return isinstance(value,str) and bool(_COMPONENT.fullmatch(value)) and value==value.strip()

@dataclass(frozen=True)
class InspectionIntent:
    action: str
    scope: str = ""
    goal_id: int = 0
    kind: str = "scoped_inventory"
    column: str = ""
    group: str = ""
    second_scope: str = ""
    budget: int = 0
    subject: str = ""
    minutes: int = 0
    query: str = ""
    second_goal_id: int = 0
    line_refs: tuple[tuple[int,int],...] = ()
    goal_ids: tuple[int,...] = ()
    keys: tuple[str,...] = ()
    workers: int = 0
    deadline: int = 0
    alternate_workers: int = 0
    alternate_deadline: int = 0
    quantity: int = 0
    allocation_mode: str = ""
    grade_target: str = ""
    grade_step: str = ""
    grade_fixed_component: str = ""
    grade_fixed_score: str = ""
    task_keys: tuple[str,...] = ()
    priority_mode: str = ""
    priorities: tuple[tuple[str,int],...] = ()
    declared_plan: object | None = None
    complete_observation: bool = False
    batch_steps: tuple[tuple[str,...],...] = ()
    numeric_question: object | None = None

def classify_inspection(text):
    raw=str(text or "").strip()
    from core.numeric_evidence import classify_numeric_evidence
    numeric=classify_numeric_evidence(raw)
    if numeric is not None:return numeric
    from core.plan_chain import classify_chain
    chain=classify_chain(raw)
    if chain is not None:return chain
    from core.plan_observation import classify_observation
    observation=classify_observation(raw)
    if observation is not None:return observation
    from core.user_plan import classify_user_plan
    direct=classify_user_plan(raw)
    if direct is not None:return direct
    from core.report_export import classify_export
    export=classify_export(raw)
    if export is not None:return export
    if raw.startswith("انتخاب کارهای برنامه "):
        from core.priority_request import parse_priority_request
        bad=InspectionIntent("document_progress_priority_invalid")
        if ambiguous_action_text(raw) or len(raw)>450:return bad
        match=re.fullmatch(r"انتخاب کارهای برنامه ([1-9][0-9]{0,8}) (.+)",raw.translate(DIGITS))
        if not match:return bad
        choice=parse_priority_request(match[2])
        if choice is None or choice.mode not in {"equal","weighted"}:return bad
        return InspectionIntent("document_progress_priority",goal_id=int(match[1]),
                                workers=choice.workers,deadline=choice.minutes,
                                priority_mode=choice.mode,priorities=choice.weights)
    if raw.startswith(("آماده سازی پیگیری هدف مطالعه","آماده‌سازی پیگیری هدف مطالعه",
                       "تایید پیگیری هدف مطالعه","تأیید پیگیری هدف مطالعه")):
        from core.persian_text import hidden_numeric_boundary
        if ambiguous_action_text(raw) or hidden_numeric_boundary(raw) or len(raw)>100:
            return InspectionIntent("document_academic_tracking_invalid")
        q=normalize_prose(raw,joiners="space")
        if q=="آماده سازی پیگیری هدف مطالعه":
            return InspectionIntent("document_academic_tracking_preview")
        m=re.fullmatch(r"ت(?:ا|أ)یید پیگیری هدف مطالعه ([0-9a-f]{24})",q)
        if m:return InspectionIntent("document_academic_tracking_confirm",query=m[1])
        return InspectionIntent("document_academic_tracking_invalid")
    # Compose two existing validated grammars over explicitly selected
    # historical dossiers. Membership is not inferred from keyword matches.
    composite="سنجش هدف مطالعه از پرونده "
    if raw.startswith(composite):
        from core.persian_text import hidden_numeric_boundary, literal_spans
        bad=InspectionIntent("document_academic_invalid")
        if (ambiguous_action_text(raw) or hidden_numeric_boundary(raw) or literal_spans(raw)
                or len(raw)>600 or any(c in raw for c in ("؛",";","؟","?","\n","\r"))):
            return bad
        q=normalize_prose(raw,joiners="space").translate(DIGITS).replace("٫",".")
        parts=q[len(composite):].split(" و از پرونده کارها ")
        if len(parts)!=2:return bad
        grade=classify_inspection("برنامه مستند نمره از پرونده "+parts[0])
        if grade is None or grade.action!="document_grade_target":return bad
        schedule=classify_inspection("برنامه کارها از پرونده "+parts[1])
        if schedule is None or schedule.action!="document_schedule":return bad
        return replace(grade,action="document_academic_plan",second_goal_id=schedule.goal_id,task_keys=schedule.keys,
                       workers=schedule.workers,deadline=schedule.deadline)
    # Bounded educational grade-target planning from selected historical
    # rubric and score receipts. No grade predictions or edits.
    if raw.startswith("برنامه مستند نمره از پرونده "):
        from core.persian_text import hidden_numeric_boundary
        if (ambiguous_action_text(raw) or hidden_numeric_boundary(raw) or len(raw)>500
                or any(c in raw for c in ("«","»",'"',"'",";","؛","؟","?","\n","\r"))):
            return InspectionIntent("document_grade_invalid")
        q=normalize_prose(raw,joiners="space").translate(DIGITS).replace("٫",".")
        number=r"(?:0|[1-9][0-9]?)(?:\.[0-9]{1,3})?"
        m=re.fullmatch(rf"برنامه مستند نمره از پرونده ([1-9][0-9]{{0,8}}) درس (.+?) بخش های (.+?) با هدف ({number}) از 20 و گام (0\.1|0\.25|0\.5|1)(?: با فرض نمره بخش (.+?) ({number}) از 20)?",q)
        if m:
            names=tuple(k.strip() for k in re.split(r"[،,]",m[3]))
            if (2<=len(names)<=4 and valid_text_query(m[2]) and all(valid_text_query(k) and valid_text_query("حداقل بخش "+k+" "+m[2]) for k in names)
                    and (m[6] is None or valid_text_query(m[6]))):
                return InspectionIntent("document_grade_target",goal_id=int(m[1]),keys=names,subject=m[2],
                    grade_target=m[4],grade_step=m[5],grade_fixed_component=m[6] or "",grade_fixed_score=m[7] or "")
        return InspectionIntent("document_grade_invalid")
    # Read-only decision from selected historical quotation evidence. This
    # syntax cannot place orders, communicate with merchants or authorize a purchase.
    if raw.startswith("انتخاب مستند خرید از پرونده "):
        from core.persian_text import hidden_numeric_boundary
        if (ambiguous_action_text(raw) or hidden_numeric_boundary(raw) or len(raw)>500
                or any(c in raw for c in ("«","»",'"',"'",";","؛","؟","?","\n","\r"))):
            return InspectionIntent("document_quote_invalid")
        q=normalize_prose(raw,joiners="space").translate(DIGITS)
        m=re.fullmatch(r"انتخاب مستند خرید از پرونده ([1-9][0-9]{0,8}) پیشنهادهای (.+?) برای کالای (.+?) تعداد ([1-9][0-9]?) عدد با بودجه (0|[1-9][0-9]{0,9}) تومان و مهلت (0|[1-9][0-9]{0,2}) روز روش (ترکیبی|تک فروشنده)",q)
        if m:
            names=tuple(k.strip() for k in re.split(r"[،,]",m[2]))
            if (2<=len(names)<=3 and all(valid_text_query(k) and valid_text_query("قیمت نهایی واحد پیشنهاد "+k) for k in names)
                    and valid_text_query(m[3]) and int(m[4])<=60 and int(m[5])<=1_000_000_000 and int(m[6])<=365):
                return InspectionIntent("document_quote_decision",goal_id=int(m[1]),keys=names,subject=m[3],
                    quantity=int(m[4]),budget=int(m[5]),deadline=int(m[6]),allocation_mode="split" if m[7]=="ترکیبی" else "single")
        return InspectionIntent("document_quote_invalid")
    # Explicit schedule from a previously validated historical dossier.
    if raw.startswith(("برنامه کارها از پرونده ","شروع پیگیری برنامه کارها از پرونده ")):
        if (ambiguous_action_text(raw) or len(raw)>600
                or any(c in raw for c in ("«","»",'"',"'",";","؛","؟","?","\n","\r"))):
            return InspectionIntent("document_schedule_invalid")
        m=re.fullmatch(r"(شروع پیگیری )?برنامه کارها از پرونده ([1-9][0-9]{0,8}) کارهای (.+) با ([1-4]) نفر و مهلت ([1-9][0-9]{0,3}) دقیقه",raw.translate(DIGITS))
        if m:
            tasks=tuple(k.strip() for k in re.split(r"[،,]",m[3]))
            if (2<=len(tasks)<=4 and all(valid_text_query("پیشنیاز کار "+k)
                    and valid_text_query(k) for k in tasks) and int(m[5])<=1440):
                return InspectionIntent("document_schedule_start" if m[1] else "document_schedule",goal_id=int(m[2]),keys=tasks,
                                        workers=int(m[4]),deadline=int(m[5]))
        return InspectionIntent("document_schedule_invalid")
    # The origin-neutral status alias is exact, not a generic question prefix.
    status_alias=re.fullmatch(r"وضعیت برنامه ([1-9][0-9]{0,8})",raw.translate(DIGITS))
    if status_alias:return InspectionIntent("document_progress_status",goal_id=int(status_alias[1]))
    verified_reopen=re.fullmatch(r"بازگشایی کار ت(?:ا|أ)یید[ ‌]?شده در برنامه ([1-9][0-9]{0,8}) کار (.+)",raw.translate(DIGITS))
    if verified_reopen and not ambiguous_action_text(raw) and valid_text_query(verified_reopen[2]):
        return InspectionIntent("document_progress_reopen_verified",goal_id=int(verified_reopen[1]),subject=verified_reopen[2])
    if raw.startswith(("تکمیل کار در برنامه ","بازگشایی کار در برنامه ","بازبرنامه ریزی برنامه ","وضعیت برنامه مستند ","زمان باقی مانده کار در برنامه ","بازنشانی زمان کار در برنامه ","مقایسه برنامه مستند ")):
        if (ambiguous_action_text(raw) or len(raw)>240 or any(c in raw for c in ("«","»",'"',"'",";","؛","؟","?","\n","\r"))):
            return InspectionIntent("document_progress_invalid")
        m=re.fullmatch(r"(تکمیل|بازگشایی) کار در برنامه ([1-9][0-9]{0,8}) کار (.+)",raw.translate(DIGITS))
        if m and valid_text_query(m[3]):
            return InspectionIntent("document_progress_done" if m[1]=="تکمیل" else "document_progress_undo",goal_id=int(m[2]),subject=m[3])
        m=re.fullmatch(r"بازبرنامه ریزی برنامه ([1-9][0-9]{0,8}) با ([1-4]) نفر و زمان باقی مانده ([1-9][0-9]{0,3}) دقیقه",raw.translate(DIGITS))
        if m and int(m[3])<=1440:
            return InspectionIntent("document_progress_replan",goal_id=int(m[1]),workers=int(m[2]),deadline=int(m[3]))
        m=re.fullmatch(r"زمان باقی مانده کار در برنامه ([1-9][0-9]{0,8}) کار (.+) ([1-9][0-9]{0,2}) دقیقه",raw.translate(DIGITS))
        if m and valid_text_query(m[2]) and int(m[3])<=120:
            return InspectionIntent("document_progress_estimate",goal_id=int(m[1]),subject=m[2],minutes=int(m[3]))
        m=re.fullmatch(r"بازنشانی زمان کار در برنامه ([1-9][0-9]{0,8}) کار (.+)",raw.translate(DIGITS))
        if m and valid_text_query(m[2]):
            return InspectionIntent("document_progress_reset",goal_id=int(m[1]),subject=m[2])
        m=re.fullmatch(r"مقایسه برنامه مستند ([1-9][0-9]{0,8}) با ([1-4]) نفر و مهلت ([1-9][0-9]{0,3}) دقیقه در برابر ([1-4]) نفر و مهلت ([1-9][0-9]{0,3}) دقیقه",raw.translate(DIGITS))
        if m and max(int(m[3]),int(m[5]))<=1440:
            return InspectionIntent("document_progress_compare",goal_id=int(m[1]),workers=int(m[2]),deadline=int(m[3]),alternate_workers=int(m[4]),alternate_deadline=int(m[5]))
        m=re.fullmatch(r"وضعیت برنامه(?: مستند)? ([1-9][0-9]{0,8})",raw.translate(DIGITS))
        if m:return InspectionIntent("document_progress_status",goal_id=int(m[1]))
        return InspectionIntent("document_progress_invalid")
    # Explicit immutable historical document collection. Inputs are
    # bounded, and no file access follows from this recognition.
    if raw.startswith(("ساخت پرونده مستند از هدف ","پاسخ مستند پرونده ","وضعیت پرونده مستند ")):
        if (ambiguous_action_text(raw) or len(raw)>600
                or any(c in raw for c in ("«","»",'"',"'", ";","؛","؟","?"))):
            return InspectionIntent("document_dossier_invalid")
        m=re.fullmatch(r"ساخت پرونده مستند از هدف ([1-9][0-9]{0,8}(?: و [1-9][0-9]{0,8}){1,7})",raw.translate(DIGITS))
        if m:
            ids=tuple(map(int,m[1].split(" و ")))
            if len(set(ids))==len(ids):
                return InspectionIntent("document_dossier_create",goal_ids=ids)
        m=re.fullmatch(r"وضعیت پرونده مستند ([1-9][0-9]{0,8})",raw.translate(DIGITS))
        if m:
            return InspectionIntent("document_dossier_status",goal_id=int(m[1]))
        m=re.fullmatch(r"پاسخ مستند پرونده ([0-9۰-۹٠-٩]{1,9}) کلید(?:ها|های)? (.+)",raw)
        if m:
            gid=int(m[1].translate(DIGITS));keys=tuple(k.strip() for k in re.split(r"[،,]",m[2]))
            if gid>0 and 1<=len(keys)<=5 and all(valid_text_query(k) for k in keys):
                return InspectionIntent("document_dossier_query",goal_id=gid,keys=keys)
        return InspectionIntent("document_dossier_invalid")
    # Explicit conditional knowledge scope; never enters ordinary world
    # knowledge retrieval or automatic candidate discovery.
    prefix = re.match(r"استنتاج از فرض(?:‌| )های مستند ت[اأ]یید(?:‌| )?شده:",raw)
    if prefix:
        query = raw[prefix.end():].strip()
        if (not query or len(query)>500 or ambiguous_action_text(raw)
                or any(c in raw for c in ("«","»",'"',"'", ";","؛"))):
            return InspectionIntent("document_learned_query_invalid")
        return InspectionIntent("document_learned_query",query=query)
    learning_prefixes = ("پیشنهاد یادگیری از هدف ", "وضعیت پیشنهاد یادگیری از هدف ", "لغو پیشنهاد یادگیری از هدف ", "بازبینی محلی پیشنهاد یادگیری از هدف ")
    if raw.startswith(learning_prefixes):
        if ambiguous_action_text(raw) or len(raw)>120:
            return InspectionIntent("document_learning_invalid")
        m=re.fullmatch(r"(وضعیت |لغو |بازبینی محلی )?پیشنهاد یادگیری از هدف ([1-9][0-9]{0,8}) سطر ([1-9][0-9]{0,3})",raw.translate(DIGITS))
        if m:
            action={None:"document_learning","وضعیت ":"document_learning_status","لغو ":"document_learning_cancel","بازبینی محلی ":"document_learning_review"}[m[1]]
            return InspectionIntent(action,goal_id=int(m[2]),line_refs=((int(m[2]),int(m[3])),))
        return InspectionIntent("document_learning_invalid")
    # A separately bounded, explicit read-only hypothetical question.
    # Only this grammar accepts a terminal question mark; no other command
    # becomes executable by normalizing punctuation.
    if raw.startswith("استنتاج مستند از "):
        if ambiguous_action_text(raw) or len(raw)>600 or any(c in raw for c in ("«","»",'"',"'",";","؛")):
            return InspectionIntent("document_logic_invalid")
        m=re.fullmatch(r"استنتاج مستند از (.+?): آیا (.+?)[؟?]?",raw.translate(DIGITS))
        if m:
            refs=[]
            for item in m[1].split(" و "):
                ref=re.fullmatch(r"هدف ([1-9][0-9]{0,8}) سطر ([1-9][0-9]{0,3})",item)
                if ref is None:break
                refs.append((int(ref[1]),int(ref[2])))
            else:
                if 1<=len(refs)<=8 and len(set(refs))==len(refs) and 1<=len(m[2])<=200:
                    return InspectionIntent("document_logic",query=m[2],line_refs=tuple(refs))
        return InspectionIntent("document_logic_invalid")
    # Raw syntax must be safe before recognizing any command. Preserve an
    # exact file path, not a normalized filename guessed from speech.
    if ambiguous_action_text(raw) or len(raw)>240 or any(x in raw for x in ("«","»",'"',"'",";","؛","؟","?")):
        return None
    m=re.fullmatch(r"هدف\s*:\s*جستجوی واژه(?:‌| )?های (.+?) در فایل (.+)",raw)
    if m:
        if valid_text_query(m[1]) and valid_text_scope(m[2]):
            return InspectionIntent("preview",m[2],kind="text_evidence",query=m[1])
        return InspectionIntent("invalid",kind="text_evidence")
    m=re.fullmatch(r"هدف\s*:\s*گزارش فایل(?:‌| )?های پوشه (.+)",raw)
    if m:
        return InspectionIntent("preview",m[1]) if valid_scope(m[1]) else InspectionIntent("invalid")
    m=re.fullmatch(r"هدف\s*:\s*مقایسه ستون (.+?) از فایل (.+?) با فایل (.+?)(?: بر اساس ستون (.+))?",raw)
    if m:
        column,scope,second,group=m[1],m[2],m[3],m[4] or ""
        if (valid_csv_scope(scope) and valid_csv_scope(second) and scope.casefold()!=second.casefold()
                and valid_column(column) and (not group or valid_column(group)) and column!=group):
            return InspectionIntent("preview",scope,kind="csv_comparison",column=column,group=group,second_scope=second)
        return InspectionIntent("invalid",kind="csv_comparison")
    m=re.fullmatch(r"هدف\s*:\s*تحلیل ستون (.+?) از فایل (.+?)(?: بر اساس ستون (.+))?",raw)
    if m:
        column,scope,group=m[1],m[2],m[3] or ""
        if valid_csv_scope(scope) and valid_column(column) and (not group or valid_column(group)) and column!=group:
            return InspectionIntent("preview",scope,kind="csv_analysis",column=column,group=group)
        return InspectionIntent("invalid",kind="csv_analysis")
    s=normalize_prose(raw,joiners="space").translate(DIGITS)
    m=re.fullmatch(r"پاسخ مستند کلید (.+?) از هدف ([1-9][0-9]{0,8})(?: و ([1-9][0-9]{0,8}))?",s)
    if m and valid_text_query(m[1]):
        return InspectionIntent("document_answer",goal_id=int(m[2]),query=m[1],second_goal_id=int(m[3] or 0))
    if s.startswith("پاسخ مستند کلید "):
        return InspectionIntent("document_answer_invalid")
    m=re.fullmatch(r"شروع برنامه جبرانی مطالعه از مقایسه ([1-9][0-9]{0,8}) با ([0-9]{1,4}) دقیقه",s)
    if m:
        return InspectionIntent("study_start",goal_id=int(m[1]),budget=int(m[2]))
    # Use raw label exactly, not normalized prose, to avoid changing CSV keys.
    m=re.fullmatch(r"پیشرفت هدف ([0-9۰-۹٠-٩]{1,9}) درس (.{1,80}) مجموع ([0-9۰-۹٠-٩]{1,4}) دقیقه",raw)
    if m and m[2]==m[2].strip() and all(c.isprintable() for c in m[2]):
        return InspectionIntent("study_progress",goal_id=int(m[1].translate(DIGITS)),
                                subject=m[2],minutes=int(m[3].translate(DIGITS)))
    if s.startswith(("شروع برنامه جبرانی مطالعه","پیشرفت هدف ")):
        return InspectionIntent("study_invalid")
    m=re.fullmatch(r"برنامه جبرانی مطالعه از مقایسه ([1-9][0-9]{0,8}) با ([0-9]{1,4}) دقیقه",s)
    if m:
        return InspectionIntent("recovery",goal_id=int(m[1]),budget=int(m[2]))
    if s.startswith("برنامه جبرانی مطالعه از مقایسه "):
        return InspectionIntent("recovery_invalid")
    m=re.fullmatch(r"(اجرای|ادامه|وضعیت|لغو) هدف ([1-9][0-9]{0,8})",s)
    if m:
        return InspectionIntent({"اجرای":"run","ادامه":"step","وضعیت":"status","لغو":"cancel"}[m[1]],goal_id=int(m[2]))
    return None
