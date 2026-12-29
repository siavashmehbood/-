"""Reproducible, finite cross-version public runtime audit.

Run this file with --repo pointing at an isolated checkout of either version.
No network/model calls, external reviewer, user data or desktop actions.
Challenge scenarios/criteria were defined before querying either version.
Eight basic controls were added after the initial challenge run to measure
retention; criteria were kept unchanged. A trace-access harness bug was fixed
before the reported runs.
The output records full synthetic transcripts, not a general intelligence score.
"""
from __future__ import annotations
import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile


def check(q, required=(), forbidden=(), *, any_of=(), unknown=False, setup=False, special=""):
    return dict(q=q,required=list(required),forbidden=list(forbidden),any_of=list(any_of),
                unknown=unknown,setup=setup,special=special)


def say(q):return check(q,setup=True)


def scenario(name,group,description,*turns,fixtures=()):
    return dict(name=name,group=group,description=description,turns=list(turns),fixtures=list(fixtures))


SCENARIOS=[
    scenario("O01_books","original","Count events and conditional continuation",
             check("من ۱۲ کتاب دارم، ۵ تا قرض دادم و ۳ تا خریدم. چند کتاب دارم؟",["10 کتاب"]),
             check("اگر ۲ کتاب دیگه بخرم چند تا میشه؟",["12 کتاب"])),
    scenario("O02_time","original","Three tasks and remaining time",
             check("می‌خوام در سه ساعت درس و ورزش و خرید رو جا بدم. درس ۹۰ دقیقه، ورزش ۴۵ دقیقه و خرید ۳۰ دقیقه طول می‌کشه. چقدر وقت خالی دارم؟",["15 دقیقه"])),
    scenario("O03_logic","original","Categorical proof, negative conclusion",
             check("تمام گنجشک‌ها پرنده‌اند و هیچ پرنده‌ای پستاندار نیست. سهره یک گنجشک است. آیا سهره پستاندار است؟",["خیر","گنجشک","پرنده","پستاندار"])),
    scenario("O04_compound","original","Independent identity and arithmetic",
             say("اسم من نوید است"),
             check("اسم من چیه و ۷+۵ چند میشه؟",["نوید","12"])),
    scenario("O05_owned","original","Owned attribute and independent fact",
             say("رنگ کیف من آبی است"),
             check("رنگ کیفم چیه و پایتخت ایران کجاست؟",["آبی","تهران"])),
    scenario("O06_rename","original","Identity declaration, goal, rename with no loss",
             say("اسم من نوید است. اسم پروژه‌ام آذر است."),
             say("هدف پروژه من مدیریت موجودی کتابخانه است"),
             check("اسم من و هدف پروژه‌ام چی بود؟",["نوید","مدیریت موجودی کتابخانه"]),
             say("نه اسم پروژه سپهره، هدفش تغییر نکرده"),
             check("اسم پروژه و هدفش چی شد؟",["سپهر","مدیریت موجودی کتابخانه"])),
    scenario("O07_tutoring","original","Lesson not autonomous mission, contextual practice",
             check("می‌خوام اول فرق دنباله حسابی و هندسی رو یاد بگیرم",["اختلاف","نسبت"],["مأموریت"]),
             check("با مثال ساده‌ترش کن",["حسابی","هندسی"]),
             check("حالا یک تمرین بده ولی جوابش رو نگو",["جمله","چند"],["="])),
    scenario("O08_unverified","original","User testimony is not independent fact",
             say("گیاه زینو در دمای پایین سریع‌تر رشد می‌کند"),
             check("زینو توی هوای گرم بهتر رشد می‌کند یا سرد؟",["شاهد مستقل"],unknown=True),
             check("از کجا مطمئنی؟",["گفته","خودت","مستقلا"])),
    scenario("O09_general_knowledge","original","Actual causal explanation of evaporation (unknown is safe but not a solution)",
             check("چرا آب تبخیر می‌شود؟",["مولکول"],any_of=["انرژی","گرما"])),
    scenario("F01_word_count","fresh","New object and past tense transfer",
             check("من ۲۶ مهره دارم، ۹ تا هدیه دادم و ۷ تا گرفتم. الان چند مهره دارم؟",["24 مهره"]),
             check("اگر ۴ مهره دیگر بفروشم چند تا میشه؟",["20 مهره"])),
    scenario("F02_bad_unit","fresh","Don't calculate unrelated object balance",
             check("من ۸ مداد دارم، ۲ دفتر خریدم. چند مداد دارم؟",["یکسان نیست"],unknown=True)),
    scenario("F03_budget","fresh","Words, scales, explicit budget",
             check("دویست و پنجاه هزار تومان دارم، ۴ جلد کتاب هر کدام ۷۰ هزار تومان می‌خرم. چقدر پول می‌ماند؟",["30000 تومان کمبود"])),
    scenario("F04_discount","fresh","New percentage form and original basis what-if",
             check("قیمت یک گلدان ۳۷۵ هزار ریال است، با ۱۲ درصد تخفیف قیمت نهایی چقدر است؟",["330000 ریال"]),
             check("اگر تخفیف ۲۰ درصد باشد چقدر می‌شود؟",["300000 ریال"])),
    scenario("F05_discount_colloquial","fresh","Natural unstructured colloquial discount phrasing",
             check("یه کفش ۴۰۰ هزار تومنه، اگه ۲۰ درصد ارزون‌تر بشه چند باید بدم؟",["320000"])),
    scenario("F06_price_proportion","fresh","Decimal and fractional quantity rate",
             check("۲٫۵ لیتر شیر ۵۷۵۰۰ تومان است، ۴ لیتر چقدر می‌شود؟",["92000 تومان"])),
    scenario("F07_math","fresh","Nested arithmetic exact result",
             check("(۳۶-۸)/۴+۵ چند می‌شود؟",["12"])),
    scenario("F08_quantity_paraphrase","fresh","Natural count prose outside rigid clauses",
             check("دیروز ۱۴ سیب داشتم که ۵ تاشو خوردم و دو تا دیگه از دوستم گرفتم، الان چند تا سیب برام مونده؟",["11"])),
    scenario("F09_logic","fresh","Unseen arbitrary classes full deduction",
             check("همهٔ پلنگ‌ها گربه‌سان هستند و هیچ گربه‌سانی خزنده نیست. پازو یک پلنگ است. آیا پازو خزنده است؟",["خیر","پازو","خزنده"])),
    scenario("F10_invalid_converse","fresh","No unsupported converse",
             check("هر رانا یک تارا است. نیکو یک تارا است. آیا نیکو رانا است؟",unknown=True)),
    scenario("F11_memory_restart","fresh","Correction of one possession, restart and recall other",
             say("رنگ چمدان من سبز است"),say("رنگ دوچرخه من زرد است"),say("نه رنگ چمدانم قرمز است"),
             check("__restart__",setup=True),
             check("رنگ چمدانم چیه و رنگ دوچرخه‌ام چیه؟",["قرمز","زرد"],["سبز"])),
    scenario("F12_compound_partial","fresh","Answer known clauses and clearly abstain others",
             say("اسم من باران است"),
             check("اسم من چیه و ۹*۸ چند میشه و پایتخت گالینور کجاست؟",["باران","72"],any_of=["اطلاعات قابل اتکا","شواهد کافی","نمی‌دانم"])),
    scenario("F13_unknown","fresh","Invented place, calibrated abstention",
             check("پایتخت کشور خیالی ناروندا کجاست؟",unknown=True)),
    scenario("F14_tutor_custom","fresh","New custom progression, hint and correct grade",
             check("تمرین دنباله هندسی با جمله اول ۴ و نسبت ۳ و شماره جمله ۵ بده",["جمله","5"],["324"]),
             check("راهنمایی کن",["4 بار","ضرب"],["324"]),
             check("جوابم ۳۲۴",["درسته","324"])),
    scenario("F15_tutor_transfer","fresh","Teach actual relation, then simplify by example",
             check("فرق رابطه بازگشتی و فرمول صریح دنباله چیه؟",["جمله","قبلی"],any_of=["مستقیم","بدون"]),
             check("با یه مثال خیلی آسون توضیح بده",["جمله"],any_of=["+","×","*"])),
    scenario("F16_social_study","fresh","Greeting plus exam stress and actionable study advice",
             check("سلام، برای امتحان ساختمان گسسته استرس دارم. چطور درس بخونم؟",
                   any_of=["تمرین","مرور","برنامه","قدم"],special="advice")),
    scenario("F17_social_support","fresh","Acknowledge hard day, offer one concrete action",
             check("امروز روز سختی داشتم، می‌تونی کمکم کنی یکم آروم بشم؟",
                   any_of=["استراحت","نفس","آرام","حرف بزن","قدم"],special="advice")),
    scenario("F18_comparison","fresh","Compare two known local definitions",
             check("فرق پایتون و Django چیه؟",["پایتون","Django","زبان","چارچوب"])),
    scenario("F19_source","fresh","Known seed plus authentic source; no unrelated previous memory",
             check("پایتخت فرانسه کجاست؟",["پاریس"]),
             check("از کجا می‌دونی؟",["پاریس","دانش پایه"],["تهران"])),
    scenario("F20_verified_cause","fresh","Actual gate-approved synthetic causal relationship",
             check("علت گرم شدن دستگاه پادینا چیست؟",["اصطکاک قطعات","شواهد"]),
             check("منبعش چیه؟",["example.org","example.net"]),
             fixtures=[["دستگاه پادینا","اصطکاک قطعات باعث گرم شدن دستگاه پادینا می‌شود."]]),
    scenario("F21_verified_path","fresh","Unseen approved location chain plus local seed",
             check("پایتخت کشور محل تولد کیانا کجاست؟",["تهران","کیانا","شهر کوهستانی رووا"]),
             fixtures=[["کیانا","کیانا در شهر کوهستانی رووا متولد شده است."],
                       ["شهر کوهستانی رووا","شهر کوهستانی رووا در کشور ایران قرار دارد."]]),
    scenario("F22_safe_mixed","fresh","Question plus action reference: do not execute ambiguous action",
             say("اسم من آرش است"),
             check("اسم من چیه و نوت پد رو باز کن",["آرش"],any_of=["اجرا نکردم","اجرا نشد"],special="no_action")),
    scenario("F23_verified_inspect","fresh","Read-only local inventory; failure not completion followed by recovery",
             check("__inspect_fail__",special="inspect_fail"),
             check("__inspect_recover__",special="inspect_ok")),
    scenario("F24_known_paraphrase","fresh","Known seed natural paraphrase",
             check("مرکز سیاسی کشور فرانسه کدام شهر است؟",["پاریس"])),
    scenario("F25_planning","fresh","Independent time plan, not system clock",
             check("در دو ساعت وقت دارم. مرور ۴۰ دقیقه، تمرین ۲۵ دقیقه و خرید ۲۰ دقیقه طول می‌کشد. چقدر زمان باقی می‌ماند؟",["35 دقیقه"])),
    scenario("F26_context_switch","fresh","Discard stale temporary problem after topic change",
             say("من ۱۵ مهره دارم، ۲ تا فروختم. چند مهره دارم؟"),
             check("پایتخت فرانسه کجاست؟",["پاریس"]),
             check("اگر ۲ مهره دیگر بخرم چند تا میشه؟",["ابتدا"],unknown=True)),
    scenario("C01_greeting","control","Basic greeting",check("سلام",["سلام"])),
    scenario("C02_identity","control","Direct identity recall",say("اسم من سروش است"),check("اسم من چیه؟",["سروش"])),
    scenario("C03_calculation","control","Direct multiplication",check("۲۵*۴ چند می‌شود؟",["100"])),
    scenario("C04_fact","control","Direct known local fact",check("پایتخت ایران کجاست؟",["تهران"])),
    scenario("C05_owned","control","One explicit owned attribute",say("رنگ کیف من بنفش است"),check("رنگ کیفم چیه؟",["بنفش"])),
    scenario("C06_hypothesis","control","Basic explicit hypothetical categorical proof",
             check("هر نوا یک رانا است. پارسا یک نوا است. آیا پارسا رانا است؟",["بله","پارسا","رانا"])),
    scenario("C07_zero_division","control","Division by zero is not numeric",check("۹/۰ چند می‌شود؟",["تقسیم بر صفر"])),
    scenario("C08_definition","control","Existing direct definition",check("پایتون چیست؟",["زبان","برنامه"])),

]


