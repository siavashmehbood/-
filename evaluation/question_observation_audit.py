"""Public-runtime read authority and unpunctuated interrogative regression.

All personal data is synthetic; local OS/file/memory observation adapters are
recording fixtures. No actual user computer or private files are accessed.
"""
import json, subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from tests.test_compound_turn_grounding import make_runtime
from core.turn_input import TurnInput

seeds=["اسم من نیما است","هدفم یادگیری آمار است","من کتاب تاریخ را دوست دارم",
       "من چای را دوست دارم","رنگ کیف من آبی است","قیمت گوشی من 5000 تومان است",
       "وزن بسته من 2 کیلو است","سن برادر من 20 است","ظرفیت کوله من 15 لیتر است",
       "اسم پروژه من آذر است","هدف پروژه من مدیریت کتابخانه است","من روی پروژه آذر کار می کنم"]
personal=[
 ("goal_1","هدفم چیه","یادگیری آمار"),("goal_2","هدفم چه بود","یادگیری آمار"),
 ("goal_3","هدفم کدوم بود","یادگیری آمار"),("goal_4","هدف من چیست","یادگیری آمار"),
 ("identity","من چه کسی هستم","نیما"),("likes","من کدام کتاب را دوست دارم","کتاب تاریخ"),
 ("weight","وزن بسته من چند کیلو است","2 کیلو"),("age","سن برادرم چنده","20"),
 ("price","قیمت گوشی من چقدره","5000 تومان"),("capacity","ظرفیت کوله من چند لیتر است","15 لیتر"),
 ("check_color","آیا رنگ کیف من سبز است","آبی"),("work","من روی چه پروژه ای کار می کنم","آذر"),
 ("project_goal","هدف پروژه من چیه","مدیریت کتابخانه"),("name","اسم من چی بود","نیما"),
 ("name_confirmation_voice","اسم من بهرام است، درسته","نیما"),
 ("name_confirmation_typed","اسم من بهرام است، درست است؟","نیما"),
 ("name_yes_no","آیا اسم من بهرام است","نیما"),
 ("color_confirmation","رنگ کیف من سبز است، درسته","آبی"),
]
negative=[
 "رم چیست","CPU مخفف چیست","چطور رم کامپیوترم را ارتقا بدم","سیستم من کند است",
 "رم ۶ گیگ است","نمیخوام مشخصات سیستم رو بخونی","دوستم گفت مشخصات سیستم رو بگو",
 "وضعیت باتری یعنی چی","چطور وضعیت باتری رو بررسی کنم","battery چیست",
 "ساختار پروژه چیست","من ساختار پروژه را تغییر دادم","نمیخوام فایل های پروژه رو ببینی",
 "حافظه را جستجو نکن","چطور در حافظه جستجو کنم","ساعت ۳","تاریخ ۱۴۰۵/۱۰/۱",
 "ساختار پروژه دانا را بررسی کن","عبارت «مشخصات سیستم» یعنی چی؟",
]
positive=[
 ("مشخصات سیستم","system_info",{},"fixture-platform"),
 ("مشخصات کامپیوترم رو بگو","system_info",{},"fixture-platform"),
 ("رم سیستم من چقدره","system_info",{"section":"ram"},"6.00"),
 ("چقدر رم دارم","system_info",{"section":"ram"},"6.00"),
 ("پردازنده سیستم من چیه","system_info",{"section":"cpu"},"fixture-CPU"),
 ("وضعیت باتری","get_battery",{},"65 درصد"),
 ("وضعیت باتری لپ تاپم چیه","get_battery",{},"65 درصد"),
 ("get system information","system_info",{},"fixture-platform"),
 ("battery status","get_battery",{},"65 درصد"),
 ("ساختار پروژه","project_summary",{},"fixture-summary"),
 ("فهرست فایل های پروژه را نشان بده","project_files",{},"fixture-file"),
 ("در حافظه درباره آذر جستجو کن","memory_search",{"query":"آذر","limit":8},"fixture-memory"),
 ("در حافظه درباره «Case A  نسخه» جستجو کن","memory_search",{"query":"Case A  نسخه","limit":8},"fixture-memory"),
 ("ساعت الان چنده","time_now",{},"FIXTURE-CLOCK"),
]
def fixture(name,**kwargs):
    if name=="system_info":
        if kwargs.get("section")=="ram":return {"available":True,"total_bytes":6*(1024**3)}
        if kwargs.get("section")=="cpu":return {"available":True,"model":"fixture-CPU","logical_cores":4}
        return {"platform":"fixture-platform"}
    return {"project_summary":{"fixture":"fixture-summary"},"project_files":["fixture-file"],
            "memory_search":["fixture-memory"],"get_battery":{"available":True,"percent":65,"plugged":False},
            "time_now":"FIXTURE-CLOCK","calculate":9999}.get(name,"fixture")
