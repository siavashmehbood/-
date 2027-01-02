"""Bounded local mathematics tutor; no external model or learning authority.

A lesson/exercise is transient dialogue state, not a knowledge or skill update.
Only explicit teaching requests and tightly scoped follow-ups are recognized.
"""
from dataclasses import dataclass
import random
import re

from core.persian_numbers import DIGITS, NUMBER, parse_quantity_integer
from core.sequence_derivation import Recurrence

KEY = "sequence_tutor"
TOPICS = {"arithmetic", "geometric", "compare", "index", "explicit"}


@dataclass(frozen=True)
class TutorReply:
    answer: str
    state: dict | None
    status: str
    evidence: tuple = ()


def normalize(text):
    return re.sub(r"\s+", " ", str(text or "").translate(DIGITS)
                  .replace("‌", " ").replace("ي", "ی").replace("ك", "ک")).strip(" ؟?!.،")


def term(kind, first, step, n):
    if kind not in {"arithmetic", "geometric"} or not 1 <= n <= 12:
        raise ValueError("unsupported sequence")
    return first + (n-1)*step if kind == "arithmetic" else first * step**(n-1)


def _lesson_topic(s):
    if not re.search(r"دنباله|روابط بازگشتی|رابطه بازگشتی|شماره جمله", s):
        return None
    if "حسابی" in s and "هندسی" in s: return "compare"
    if "حسابی" in s: return "arithmetic"
    if "هندسی" in s: return "geometric"
    if "شماره جمله" in s or "بازگشتی" in s: return "index"
    return None


def _int(s):
    sign = -1 if s.startswith(("-", "منفی ")) else 1
    s = s.removeprefix("-").removeprefix("منفی ").removeprefix("+")
    if re.fullmatch(r"\d{1,18}", s):
        return sign*int(s)
    n = parse_quantity_integer(s)
    return None if n is None else sign*n


def _exercise_valid(e):
    return (isinstance(e, dict) and e.get("kind") in {"arithmetic", "geometric"}
            and all(type(e.get(k)) is int for k in ("first", "step", "n"))
            and -100 <= e["first"] <= 100 and -10 <= e["step"] <= 10
            and 2 <= e["n"] <= 12)


def _state(prior):
    if not isinstance(prior, dict) or prior.get("topic") not in TOPICS:
        return None
    st = {"topic": prior["topic"], "exercise": prior["exercise"] if _exercise_valid(prior.get("exercise")) else None,
            "attempts": min(100, max(0, prior.get("attempts", 0))) if type(prior.get("attempts")) is int else 0,
            "count": min(1000, max(0, prior.get("count", 0))) if type(prior.get("count")) is int else 0}
    if "derivation" in prior:
        try:
            d=prior["derivation"]
            if (not isinstance(d,dict) or set(d)!={"relation","phase"}
                    or d["phase"] not in {"concept","moves","value","solved"} or st["topic"]!="explicit"
                    or st["exercise"] is not None):
                return None
            relation=Recurrence.from_dict(d["relation"])
            st["derivation"]={"relation":relation.as_dict(),"phase":d["phase"]}
        except (ValueError,TypeError,KeyError):
            return None
    elif st["topic"]=="explicit":return None
    return st



def _label(kind):
    return "حسابی" if kind == "arithmetic" else "هندسی"


def _steps(e):
    a, d, n = e["first"], e["step"], e["n"]
    result = term(e["kind"], a, d, n)
    expression = f"{a} + ({n}-1) × ({d})" if e["kind"] == "arithmetic" else f"{a} × ({d})^({n}-1)"
    return result, f"از جملهٔ اول تا جملهٔ {n}، دقیقاً {n-1} بار جلو می‌رویم.\n{expression} = {result}"


def _example(kind, rng, simple=False):
    a = rng.randint(2, 6) if simple else rng.randint(3, 12)
    d = rng.randint(2, 4) if simple else rng.randint(2, 7)
    if kind == "geometric": d = rng.randint(2, 4)
    e = {"kind":kind, "first":a, "step":d, "n":4}
    seq = "، ".join(str(term(kind,a,d,i)) for i in range(1,5))
    action = f"هر بار {d} واحد جمع می‌کنیم" if kind == "arithmetic" else f"هر بار در {d} ضرب می‌کنیم"
    _, solution = _steps(e)
    return f"دنبالهٔ {_label(kind)}: {seq}\n{action}. {solution}"


