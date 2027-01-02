"""Actual search + CSV + deliberately authorized report => 3/3 criteria."""
import hashlib,json,re,subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from evaluation.verified_task_completion_demo import fixture as plan_fixture
from evaluation.plan_mixed_chain_demo import PREVIEW as MIXED,CONFIRM as CHAIN,token as chain_token
from evaluation.plan_csv_demo import CSV
from evaluation.document_report_export_demo import opt_in,CONFIRM,token,report_bytes
from core.turn_input import TurnInput
from runtime.app import IranRuntime

PREVIEW="پیش نمایش گزارش برنامه ۱ کار نوشتن خلاصه در فایل reports/sales.md؛ معیار تکمیل همین کار: همین گزارش"
SCOPE="reports/sales.md"

def fixture(p,*,complete=True):
    r=plan_fixture(p);(p/"reports").mkdir();(p/"costs.csv").write_text(CSV,encoding="utf-8")
    if complete:
        a=r.handle(MIXED)
        assert "هر دو قدم مجاز با رسید مستقل تکمیل شدند" in r.handle(CHAIN+chain_token(a))
    return r

def run():
    with TemporaryDirectory() as t:
        root=Path(t);turns=[]
        def step(q,need,*,same=True,delta=0,change=False,check=None,scope=SCOPE):
            before=r.goals.list();old=report_bytes(p,scope)
            with patch.object(r.registry,"run",wraps=r.registry.run) as spy:a=r.handle(q)
            after=r.goals.list();new=report_bytes(p,scope)
            turns.append({"input":str(q),"answer":a,"registry_calls":[c.args[0] for c in spy.call_args_list],
                          "parent_unchanged":before[0]==after[0],"file_digest":hashlib.sha256(new).hexdigest() if new else None,
                          "passed":all(x in a for x in need) and not spy.called
                          and len(after)-len(before)==delta and (not same or before[0]==after[0])
                          and (change or old==new) and (check is None or check(a,new))})
            return a
        p=root/"success";p.mkdir();r=fixture(p,complete=False)
        try:
            step(PREVIEW,["ابتدا تکمیل پیشنیازهای همین کار"])
            a=r.handle(MIXED);assert "هر دو قدم مجاز" in r.handle(CHAIN+chain_token(a))
            step(PREVIEW,["مجوز مستقل"],check=lambda a,b:token(a)=="0"*32 and b is None)
            r=opt_in(p,r)
            step(PREVIEW.split("؛")[0],["مسیر و دستور را دقیق"])
            step(PREVIEW.replace("reports/sales.md","../bad.md"),["مسیر و دستور را دقیق"])
            a=step(PREVIEW,["پیش‌نمایش گزارش تکمیل","هیچ فایلی ساخته","تکمیل مستقل معیار صریح: 2 از 3","تطابق: 2 از 3 سطر","جمع 38 | میانگین 19/2","تصویر تاریخی پیش از ثبت تکمیل"],check=lambda a,b:b is None)
            step(TurnInput(CONFIRM+token(a),"voice"),["هنوز اجرا نشده"])
            step(CONFIRM+token(a),["پیش‌نمایش فعال"])
            a=step(PREVIEW,["معیار کامل همین کار"])
            m=re.search(r"محتوای دقیق فایل \(UTF-8\):\n\n(.*?)\nSHA-256: ([0-9a-f]{64})",a,re.S)
            expected=m[1].encode() if m else b""
            digest=m[2] if m else ""
            r.close();r=IranRuntime(p);r.internet_access.disable()
            step(CONFIRM+token(a),["فایل جدید ساخته و با بازخوانی تأیید شد","گزارش تکمیل 4","معیار صریح تکمیل همین کار با رسید مستقل ثبت شد",digest],
                 change=True,same=False,delta=1,check=lambda a,b:b==expected and hashlib.sha256(b or b"").hexdigest()==digest)
            step("وضعیت برنامه ۱",["تکمیل مستقل معیار صریح: 3 از 3","گزارش‌شده توسط کاربر: 0 از 3","گزارش 4 تاریخی"])
            step(CONFIRM+token(a),["پیش‌نمایش فعال"])
            step(PREVIEW,["قبلاً تکمیل شده"])
            step("اجرای هدف ۴",["هدف مشخصی با این شناسه ندارم"])
            if (p/SCOPE).exists():(p/SCOPE).unlink()
            r.close();r=IranRuntime(p);r.internet_access.disable()
            step("وضعیت گزارش تکمیل ۴",["بدون خواندن تازه","معیار تکمیل مستقل فعال است","تازگی یا وجود فعلی فایل بررسی نشده"])
            step("بازگشایی کار تاییدشده در برنامه ۱ کار نوشتن خلاصه",["تکمیل مستقل معیار صریح: 2 از 3"],same=False)
            step("وضعیت گزارش تکمیل ۴",["معیار تاریخی، تکمیل فعال نیست"])
        finally:r.close()
        p=root/"recovery";p.mkdir();r=opt_in(p,fixture(p))
        try:
            a=step(PREVIEW,["پیش‌نمایش گزارش تکمیل"])
            # Simulated failed readback after actual publish; no ledger change.
            with patch("runtime.document_report_export.verify_published",return_value=False):
                step(CONFIRM+token(a),["تکمیل مستقل قابل تأیید نیست"],change=True,check=lambda a,b:b is not None)
            step("وضعیت برنامه ۱",["تکمیل مستقل معیار صریح: 2 از 3"])
            old=report_bytes(p,SCOPE);mt=(p/SCOPE).stat().st_mtime_ns if old else None
            r.close();r=IranRuntime(p);r.internet_access.disable()
            a=step(PREVIEW,["پیش‌نمایش گزارش تکمیل"])
            step(CONFIRM+token(a),["فایل یکسان از قبل وجود داشت","معیار صریح تکمیل همین کار"],same=False,delta=1,
                 check=lambda a,b:old is not None and b==old and (p/SCOPE).stat().st_mtime_ns==mt)
            step("وضعیت برنامه ۱",["تکمیل مستقل معیار صریح: 3 از 3","گزارش‌شده توسط کاربر: 0 از 3"])
        finally:r.close()
    return {"base_commit":subprocess.check_output(["git","rev-parse","HEAD"],text=True).strip(),
            "transcript":turns,"passed":all(x["passed"] for x in turns)}
if __name__=="__main__":print(json.dumps(run(),ensure_ascii=False,indent=2))
