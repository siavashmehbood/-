from types import SimpleNamespace

import pytest

from core.orchestrator import Orchestrator
from core.cognitive_system import CognitiveSystem
from tools.desktop import DesktopTools


def test_receipt_distinguishes_calculation_failure_from_value():
    def failed(*args, **kwargs):
        raise ValueError("تقسیم بر صفر")
    fake = SimpleNamespace(
        router=SimpleNamespace(choose=lambda text: ("calculate", {"expression":"6/0"})),
        run_tool=failed,
    )
    receipt = Orchestrator._auto_tool_outcome(fake, "۶ تقسیم بر صفر")
    assert receipt["success"] is False
    assert "صفر" in receipt["answer"]
    fake.run_tool = lambda *args, **kwargs: 5
    assert Orchestrator._auto_tool_outcome(fake, "۲+۳")["success"] is True
    assert Orchestrator._auto_tool(fake, "۲+۳") == "5"


def test_mutating_tool_is_not_executed_by_legacy_read_adapter():
    def forbidden(*args, **kwargs):
        raise AssertionError("write tool bypass")
    fake = SimpleNamespace(
        router=SimpleNamespace(choose=lambda text: ("create_folder", {"path":"test"})),
        run_tool=forbidden,
    )
    assert Orchestrator._auto_tool_outcome(fake, "create folder test") is None
    assert Orchestrator._auto_tool(fake, "create folder test") is None


@pytest.mark.parametrize("checked,answer_status,verification_status,answer,user_text,expected", [
    ("PASS","DIRECT_FACT","PASS","۵","۲+۳",True),
    ("UNKNOWN","UNKNOWN","UNKNOWN","UNKNOWN: شواهد کافی ندارم","۲+۳",False),
    ("PASS","TOOL_ERROR","PASS","محاسبه انجام نشد","۲+۳",False),
    ("PASS","TOOL_OBSERVATION","PASS","receipt","۲+۳",False),
    ("PASS","FEEDBACK","PASS","ack","۲+۳",False),
    ("PASS","DIRECT_FACT","PASS","۵","موضوع قبلی",False),
])
def test_cognitive_learning_uses_current_successful_outcome_only(
        checked, answer_status, verification_status, answer, user_text, expected):
    result=SimpleNamespace(accepted=True,status=checked)
    trace=SimpleNamespace(user_text=user_text,answer_status=answer_status,verification_status=verification_status)
    assert CognitiveSystem._verified_learning_outcome("۲+۳",answer,result,trace) is expected


@pytest.mark.parametrize("flag,percent,ac,expected", [
    (128,255,1,{"available":False,"percent":None,"plugged":None}),
    (255,50,1,{"available":False,"percent":None,"plugged":None}),
    (1,255,1,{"available":False,"percent":None,"plugged":None}),
    (1,75,1,{"available":True,"percent":75,"plugged":True}),
    (1,0,0,{"available":True,"percent":0,"plugged":False}),
    (1,50,255,{"available":True,"percent":50,"plugged":None}),
])
def test_windows_battery_sentinels_are_not_fake_measurements(flag, percent, ac, expected):
    assert DesktopTools._decode_windows_battery(flag, percent, ac) == expected


def test_native_windows_battery_api_reports_available_or_unknown():
    import os
    if os.name != "nt":
        pytest.skip("native Windows API")
    result=DesktopTools._windows_battery()
    assert isinstance(result["available"],bool)
    if result["available"]:
        assert 0 <= result["percent"] <= 100
    else:
        assert result["percent"] is None


def test_runtime_tool_receipts_do_not_reuse_previous_trace_or_award_failure_credit(tmp_path, monkeypatch):
    import json
    from pathlib import Path
    from runtime.app import IranRuntime

    config=json.loads((Path(__file__).parents[1]/"config.json").read_text(encoding="utf-8-sig"))
    config["language_engine"]["enabled"]=False
    (tmp_path/"config.json").write_text(json.dumps(config),encoding="utf-8")
    runtime=IranRuntime(tmp_path)
    try:
        runtime.internet_access.disable()
        runtime.handle("۲ + ۳")
        xp=runtime.effect_learning.state["xp"]
        error=runtime.handle("۶ تقسیم بر صفر")
        assert "صفر" in error and not error.startswith("UNKNOWN:"), error
        assert runtime.cognitive_system.last_trace.answer_status == "TOOL_ERROR"
        assert runtime.cognitive_system.last_trace.user_text == "۶ تقسیم بر صفر"
        assert runtime.cognitive_system.pipeline.last_verification_evidence[0]["predicate"] == "execution_error"
        assert not any(r[0]=="tool_result" and "تقسیم بر صفر" in r[1] for r in runtime.memory.recent(80))
        assert runtime.effect_learning.state["xp"] == xp
        answer=runtime.handle("ساعت الان")
        assert "زمان سیستم" in answer
        assert runtime.cognitive_system.last_trace.user_text == "ساعت الان"
        assert runtime.cognitive_system.last_trace.answer_status == "TOOL_OBSERVATION"
        run_tool=runtime.orchestrator.run_tool
        monkeypatch.setattr(runtime.orchestrator,"run_tool",
            lambda name,**kwargs: {"available":False,"percent":None,"plugged":None}
            if name=="get_battery" else run_tool(name,**kwargs))
        battery=runtime.handle("وضعیت باتری")
        assert "وضعیت باتری" in battery and "دسترس" in battery
        assert runtime.cognitive_system.last_trace.answer_status == "TOOL_OBSERVATION"
        assert runtime.cognitive_system.last_trace.user_text == "وضعیت باتری"
    finally:
        runtime.close()