def _lesson(topic, rng, simple=False):
    index = "n شمارهٔ جمله است، نه مقدار آن. چون از جملهٔ اول شروع می‌کنیم، برای رسیدن به جملهٔ n تعداد حرکت‌ها n−1 است."
    if topic == "index":
        return ("در رابطهٔ بازگشتی، aₙ مقدار جملهٔ n و aₙ₋₁ مقدار جملهٔ قبلی است؛ نه aₙ منهای یک. "
                "مثلاً اگر n=4 باشد، aₙ₋₁=a₃ و aₙ₋₂=a₂ است.\n"+index+"\n"+_example("arithmetic",rng,simple))
    parts = []
    if topic in {"compare", "arithmetic"}:
        parts.append("حسابی یعنی اختلاف دو جملهٔ پیاپی ثابت است: aₙ = a₁ + (n−1)d.\n"+_example("arithmetic",rng,simple))
    if topic in {"compare", "geometric"}:
        parts.append("هندسی یعنی هر جمله از ضرب جملهٔ قبلی در نسبت ثابت ساخته می‌شود: aₙ = a₁ × r^(n−1).\n"+_example("geometric",rng,simple))
    return "\n\n".join(parts)+"\n\n"+index+" اگر آماده‌ای، یک تمرین حل کنیم."


# Deliberately full-match request patterns. Never swallow compound questions,
# commands, quoted tool instructions or autonomous 'خودت یاد بگیر' missions.
_TOPIC = r"(?:فرق (?:بین )?)?(?:دنباله(?: های)? )?(?:حسابی و (?:دنباله )?هندسی|هندسی و (?:دنباله )?حسابی|حسابی|هندسی|روابط بازگشتی|رابطه بازگشتی|شماره جمله(?: در دنباله)?)"
_LEARN = re.compile(rf"(?:(?:لطفا|لطفاً) )?(?:(?:می خوام|می خواهم|میخوام|میخواهم) (?:اول )?)?{_TOPIC}(?: رو| را)?(?: به من| بهم)? (?:یاد بگیرم|یاد بده|درس بده|آموزش بده|توضیح بده)(?: از پایه| از صفر)?")
_LEARN_PREFIX = re.compile(rf"(?:(?:لطفا|لطفاً) )?(?:به من|بهم) {_TOPIC}(?: رو| را)? (?:یاد بده|درس بده|آموزش بده|توضیح بده)")
_PRACTICE = re.compile(r"(?:(?:حالا|خب|بعدش|لطفا|لطفاً) )?(?:یک |یه )?تمرین(?: دیگه| جدید| دیگر| بعدی)?(?: (?:رو بده|را بده|بده|بپرس|طرح کن))(?: (?:ولی|اما) (?:جواب(?:ش| رو|ش رو| را|ش را)?|پاسخ(?:ش| رو|ش رو| را|ش را)?) (?:رو )?(?:نگو|ندِه|نده))?")
_CUSTOM = re.compile(rf"(?:یک |یه )?تمرین دنباله (حسابی|هندسی) با جمله اول ((?:-|منفی )?{NUMBER}) و (قدر اختلاف|اختلاف|نسبت|قدر نسبت) ((?:-|منفی )?{NUMBER}) و (?:شماره جمله|جمله شماره) ({NUMBER}) (?:بده|طرح کن)(?: ولی جوابش رو نگو)?")
_SIMPLER = re.compile(r"(?:با مثال ساده ترش کن|با مثال ساده تر توضیح بده|ساده تر(?:ش کن| بگو| توضیح بده)|مثال(?: ساده تر| دیگه| دیگر| بزن)|یه مثال بزن|یک مثال بزن|دوباره توضیح بده|نفهمیدم|متوجه نشدم|چرا n[-−]1|چرا از n یکی کم می کنیم|چرا تعداد حرکت ها یکی کمتره)")
_HINT = re.compile(r"(?:راهنمایی(?: کن| بده)?|یه راهنمایی بده|یک راهنمایی بده|کمک کن|از کجا شروع کنم|نمی دونم|نمیدونم|نمی دانم)")
_SOLUTION = re.compile(r"(?:جواب(?:ش| رو|ش رو| را|ش را)? (?:بگو|بده)|حلش کن|حل کامل(?: رو| را)? بده|راه حل(?: رو| را)? بگو)")
_ANSWER = re.compile(rf"(?:(?:جواب(?:م)?|پاسخ(?:م)?)(?: میشه| می شه| است| هست|:)? )?((?:-|\+|منفی )?(?:\d{{1,18}}|{NUMBER}))")



