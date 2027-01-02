"""Declared plan independent optimum, exact scope, provenance, persistence."""
from copy import deepcopy
import hashlib
from itertools import product
import json
from pathlib import Path
import random
from unittest.mock import patch

import pytest

from core.user_plan import KEY, DeclaredPlan, canonical_plan, parse_request, problem_for, payload, restore
from core.inspection_goal import classify_inspection
from core.turn_input import TurnInput
from evaluation.user_plan_demo import GOAL, CONFIRM, token, run
from evaluation.document_report_export_demo import opt_in
from runtime.app import IranRuntime
from runtime.document_progress import _digest, _title, _progress_proof
from runtime.user_plan import assess, KIND, SCOPE
from tests.test_compound_turn_grounding import make_runtime
from tests.test_document_dossier import search


def test_public_direct_goal_demo():
    result=run()
    assert result["passed"],[t for t in result["transcript"] if not t["passed"]]


def test_declared_source_is_separate_from_historical_and_reports(tmp_path):
    root=tmp_path
    (root/"reports").mkdir()
    (root/"one.txt").write_text("مدت کار خواندن: 20 دقیقه\nپیشنیاز کار خواندن: بدون پیشنیاز\n",encoding="utf-8")
    (root/"two.txt").write_text("مدت کار مرور: 10 دقیقه\nپیشنیاز کار مرور: خواندن\n",encoding="utf-8")
    r=opt_in(root,make_runtime(root))
    try:
        for i,p in enumerate(("one.txt","two.txt"),1):search(r,p,i,"کار")
        assert "پرونده مستند 3" in r.handle("ساخت پرونده مستند از هدف ۱ و ۲")
        assert "برنامه مستند 4" in r.handle("شروع پیگیری برنامه کارها از پرونده ۳ کارهای خواندن، مرور با ۱ نفر و مهلت ۳۰ دقیقه")
        historical=deepcopy(r.goals.list()[-1])
        direct="برنامه ریزی هدف مطالعه با ۱ نفر و مهلت ۳۰ دقیقه: کار خواندن: ۲۰ دقیقه بدون پیشنیاز؛ کار مرور: ۱۰ دقیقه بعد از خواندن"
        before=r.goals.list();gate=r.learning_gate.stats();xp=r.effect_learning.stats()["xp"]
        with patch.object(r.registry,"run",wraps=r.registry.run) as spy,patch.object(r.computer_use,"execute",side_effect=AssertionError("unexpected computer action")):
            a=r.handle(direct)
            assert "پیش‌نمایش برنامه کاربر" in a and r.goals.list()==before
            assert "برنامه کاربر 5" in r.handle(CONFIRM+token(a))
            direct_row=r.goals.list()[-1]
            assert direct_row["kind"]==KIND and direct_row["scope"]==SCOPE
            receipt=direct_row["parameters"]["receipt"]
            assert receipt["source"]=="user_declared" and receipt["version"]==2
            assert "dossier" not in receipt and "dossier_binding" not in receipt
            assert "1 از 2" in r.handle("خواندن رو انجام دادم")
            assert "برنامه مستند 4" in r.handle("وضعیت برنامه ۴")
            assert r.goals.list()[3]==historical
            assert "0 از 2" in r.handle("چی مونده؟")
            assert "1 از 2" in r.handle("وضعیت برنامه ۵")
            before_report=r.goals.list()
            a=r.handle("پیش نمایش گزارش برنامه ۵ در فایل reports/direct.md")
            assert "گزارش برنامه اعلام‌شده کاربر ایران" in a and "سند یا منبع مستقلی بررسی نشده" in a
            assert not (root/"reports/direct.md").exists()
            from evaluation.document_report_export_demo import token as export_token, CONFIRM as EXPORT_CONFIRM
            out=r.handle(EXPORT_CONFIRM+export_token(a))
            data=(root/"reports/direct.md").read_bytes()
            assert "فایل جدید ساخته و با بازخوانی تأیید شد" in out and hashlib.sha256(data).hexdigest() in out
            assert "1 از 2" in data.decode() and "رسید تاریخی" not in data.decode() and "پرونده مستند" not in data.decode()
            artifact=r.cognitive_system.last_output["artifact_receipt"]
            assert artifact["source_proof"]==receipt_hash(r,5) and "historical_proof" not in artifact
            assert r.goals.list()==before_report
            assert not spy.called
        assert r.learning_gate.stats()==gate and r.effect_learning.stats()["xp"]==xp
    finally:r.close()


def receipt_hash(r,id):
    return next(row["parameters"]["proof"] for row in r.goals.list() if row["id"]==id)


