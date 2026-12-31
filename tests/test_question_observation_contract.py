"""Real ingress tests for question slots and observation authority."""
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import pytest
from core.question_form import recognize_question
from core.read_intent import classify_read, ReadIntent
from core.tool_router import ToolRouter
from core.turn_input import TurnInput
from core.orchestrator import Orchestrator
from runtime.app import IranRuntime
from tests.test_compound_turn_grounding import make_runtime

@pytest.mark.parametrize("q,kind",[
    ("من چه کسی هستم","who"),("هدفم چیه","what"),("من کدام کتاب را دوست دارم","which"),
    ("وزن بسته من چند کیلو است","amount"),("سن برادرم چنده","amount"),
    ("آیا اسم من نیما است","yes_no"),("اسم من نیما است، درسته","yes_no"),
    ("قرار بعدی چه زمانی است","when"),("تهران کجاست","where"),
])
def test_interrogative_slots_without_punctuation(q,kind):
    f=recognize_question(q)
    assert f.kind=="question" and f.question_type==kind

@pytest.mark.parametrize("q",["من چند کتاب دارم","من بچه دارم","من کتاب «چه چیزی» را دوست دارم",
                              "هدفم مطالعه است","رنگ کیف من آبی است"])
def test_declarative_or_quoted_wh_is_not_a_question(q):
    assert recognize_question(q).kind=="statement"

def test_questions_read_real_slots_and_do_not_mutate_profile_even_after_restart(tmp_path):
    r=make_runtime(tmp_path)
    try:
        for seed in ["اسم من آریا است","هدفم یادگیری فیزیک است","من کتاب ریاضی را دوست دارم",
                     "من چای را دوست دارم","وزن چمدان من 7 کیلو است","سن خواهر من 23 است",
                     "قیمت گوشی من 9000 تومان است","رنگ کیف من سبز است","ظرفیت بطری من 2 لیتر است",
                     "اسم پروژه من رها است","هدف پروژه من ساخت کتابخانه است","من روی پروژه رها کار می کنم"]:
            r.handle(seed)
        before=r.user_model.current_profile(100);gate=r.learning_gate.stats()
        checks=[("هدفم کدوم بود","یادگیری فیزیک"),("هدف من چیست","یادگیری فیزیک"),
                ("هدف پروژه من چیه","ساخت کتابخانه"),("من چه کسی هستم","آریا"),
                ("من کدام کتاب را دوست دارم","کتاب ریاضی"),("وزن چمدان من چند کیلو است","7 کیلو"),
                ("سن خواهرم چنده","23"),("قیمت گوشی من چقدره","9000 تومان"),
                ("ظرفیت بطری من چند لیتر است","2 لیتر"),("من روی چه پروژه ای کار می کنم","رها"),
                ("اسم من نادر است، درسته","آریا"),("اسم من نادر است، درست است؟","آریا"),
                ("آیا رنگ کیف من قرمز است","سبز"),("رنگ کیف من قرمز است، درسته","سبز")]
        for i,(q,expected) in enumerate(checks):
            answer=r.handle(TurnInput(q,"voice" if i%2 else "typed","text"))
            assert expected in answer and not answer.startswith("UNKNOWN:"),q
            assert r.user_model.current_profile(100)==before,q
            assert r.learning_gate.stats()==gate,q
        assert "چای" not in r.handle("من کدام کتاب را دوست دارم")
    finally:r.close()
    r=IranRuntime(tmp_path)
    try:
        assert "آریا" in r.handle("اسم من چیه")
        assert "یادگیری فیزیک" in r.handle("هدفم چیه")
        assert "7 کیلو" in r.handle("وزن چمدان من چقدره")
        assert "سبز" in r.handle("رنگ کیف من چیه")
    finally:r.close()

def test_unanswered_personal_question_does_not_create_a_fact(tmp_path):
    r=make_runtime(tmp_path)
    try:
        assert r.handle("هدفم چیه").startswith("UNKNOWN:")
        assert not r.user_model.current_belief("goal")
        assert r.handle("ظرفیت بطری من چند لیتر است").startswith("UNKNOWN:")
        assert r.user_model.owned_property("ظرفیت","بطری") is None
        r.handle("نه، اسم من چیه؟")
        assert not r.user_model.current_belief("name")
        assert not any(u["reusable"] for u in r.input_fabric.recent()[-1]["units"])
    finally:r.close()

@pytest.mark.parametrize("q",[
    "CPU مخفف چیست","چطور رم کامپیوترم را ارتقا بدم","نمیخوام مشخصات سیستم رو بخونی",
    "دوستم گفت مشخصات سیستم رو بگو","وضعیت باتری یعنی چی","چطور وضعیت باتری رو بررسی کنم",
    "ساختار پروژه چیست","ساختار پروژه دانا را بررسی کن","حافظه را جستجو نکن","چطور در حافظه جستجو کنم",
    "ساعت ۳","تاریخ ۱۴۰۵/۱۰/۱","عبارت «فهرست فایل های پروژه» یعنی چی",
])
def test_mentions_do_not_inspect_data_on_typed_or_voice_turn(tmp_path,q):
    r=make_runtime(tmp_path)
    try:
        with patch.object(r.orchestrator,"run_tool") as spy:
            for modality in ("typed","voice"):
                r.handle(TurnInput(q,modality,"text"))
        assert not spy.called,q
        assert classify_read(q).kind!="request"
    finally:r.close()