# Explicit symbolic/word-labelled recurrence, never a generic equation
# parser. No eval; bounded signed integers with a single previous term.
_SYMBOLS=str.maketrans("₀₁₂₃₄₅₆₇₈₉ₙ₋−×","0123456789n--*")
_RULE=r"a(?:_?n-1|\(n-1\)|_\{n-1\})"
_NUMBER_SIGNED=r"[+-]?[0-9]{1,3}"
_SYMBOLIC=re.compile(rf"رابطه بازگشتی a(?:_?1|\(1\))\s*=\s*({_NUMBER_SIGNED}) و a(?:_?n|\(n\))\s*=\s*"
                     rf"(?:({_NUMBER_SIGNED})\s*\*\s*)?{_RULE}(?:\s*([+-])\s*([0-9]{{1,3}}))?"
                     r"(?: تا جمله ([0-9]{1,2}))? (?:رو|را) (?:مرحله به مرحله )?(?:درس بده|توضیح بده|یاد بده)")
_WORD_RULE=re.compile(r"رابطه بازگشتی با جمله اول (-?[0-9]{1,3}) و ضریب (-?[0-9]{1,3}) و مقدار ثابت (-?[0-9]{1,3})(?: تا جمله ([0-9]{1,2}))? (?:رو|را) (?:مرحله به مرحله )?(?:درس بده|توضیح بده|یاد بده)")
_DIFF_RULE=re.compile(r"فرق (?:بین )?رابطه بازگشتی و (?:فرمول|رابطه) صریح(?: دنباله)? (?:چیه|چیست|رو توضیح بده|را توضیح بده)")
_GUIDED_SIMPLER=re.compile(r"(?:با (?:یه|یک) مثال (?:خیلی )?(?:آسون|آسان|ساده) توضیح بده|با مثال خودمون توضیح بده|ساده تر بگو|نفهمیدم|متوجه نشدم)")
_WHY_INDEX=re.compile(r"چرا n\s*[-−]\s*([1-9][0-9]?)")
_DERIVE=re.compile(r"(?:فرمول صریحش رو (?:بگو|در بیار)|فرمول صریح را به دست بیار|چجوری به جواب رسیدیم|چطور به جواب آخر رسیدیم|این فرمول چجوری در اومد|جمله آخر چجوری در اومد)")


def _parse_recurrence(s):
    # Input was already normalized by shared preflight; remove whitespace
    # only within the indexed symbol and preserve the surrounding request.
    s=s.translate(_SYMBOLS)
    m=_SYMBOLIC.fullmatch(s)
    if m:
        a=int(m[1]);p=int(m[2]) if m[2] is not None else 1
        q=int(m[4])*(-1 if m[3]=="-" else 1) if m[4] else 0
        n=int(m[5] or 4)
    else:
        m=_WORD_RULE.fullmatch(s)
        if not m:return None
        a,p,q,n=int(m[1]),int(m[2]),int(m[3]),int(m[4] or 4)
    return Recurrence.from_dict(dict(first=a,multiplier=p,offset=q,target=n))


def _guided_state(r,phase,count=1):
    return {"topic":"explicit","exercise":None,"attempts":0,"count":count,
            "derivation":{"relation":r.as_dict(),"phase":phase}}


