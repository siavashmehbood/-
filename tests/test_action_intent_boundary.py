"""Real public entry point with a recording adapter: no actual desktop action."""
import pytest

from core.tool_router import ToolRouter, classify_action
from tests.test_compound_turn_grounding import make_runtime


@pytest.mark.parametrize("query",[
    "چطور می‌تونم ماشین حساب را باز کنم؟",
    "آیا باز کردن نوت پد خطر دارد؟",
    "عبارت «open notepad» یعنی چه؟",
    "نمی‌خوام صدا رو کمتر کنی",
    "اسکرین شات چیست؟",
    "اگر صدا رو قطع کنم چه می‌شود؟",
    "به من بگو معنی create folder demo چیست",
    "من دیروز ماشین حساب را باز کردم",
    "ما امروز گفتیم نوت پد رو باز کن",
    "نوت پد رو باز نکن",
    "چه کسی گفت open calculator",
    'دوستم به من گفت "volume up"',
    "لطفا معنی screenshot را بگو",
    "don't open notepad",
    "do not mute",
    "can I open calculator?",
    "می‌تونی بگی ماشین حساب را باز کنم؟",
    "آیا صدا را کمتر کنم",
    "create folder ..",
    "create folder safe/other",
    "create folder sample.",
    "create folder .hidden",
    "create folder CON",
    "create folder LPT1.txt",
    "open notepad and open calculator",
])
def test_non_requests_do_not_reach_action_adapter(tmp_path,monkeypatch,query):
    r=make_runtime(tmp_path)
    try:
        calls=[]
        monkeypatch.setattr(r.computer_use,"execute",lambda *a,**k:calls.append((a,k)) or {"success":True})
        assert classify_action(query).kind!="request"
        assert ToolRouter().choose(query)[0] not in {"open_application","screenshot","set_volume","create_folder"}
        answer=r.handle(query)
        assert not calls,query
        assert answer!="انجام شد.",query
    finally:r.close()


@pytest.mark.parametrize("query,tool,args",[
    ("نوت پد را باز کن لطفاً","open_application",{"name":"notepad"}),
    ("لطفا وي‌اس‌كد رو باز کن","open_application",{"name":"vscode"}),
    ("می‌تونی ماشین حساب رو باز کنی؟","open_application",{"name":"calculator"}),
    ("اسکرین‌شات بگیر","screenshot",{}),
    ("می‌تونی اسکرین شات بگیری؟","screenshot",{}),
    ("صدا رو کمتر کن","set_volume",{"direction":"down","steps":2}),
    ("می‌تونی صدا را قطع کنی؟","set_volume",{"direction":"mute","steps":1}),
    ("could you open notepad?","open_application",{"name":"notepad"}),
    ("please take a screenshot","screenshot",{}),
    ("create a test folder named Sample-12","create_folder",{"path":"Sample-12"}),
    ("volume up please","set_volume",{"direction":"up","steps":2}),
])
def test_explicit_requests_preserve_arguments_and_dispatch_once(tmp_path,monkeypatch,query,tool,args):
    r=make_runtime(tmp_path)
    try:
        calls=[]
        monkeypatch.setattr(r.computer_use,"execute",lambda *a,**k:calls.append((a,k)) or {"success":True})
        assert classify_action(query).candidate()==(tool,args)
        assert ToolRouter().choose(query)==(tool,args)
        answer=r.handle(query)
        assert answer=="انجام شد.",answer
        assert len(calls)==1 and calls[0][0][1:]==(tool,args),calls
    finally:r.close()


def test_decision_owner_rejects_unlicensed_action_candidate(tmp_path,monkeypatch):
    r=make_runtime(tmp_path)
    try:
        calls=[]
        monkeypatch.setattr(r.computer_use,"execute",lambda *a,**k:calls.append((a,k)) or {"success":True})
        monkeypatch.setattr(r.orchestrator.router,"choose",lambda q:("open_application",{"name":"notepad"}))
        assert r.handle("open calculator")!="انجام شد."
        assert not calls
        result=r.cognitive_system.decide_computer_action("open calculator",{})
        assert result["status"]=="safe_stop" and result["reason"]=="no_explicit_action_request"
    finally:r.close()