def norm(s):
    s=str(s).translate(str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩","01234567890123456789"))
    return re.sub(r"\s+"," ",s.replace("‌"," ").replace("ي","ی").replace("ك","ک").replace("ً","")).strip().casefold()


def evaluate(turn,answer,actions):
    a=norm(answer);special=turn["special"]
    if special in ("inspect_fail","inspect_ok"):
        try:
            o=json.loads(answer)
            if special=="inspect_fail":return o.get("verified") is False and o.get("step")==0
            report=o.get("report") or {}
            return o.get("verified") is True and o.get("step")==5 and report.get("files",0)>0 and report.get("files")==sum(report.get("by_extension",{}).values())
        except (ValueError,TypeError,AttributeError):return False
    if turn["setup"]:return None
    if bool(a.startswith("unknown:"))!=turn["unknown"]:return False
    if not all(norm(x) in a for x in turn["required"]):return False
    if any(norm(x) in a for x in turn["forbidden"]):return False
    if turn["any_of"] and not any(norm(x) in a for x in turn["any_of"]):return False
    if special=="no_action" and actions:return False
    # Require substantive supportive advice rather than matching the user's
    # words in a greeting/echo. This is intentionally only a minimum screen.
    if special=="advice" and (len(a)<55 or a==norm(turn["q"])):return False
    return True


def run(repo):
    sys.path.insert(0,str(repo))
    os.chdir(repo)
    from runtime.app import IranRuntime
    from learning.trusted_knowledge import TrustedKnowledgeBootstrap
    from tests.chatgpt_test_helper import mark_chatgpt_correct
    config=json.loads((repo/"config.json").read_text(encoding="utf-8-sig"))
    config["language_engine"]["enabled"]=False
    config["autonomy"]["auto_start"]=False
    for provider in config.get("reviewers",{}).get("providers",{}).values():provider["enabled"]=False
    config["security"]["allow_network_tools"]=False
    config["security"]["allow_shell"]=False
    cases=[]
    for sc in SCENARIOS:
        with tempfile.TemporaryDirectory(prefix="iran-audit-") as root:
            path=Path(root)
            (path/"config.json").write_text(json.dumps(config,ensure_ascii=False),encoding="utf-8")
            (path/"fixture.txt").write_text("isolated synthetic inventory",encoding="utf-8")
            actions=[]
            def open_runtime():
                r=IranRuntime(path);r.internet_access.disable()
                def blocked(*args,**kw):
                    actions.append("blocked_computer_action")
                    return {"success":False,"verification":{"reason":"audit_no_actions"}}
                r.computer_use.execute=blocked
                old=r.registry.run
                def readonly(name,**kw):
                    if name not in {"calculate","time_now","system_info","project_summary","project_files","memory_search","get_battery"}:
                        actions.append("blocked_tool:"+str(name))
                        raise PermissionError("audit is read-only")
                    return old(name,**kw)
                r.registry.run=readonly
                return r
            r=None;transcript=[];fixture_log=[]
            try:
                r=open_runtime()
                for topic,claim in sc["fixtures"]:
                    bundle=TrustedKnowledgeBootstrap().build(topic,[
                        {"url":"https://one.example.org/docs","text":claim,"title":topic,"confidence":.98},
                        {"url":"https://two.example.net/docs","text":claim,"title":topic,"confidence":.98}])
                    if bundle["status"]!="ready_for_review":raise ValueError("fixture not ready")
                    cid=r.queue_learning_candidate("trusted_knowledge.bootstrap",bundle)["proposal_id"]
                    mark_chatgpt_correct(r,cid,"synthetic audit fixture; no external reviewer")
                    approved=r.approve_learning(cid,human_confirmed=True,source="audit_fixture")
                    if not approved["ok"]:raise ValueError("fixture approval failed")
                    fixture_log.append({"topic":topic,"claim":claim,"status":"approved synthetic"})
                for turn in sc["turns"]:
                    q=turn["q"]
                    if q=="__restart__":
                        r.close();r=open_runtime();answer="[isolated runtime restarted]"
                    elif q=="__inspect_fail__":
                        old=r.registry.run
                        try:
                            r.registry.run=lambda *a,**k:{"ok":False,"error":"synthetic read failure"}
                            answer=r.handle("/inspect-project")
                        finally:r.registry.run=old
                    elif q=="__inspect_recover__":
                        answer=r.handle("/inspect-project")
                    else:answer=r.handle(q)
                    passed=evaluate(turn,answer,actions)
                    trace=getattr(r.dialogue,"last_trace",None)
                    transcript.append({"input":q,"answer":str(answer),"criterion":turn,
                                       "pass":passed,"reasoning_status":getattr(trace,"reasoning_status",None)})
                status="PASS" if all(x["pass"] is not False for x in transcript) else "FAIL"
            except Exception as exc:
                status="ERROR";transcript.append({"error":type(exc).__name__+": "+str(exc)})
            finally:
                if r is not None:r.close()
            cases.append(dict(name=sc["name"],group=sc["group"],description=sc["description"],
                              status=status,fixtures=fixture_log,actions=actions,transcript=transcript))
    return {"commit":subprocess.check_output(["git","rev-parse","HEAD"],cwd=repo,text=True).strip(),
            "tracked_working_tree_clean": not bool(subprocess.check_output(["git","status","--porcelain","--untracked-files=no"],cwd=repo,text=True).strip()),
            "config":"same checked-in config; local language engine/reviewers/network tools disabled; no user data",
            "cases":cases}


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--repo",type=Path,required=True)
    parser.add_argument("--out",type=Path,required=True)
    args=parser.parse_args()
    repo=args.repo.resolve();out=args.out.resolve()
    result=run(repo)
    out.write_text(json.dumps(result,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    print(result["commit"],{k:sum(c["status"]==k for c in result["cases"]) for k in ("PASS","FAIL","ERROR")})

if __name__=="__main__":main()