def _purpose(r):
    return ("رابطهٔ بازگشتی مقدار هر جمله را از جملهٔ قبلی می‌سازد؛ فرمول صریح مقدار جملهٔ n را مستقیم، بدون حساب کردن تمام جمله‌های قبلی، می‌دهد. "
            "شمارهٔ n با مقدار جمله فرق دارد.\n"
            f"جملهٔ اول a₁={r.first}؛ {r.relation()}\n"
            f"برای حرکت به جمله بعد، {r.operation()}.\n"+r.partial_example())


def _guided_question(st,r):
    phase=st["derivation"]["phase"]
    if phase=="moves":
        return f"از جمله شماره ۱ تا شماره {r.target} چند حرکت لازم است؟ فقط تعداد حرکت را بگو."
    if phase=="value":
        return f"حالا از {r.first} شروع کن و {r.target-1} بار {r.operation()}. مقدار جملهٔ شماره {r.target} چند است؟"
    return ""


def _start_guided(r,count=1):
    r.values() # Verify before creating the scope.
    st=_guided_state(r,"moves",count)
    return TutorReply(_purpose(r)+"\n"+_guided_question(st,r),st,"PRACTICE")


def _guided(s,st,r,rng):
    phase=st["derivation"]["phase"]
    if re.fullmatch(r"(?:اول )?(?:بگو )?(?:این رابطه|این فرمول|این درس|رابطه بازگشتی) (?:به چه درد می خوره|به چه درد میخوره|چه کاربردی داره|چه کاربردی دارد|چرا لازمه)",s):
        return TutorReply("هدف این است که از یک مقدار شروع، قدم بعدی را حساب کنیم؛ اگر فقط جمله دهم لازم باشد، فرمول مستقیم به ما کمک می‌کند همه جمله‌های بین راه را جداگانه حساب نکنیم. فعلاً سراغ فرمول صریح نمی‌رویم.\n"+_guided_question(st,r),st,"EXAMPLE")
    if _PRACTICE.fullmatch(s):
        if phase in {"moves","value"} and not any(w in s for w in ("جدید","دیگه","دیگر","بعدی")):
            return TutorReply(_guided_question(st,r),st,"PRACTICE")
        # Rotate operation family so transfer is not merely the same numbers.
        mode=st["count"]%3
        p,q=(1,rng.choice([-5,2,4])) if mode==0 else (rng.randint(2,4),0) if mode==1 else (rng.randint(2,4),rng.choice([-2,1,3]))
        fresh=Recurrence(rng.randint(2,9),p,q,rng.randint(4,7))
        return _start_guided(fresh,st["count"]+1)
    match=_WHY_INDEX.fullmatch(s)
    if match:
        return TutorReply(r.index_explanation(int(match[1]))+"\n"+_guided_question(st,r),st,"HINT")
    if _GUIDED_SIMPLER.fullmatch(s) or _SIMPLER.fullmatch(s) or _HINT.fullmatch(s):
        text=_purpose(r)
        if phase=="moves":
            text+="\nهر پیکان بین دو شماره یک حرکت است: "+" → ".join(map(str,range(1,r.target+1)))
        elif phase=="value":text+="\n"+r.index_explanation()
        elif phase in {"concept","solved"}:
            # Same recurrence, smaller concrete worked example; no random
            # replacement of the lesson or exercise, no new method.
            v=r.values()
            text=(f"همان مثال: از {r.first} شروع می‌کنیم. برای هر قدم، {r.operation()}.\n"
                  +"شماره جمله: "+" → ".join(map(str,range(1,r.target+1)))+
                  "\nمقدار جمله: "+" → ".join(map(str,v))+
                  f"\nپس {r.target-1} حرکت داریم و مقدار جملهٔ {r.target} برابر {v[-1]} است. فرمول صریح همین نتیجه را مستقیم می‌دهد: {r.explicit()}.")
        return TutorReply(text+"\n"+_guided_question(st,r),st,"HINT" if phase in {"moves","value"} else "EXAMPLE")
    if _SOLUTION.fullmatch(s) or _DERIVE.fullmatch(s):
        st["derivation"]["phase"]="solved"
        return TutorReply(r.derivation(),st,"SOLUTION",_evidence(r.closed(r.target)))
    match=_ANSWER.fullmatch(s)
    if not match or phase not in {"moves","value"}:return None
    guess=_int(match[1])
    if guess is None:return None
    expected=r.target-1 if phase=="moves" else r.closed(r.target)
    if guess==expected:
        if phase=="moves":
            st["derivation"]["phase"]="value";st["attempts"]=0
            return TutorReply(f"درسته! {r.target} شماره داریم ولی فقط {expected} حرکت بین آن‌هاست.\n"+_guided_question(st,r),st,"CORRECT")
        st["derivation"]["phase"]="solved"
        return TutorReply("درسته! حالا همان روش جایگذاری را به فرمول صریح می‌رسانیم.\n"+r.derivation(),st,"CORRECT",_evidence(expected))
    st["attempts"]=min(100,st["attempts"]+1)
    if phase=="moves":
        detail=("خود شمارهٔ جمله را به جای تعداد حرکت گفتی." if guess==r.target else
                "یک حرکت کمتر شمردی." if guess==r.target-2 else "تعداد حرکت‌ها درست نیست.")
        return TutorReply(detail+"\nشماره‌ها: "+" → ".join(map(str,range(1,r.target+1)))+
                          "\nفقط فاصله‌های بین شماره‌ها را بشمار.\n"+_guided_question(st,r),st,"RETRY")
    values=r.values(min(13,r.target+1))
    detail=("به نظر می‌رسد یک حرکت بیشتر رفتی." if guess==values[r.target] else
            "به نظر می‌رسد یک حرکت کمتر رفتی." if guess==values[r.target-2] else
            "شماره و تعداد حرکت درست‌اند؛ محاسبهٔ هر حرکت را دوباره بررسی کن.")
    return TutorReply(detail+"\n"+r.partial_example()+"\n"+_guided_question(st,r),st,"RETRY")