def test_forged_preview_and_replay_receipt_and_inactive_scope(tmp_path):
    r=make_runtime(tmp_path)
    try:
        a=r.handle(GOAL)
        pending=deepcopy(r.dialogue.state.references[KEY])
        r.dialogue.state.references[KEY]["declared"]["deadline"]=50
        assert "تغییر کرده" in r.handle(CONFIRM+token(a))
        assert r.goals.list()==[]
        r.dialogue.state.references[KEY]=pending
        assert "برنامه کاربر 1" in r.handle(CONFIRM+token(a))
        rows=r.goals.list()
        assert len(rows)==1
        corruption=deepcopy(rows)
        params=corruption[0]["parameters"]
        params["receipt"]["makespan"]=39
        params["proof"]=_digest(params["receipt"])
        params["progress_proof"]=_progress_proof(params["proof"],params["reported"],params["estimates"])
        corruption[0]["title"]=_title(params["receipt"])
        r.goals._save(corruption)
        assert "قابل تأیید نیست" in r.handle("وضعیت برنامه ۱")
        assert "قابل تأیید نیست" in r.handle(GOAL)
        assert r.goals.list()==corruption
        # Declared receipts cannot be treated as unsigned legacy-progress rows.
        legacy=deepcopy(rows)
        legacy[0]["parameters"].pop("estimates");legacy[0]["parameters"].pop("progress_proof")
        r.goals._save(legacy)
        assert "رسید پیشرفت" in r.handle("وضعیت برنامه ۱")
        r.goals._save(rows)
        assert "0 از 4" in r.handle("وضعیت برنامه ۱")
        assert "سلام" in r.handle("سلام")
        assert "برنامهٔ فعال مشخص نیست" in r.handle("در همین برنامه چی مونده؟")
        assert r.goals.list()==rows
    finally:r.close()


@pytest.mark.parametrize("mutation",[
    '«{q}»','نه {q}','اگر {q}','گفتم {q}','{q}؟','{q}\nسلام','{q}؛ ماشین حساب رو باز کن',
    '{q}\u200b','{q}؛ کار دیگر: ۵ دقیقه بدون پیشنیاز',
])
def test_no_mixed_or_quoted_plan_authority(tmp_path,mutation):
    r=make_runtime(tmp_path)
    try:
        with patch.object(r.computer_use,"execute",side_effect=AssertionError("unexpected action")):
            r.handle(mutation.format(q=GOAL))
            assert KEY not in r.dialogue.state.references
            assert r.goals.list()==[]
    finally:r.close()


@pytest.mark.parametrize("mutation",[
    '«{q}»','نه {q}','اگر {q}','گفتم {q}','{q}؟','{q}\nسلام','{q}؛ ماشین حساب رو باز کن','{q}\u200b',
])
def test_nonconsenting_confirmation_expires(tmp_path,mutation):
    r=make_runtime(tmp_path)
    try:
        a=r.handle(GOAL)
        confirm=CONFIRM+token(a)
        with patch.object(r.computer_use,"execute",side_effect=AssertionError("unexpected action")):
            r.handle(mutation.format(q=confirm))
            assert KEY not in r.dialogue.state.references and r.goals.list()==[]
            assert "پیش‌نمایش فعال" in r.handle(confirm)
    finally:r.close()


def brute_min(problem):
    tasks=problem["tasks"]; names=list(tasks); n=len(names)
    ix={k:i for i,k in enumerate(names)}
    ds=list(tasks.values())
    bound=sum(ds)
    best=bound
    for starts in product(*(range(bound-d+1) for d in ds)):
        ends=[s+d for s,d in zip(starts,ds)]
        if max(ends)>=best:continue
        if any(ends[ix[a]]>starts[ix[b]] for a,b in problem["dependencies"]):continue
        if any(sum(s<=t<e for s,e in zip(starts,ends))>problem["workers"] for t in range(max(ends))):continue
        best=max(ends)
    return best


def test_generated_declared_tasks_match_independent_integer_time_oracle():
    rng=random.Random(218)
    labels=("بازبینی نقشه","محاسبه هزینه","آماده سازی نتیجه","ارزیابی کیفیت")
    for _ in range(90):
        n=rng.randint(2,4);workers=rng.randint(1,4)
        duration=[rng.randint(1,4) for _ in range(n)]
        pre=[tuple(labels[j] for j in range(i) if rng.randrange(2)) for i in range(n)]
        deadline=rng.randint(1,13)
        shuffled=list(range(n));rng.shuffle(shuffled)
        raw=f"برنامه‌ریزی هدف ارزیابی پروژه با {workers} نفر و مهلت {deadline} دقیقه: "+"؛ ".join(
            f"کار {labels[i]}: {duration[i]} دقیقه "+("بعد از "+"، ".join(pre[i]) if pre[i] else "بدون پیشنیاز") for i in shuffled)
        intent=classify_inspection(raw)
        assert intent.action=="user_plan_preview"
        p=intent.declared_plan
        assert restore(payload(p))==p
        receipt,problem,result=assess(p)
        assert problem["tasks"]==dict(zip(labels[:n],duration))
        assert set(problem["dependencies"])=={(d,labels[i]) for i in range(n) for d in pre[i]}
        expected=brute_min(problem)
        assert result.makespan==expected
        assert result.status==("FEASIBLE" if expected<=deadline else "INFEASIBLE")
        assert receipt["source"]=="user_declared"


@pytest.mark.parametrize("value",[
    {"goal":"هدف","workers":True,"deadline":30,"tasks":[]},
    {"goal":"هدف","workers":1,"deadline":30,"tasks":[{"name":"الف","duration":True,"prerequisites":[]},{"name":"ب","duration":5,"prerequisites":[]}]},
    {"goal":"هدف","workers":1,"deadline":30,"tasks":[{"name":"الف","duration":5,"prerequisites":"بدون پیشنیاز"},{"name":"ب","duration":5,"prerequisites":[]}]},
    {"goal":"هدف","workers":1,"deadline":30,"tasks":[{"name":"الف","duration":5,"prerequisites":[]},{"name":"ب","duration":5,"prerequisites":["الف","الف"]}]},
])
def test_invalid_typed_payloads(value):
    with pytest.raises(ValueError):restore(value)