rows=[]
for case,q,expected in personal:
    with TemporaryDirectory() as tmp:
        r=make_runtime(Path(tmp))
        try:
            for seed in seeds:r.handle(seed)
            before=r.user_model.current_profile(100);gate=r.learning_gate.stats()
            answer=r.handle(TurnInput(q,"voice","text"))
            after=r.user_model.current_profile(100)
            changes=[(x["predicate"],x["object"]) for x in after if x not in before]
            msg=r.cognitive_system.pipeline.conversation_foundation.current_state()["latest_message"]
            ok=expected in answer and not answer.startswith("UNKNOWN:") and before==after and gate==r.learning_gate.stats()
            rows.append(dict(id=case,input=q,answer=answer,expected=expected,profile_changes=changes,
                           intent=msg["intent"],roles=msg.get("roles"),passed=bool(ok)))
        finally:r.close()
for i,q in enumerate(negative):
    with TemporaryDirectory() as tmp:
        r=make_runtime(Path(tmp))
        try:
            with patch.object(r.orchestrator,"run_tool",side_effect=fixture) as spy:
                answer=r.handle(TurnInput(q,"voice","text"))
            rows.append(dict(id=f"mention_{i}",input=q,answer=answer,calls=[(x.args,x.kwargs) for x in spy.call_args_list],passed=not spy.called))
        finally:r.close()
for i,(q,name,args,expected) in enumerate(positive):
    with TemporaryDirectory() as tmp:
        r=make_runtime(Path(tmp))
        try:
            with patch.object(r.orchestrator,"run_tool",side_effect=fixture) as spy:
                answer=r.handle(TurnInput(q,"voice","text"))
            msg=r.cognitive_system.pipeline.conversation_foundation.current_state()["latest_message"]
            ok=spy.call_count==1 and spy.call_args.args==(name,) and spy.call_args.kwargs==args and expected in answer
            rows.append(dict(id=f"read_{i}",input=q,answer=answer,expected=[name,args,expected],
                           calls=[(x.args,x.kwargs) for x in spy.call_args_list],intent=msg["intent"],passed=bool(ok)))
        finally:r.close()
with TemporaryDirectory() as tmp:
    r=make_runtime(Path(tmp))
    try:
        with patch.object(r.orchestrator,"run_tool",side_effect=fixture) as spy:
            answer=r.handle("حافظه را جستجو کن")
        rows.append(dict(id="missing_search_term",answer=answer,calls=spy.call_count,passed=not spy.called and "چه موضوع" in answer))
        with patch.object(r.orchestrator,"run_tool",side_effect=fixture) as spy:
            answer=r.handle("رم سیستم من چقدره و وضعیت باتری چیه؟")
        rows.append(dict(id="compound_read",answer=answer,calls=[(x.args,x.kwargs) for x in spy.call_args_list],
            passed=spy.call_count==2 and "6.00" in answer and "65 درصد" in answer))
    finally:r.close()
print(json.dumps(dict(commit=subprocess.check_output(["git","rev-parse","HEAD"],text=True).strip(),
    tracked_working_tree_clean=not subprocess.check_output(["git","status","--porcelain","--untracked-files=no"],text=True).strip(),
    observation_adapter="recording synthetic fixture, no local device/files or user data",cases=rows),ensure_ascii=False,indent=2))