def respond(text, prior, turn_number):
    s = normalize(text)
    st = _state(prior)
    rng = random.Random(int(turn_number)+173)
    topic = _lesson_topic(s)
    try:
        recurrence=_parse_recurrence(s)
        if recurrence is not None:return _start_guided(recurrence)
        if re.fullmatch(r"رابطه بازگشتی a[0-9₀-₉ₙ₋a_n+−*×^/=(){} -]+ و a[0-9₀-₉ₙ₋a_n+−*×^/=(){} -]+(?: تا جمله [0-9]{1,2})? (?:رو|را) (?:مرحله به مرحله )?(?:درس بده|توضیح بده|یاد بده)",s):
            return TutorReply("برای حل مرحله‌ای فعلاً فقط رابطه مرتبه اول aₙ=p×aₙ₋₁+q با جمله اول و اعداد صحیح را پشتیبانی می‌کنم؛ عبارت یا پارامترها را روشن‌تر بنویس.",None,"CLARIFY")
        if _DIFF_RULE.fullmatch(s):
            recurrence=Recurrence(3,1,2,4)
            return TutorReply(_purpose(recurrence)+"\n"+recurrence.derivation()+"\nاگر آماده‌ای، یک تمرین حل کنیم.",
                              _guided_state(recurrence,"concept",0),"LESSON",_evidence(recurrence.closed(4)))
    except ValueError:
        return TutorReply("این درس فقط اعداد صحیح: جمله اول و ثابت تا ۱۰۰، ضریب تا ۱۰ و شماره ۲ تا ۱۲ را پشتیبانی می‌کند.",None,"CLARIFY")
    except ArithmeticError:
        return TutorReply("محاسبهٔ دنباله قابل تأیید نیست.",None,"CLARIFY")
    custom = _CUSTOM.fullmatch(s)
    if custom:
        a,d,n = (_int(custom[i]) for i in (2,4,5))
        kind = "arithmetic" if custom[1]=="حسابی" else "geometric"
        e = {"kind":kind,"first":a,"step":d,"n":n}
        if (kind=="arithmetic") != ("اختلاف" in custom[3]):
            return TutorReply("در دنبالهٔ حسابی قدر اختلاف و در دنبالهٔ هندسی قدر نسبت لازم است.",None,"CLARIFY")
        if not _exercise_valid(e):
            return TutorReply("برای این تمرین، جملهٔ اول تا ۱۰۰، اختلاف یا نسبت تا ۱۰ و شمارهٔ جمله بین ۲ و ۱۲ باشد.",None,"CLARIFY")
        st={"topic":kind,"exercise":e,"attempts":0,"count":1}
        return _prompt(st)
    if topic and (_LEARN.fullmatch(s) or _LEARN_PREFIX.fullmatch(s)):
        return TutorReply(_lesson(topic,rng),{"topic":topic,"exercise":None,"attempts":0,"count":0},"LESSON")
    if st is None: return None
    if s in {"درس رو تموم کن","پایان تمرین","درس را تمام کن","دیگه تمرین نده"}:
        return TutorReply("باشه، تمرین این درس را فعلاً می‌بندیم.",None,"END")
    if "derivation" in st:
        try:return _guided(s,st,Recurrence.from_dict(st["derivation"]["relation"]),rng)
        except (ValueError,ArithmeticError):return TutorReply("درس یا محاسبه قابل تأیید نیست.",None,"CLARIFY")
    if _PRACTICE.fullmatch(s):
        if st["exercise"] and "جدید" not in s and "دیگه" not in s and "دیگر" not in s and "بعدی" not in s:
            return _prompt(st)
        kind = st["topic"]
        if kind not in {"arithmetic","geometric"}:
            kind = "arithmetic" if st["count"] % 2 == 0 else "geometric"
        e={"kind":kind,"first":rng.randint(2,15),"step":rng.randint(2,4) if kind=="geometric" else rng.choice([-5,-3,2,4,6,7]),"n":rng.randint(4,7)}
        st.update(exercise=e,attempts=0,count=st["count"]+1)
        return _prompt(st)
    e=st["exercise"]
    if _SIMPLER.fullmatch(s):
        if e: return _hint(st)
        return TutorReply(_lesson(st["topic"],rng,True),st,"EXAMPLE")
    if not e: return None
    if _HINT.fullmatch(s): return _hint(st)
    result, steps = _steps(e)
    if _SOLUTION.fullmatch(s):
        st["exercise"]=None
        return TutorReply("حل تمرین:\n"+steps,st,"SOLUTION",_evidence(result))
    match = _ANSWER.fullmatch(s)
    if not match: return None
    guess = _int(match[1])
    if guess is None: return None
    if guess == result:
        st["exercise"]=None
        return TutorReply("درسته!\n"+steps+"\nاگر خواستی، تمرین بعدی را می‌دهم.",st,"CORRECT",_evidence(result))
    st["attempts"]+=1
    a,d,n=e["first"],e["step"],e["n"]
    if n<12 and guess==term(e["kind"],a,d,n+1):
        detail="یک بار بیشتر از حد لازم پیش رفتی."
    elif n>2 and guess==term(e["kind"],a,d,n-1):
        detail="یک مرحله کم پیش رفتی."
    elif e["kind"]=="geometric" and guess==a+(n-1)*d:
        detail="به‌جای ضرب پیاپی، اختلاف ثابت را به کار بردی؛ این دنباله هندسی است."
    else:
        detail="هنوز به مقدار درست نرسیدی."
    return TutorReply(detail+" "+_hint(st).answer,st,"RETRY")


def _evidence(result):
    return ({"subject":"دنباله","predicate":"sequence_result","object":str(result),
             "source":"local_sequence_calculation","resolved":True},)


def _prompt(st):
    e=st["exercise"]
    label="قدر اختلاف" if e["kind"]=="arithmetic" else "قدر نسبت"
    return TutorReply(f"تمرین دنبالهٔ {_label(e['kind'])}: جملهٔ اول {e['first']}، {label} {e['step']} است.\nجملهٔ شمارهٔ {e['n']} چند می‌شود؟ جواب را خودت بگو.",st,"PRACTICE")


def _hint(st):
    e=st["exercise"]
    action="اختلاف را جمع کن" if e["kind"]=="arithmetic" else "در نسبت ضرب کن"
    return TutorReply(f"از جملهٔ اول ({e['first']}) شروع کن. {e['n']-1} بار {action}. هنوز جواب نهایی را نمی‌گویم؛ دوباره امتحان کن.",st,"HINT")