def fixture(name,**kwargs):
    if name=="system_info":
        if kwargs.get("section")=="ram":return {"available":True,"total_bytes":8*(1024**3)}
        if kwargs.get("section")=="cpu":return {"available":True,"model":"fixture-CPU","logical_cores":4}
        return {"platform":"fixture-os"}
    return {"project_files":["fixture-file"],"project_summary":{"count":4},"memory_search":["fixture-memory"],
            "get_battery":{"available":True,"percent":0,"plugged":False},"time_now":"fixture-clock"}[name]

@pytest.mark.parametrize("q,name,args,expected",[
    ("رم سیستم من چقدره","system_info",{"section":"ram"},"8.00"),
    ("پردازنده کامپیوترم چیه","system_info",{"section":"cpu"},"fixture-CPU"),
    ("مشخصات کامپیوترم رو بگو","system_info",{},"fixture-os"),
    ("وضعیت باتری لپ‌تاپم چیه","get_battery",{},"0 درصد"),
    ("فهرست فایل های پروژه را نشان بده","project_files",{},"fixture-file"),
    ("ساختار پروژه","project_summary",{},"4"),
    ("در حافظه درباره «Case A  نسخه» جستجو کن","memory_search",{"query":"Case A  نسخه","limit":8},"fixture-memory"),
    ("ساعت الان چنده","time_now",{},"fixture-clock"),
])
def test_explicit_observation_only_reads_requested_slot(tmp_path,q,name,args,expected):
    r=make_runtime(tmp_path)
    try:
        with patch.object(r.orchestrator,"run_tool",side_effect=fixture) as spy:
            a=r.handle(TurnInput(q,"voice","text"))
        assert spy.call_count==1 and spy.call_args.args==(name,) and spy.call_args.kwargs==args
        assert expected in a,a
        msg=r.cognitive_system.pipeline.conversation_foundation.current_state()["latest_message"]
        assert msg["intent"]["name"]=="observation_request"
        assert msg["roles"]["candidates"]["read_intent"]["arguments"]==args
        assert r.cognitive_system.last_trace.answer_status=="TOOL_OBSERVATION"
    finally:r.close()

def test_scoped_search_and_compound_read_receipts(tmp_path):
    r=make_runtime(tmp_path)
    try:
        with patch.object(r.orchestrator,"run_tool",side_effect=fixture) as spy:
            assert "چه موضوع" in r.handle("حافظه را جستجو کن")
            assert not spy.called
            a=r.handle("رم سیستم من چقدره و وضعیت باتری چیه؟")
            assert spy.call_count==2 and "8.00" in a and "0 درصد" in a
            assert r.dialogue.last_trace.reasoning_status=="COMPOUND_SOLVED"
    finally:r.close()

def test_read_adapter_rejects_router_only_and_nonread_candidates():
    fake=SimpleNamespace(router=SimpleNamespace(choose=lambda _:("system_info",{})),run_tool=lambda *a,**k:pytest.fail("unlicensed read"))
    assert Orchestrator._auto_tool_outcome(fake,"رم چیست") is None
    assert Orchestrator._auto_tool_outcome(fake,"create folder x",read_intent=ReadIntent("request","create_folder",(("path","x"),))) is None
    assert Orchestrator._auto_tool_outcome(fake,"رم چیست",read_intent=ReadIntent("request","system_info",(("section","ram"),))) is None

def test_hardware_measurement_unavailable_not_fabricated(tmp_path,monkeypatch):
    import tools.system_observation as obs
    # Native API fixture; no user device is consulted.
    monkeypatch.setattr(obs,"os",SimpleNamespace(name="nt"))
    monkeypatch.setattr(obs,"_windows_total_bytes",lambda:8*1024**3)
    assert obs.observe_system_section("ram")=={"available":True,"total_bytes":8*1024**3}
    monkeypatch.setattr(obs,"_windows_total_bytes",lambda:None)
    assert obs.observe_system_section("ram")=={"available":False,"total_bytes":None}
    monkeypatch.undo()
    r=make_runtime(tmp_path)
    try:
        with patch.object(r.orchestrator,"run_tool",return_value={"available":False,"total_bytes":None}):
            assert "دسترس" in r.handle("رم سیستم من چقدره")
        with patch.object(r.orchestrator,"run_tool",return_value={"available":True,"percent":255,"plugged":False}):
            answer=r.handle("وضعیت باتری")
            assert "دسترس" in answer and "255" not in answer
    finally:r.close()


def test_native_system_section_returns_measurement_or_explicit_unknown():
    # Runs on the CI host, not on Siavash's device; never log hardware values.
    from tools.system_observation import observe_system_section
    result=observe_system_section("ram")
    assert type(result["available"]) is bool
    if result["available"]:assert type(result["total_bytes"]) is int and result["total_bytes"]>0
    else:assert result["total_bytes"] is None
