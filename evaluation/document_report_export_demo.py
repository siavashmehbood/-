"""Public-runtime plan -> full preview -> typed consent -> verified local file."""
import hashlib
import json
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory
from unittest.mock import patch

from evaluation.priority_selection_demo import PROJECT_A, PROJECT_B
from tests.test_compound_turn_grounding import make_runtime
from runtime.app import IranRuntime
from core.turn_input import TurnInput

PREVIEW = "پیش نمایش گزارش برنامه ۴ در فایل "
CONFIRM = "تایید ذخیره گزارش "
PLAN = "شروع پیگیری برنامه کارها از پرونده ۳ کارهای خواندن سند، تحلیل نیاز، بررسی ریسک، نوشتن خلاصه با ۱ نفر و مهلت ۶۰ دقیقه"


def token(answer):
    m = re.search(r"تایید ذخیره گزارش ([0-9a-f]{32})", answer)
    return m[1] if m else "0" * 32


def fixture(root):
    (root / "reports").mkdir()
    (root / "a.md").write_text(PROJECT_A, encoding="utf-8")
    (root / "b.txt").write_text(PROJECT_B, encoding="utf-8")
    r = make_runtime(root)
    for gid, name in enumerate(("a.md", "b.txt"), 1):
        assert f"هدف {gid}" in r.handle(f"هدف: جستجوی واژه‌های کار در فایل {name}")
        assert "تطابق واژگانی تأییدشده" in r.handle(f"اجرای هدف {gid}")
    assert "پرونده مستند 3" in r.handle("ساخت پرونده مستند از هدف ۱ و ۲")
    assert "برنامه مستند 4" in r.handle(PLAN)
    return r


def opt_in(root, r):
    r.close()
    path = root / "config.json"
    config = json.loads(path.read_text(encoding="utf-8"))
    config["security"]["allow_report_exports"] = True
    path.write_text(json.dumps(config), encoding="utf-8")
    r = IranRuntime(root)
    r.internet_access.disable()
    return r


def report_bytes(root, name):
    p = root / name
    return p.read_bytes() if p.is_file() else None


def run():
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        r = fixture(root)
        turns = []
        def step(q, need, *, path="reports/plan.md", change=False, check=None):
            before = report_bytes(root, path)
            before_goals = r.goals.list()
            with patch.object(r.registry, "run", wraps=r.registry.run) as spy:
                ans = r.handle(q)
            after = report_bytes(root, path)
            calls = [c.args[0] for c in spy.call_args_list if c.args]
            passed = (all(s in ans for s in need) and not calls
                      and before_goals == r.goals.list()
                      and (change or before == after)
                      and (check is None or check(ans, after)))
            turns.append({"input":str(q), "answer":ans, "tool_calls":calls, "unchanged_goals":before_goals==r.goals.list(),
                          "file_sha256":hashlib.sha256(after).hexdigest() if after else None, "passed":passed})
            return ans
        try:
            step(PREVIEW+"reports/plan.md",["پیش‌نمایش گزارش","مجوز مستقل"],check=lambda a,b:b is None and token(a)=="0"*32)
            r = opt_in(root, r)
            step(CONFIRM+"0"*32,["پیش‌نمایش فعال"])
            step(PREVIEW+"../outside.md",["مسیر و دستور را دقیق"])
            step(PREVIEW+"reports/CON.md",["مسیر و دستور را دقیق"])
            step(PREVIEW+"reports/sub/x.md",["مسیر و دستور را دقیق"])
            a = step(PREVIEW+"reports/plan.md",["هیچ فایلی ساخته","0 از 4","تأیید مستقل اجرای کار نیست","SHA-256:"],check=lambda a,b:b is None and token(a)!="0"*32)
            step(CONFIRM+"f"*32,["پیش‌نمایش فعال"])
            step(CONFIRM+token(a),["پیش‌نمایش فعال"])
            a = step(PREVIEW+"reports/plan.md",["0 از 4","برای ذخیره همین نسخه"],check=lambda a,b:b is None)
            # Exactly the preview displayed, not a regenerated unbound answer.
            match = re.search(r"محتوای دقیق فایل \(UTF-8\):\n\n(.*?)\nSHA-256: ([0-9a-f]{64})", a, re.S)
            expected = match[1].encode("utf-8") if match else b""
            digest = match[2] if match else ""
            step(CONFIRM+token(a),["فایل جدید ساخته و با بازخوانی تأیید شد",digest],change=True,
                 check=lambda a,b:b==expected and hashlib.sha256(b or b"").hexdigest()==digest)
            step(CONFIRM+token(a),["پیش‌نمایش فعال"])
            a = step(PREVIEW+"reports/plan.md",["0 از 4"])
            mtime = (root/"reports/plan.md").stat().st_mtime_ns if (root/"reports/plan.md").exists() else None
            step(CONFIRM+token(a),["فایل یکسان از قبل وجود داشت","بدون تغییر"],check=lambda a,b:b==expected and (root/"reports/plan.md").stat().st_mtime_ns==mtime)
            a = step(PREVIEW+"reports/other.md",["0 از 4"],path="reports/other.md")
            step(TurnInput(CONFIRM+token(a),"voice","text"),["هنوز اجرا نشده"],path="reports/other.md",check=lambda a,b:b is None)
            step(CONFIRM+token(a),["پیش‌نمایش فعال"],path="reports/other.md")
            a = step(PREVIEW+"reports/other.md",["0 از 4"],path="reports/other.md")
            step("سلام",["سلام"],path="reports/other.md")
            step(CONFIRM+token(a),["پیش‌نمایش فعال"],path="reports/other.md")
            a = step(PREVIEW+"reports/current.md",["0 از 4"],path="reports/current.md")
            assert "1 از 4" in r.handle("تکمیل کار در برنامه ۴ کار خواندن سند")
            step(CONFIRM+token(a),["پیش‌نمایش فعال"],path="reports/current.md")
            assert "6 دقیقه برآورد کاربر" in r.handle("زمان باقی مانده کار در برنامه ۴ کار تحلیل نیاز ۶ دقیقه")
            a = step(PREVIEW+"reports/current.md",["1 از 4","تحلیل نیاز: 6 دقیقه برآورد کاربر"],path="reports/current.md")
            # Restore approved preview across restart, no source re-read.
            r.close()
            (root/"a.md").write_text(PROJECT_A.replace("20 دقیقه","90 دقیقه"),encoding="utf-8")
            r = IranRuntime(root); r.internet_access.disable()
            step(CONFIRM+token(a),["فایل جدید ساخته و با بازخوانی تأیید شد"],path="reports/current.md",change=True,
                 check=lambda a,b:b is not None and "1 از 4" in b.decode() and "6 دقیقه برآورد کاربر" in b.decode()
                 and "90 دقیقه" not in b.decode() and "فایل‌های منبع فعلی دوباره خوانده نشده‌اند" in b.decode())
            # A different existing report is preserved even after correct consent.
            a = step(PREVIEW+"reports/plan.md",["1 از 4"])
            step(CONFIRM+token(a),["نام فایل از قبل موجود است","بازنویسی نکردم"],check=lambda a,b:b==expected)
            a = step(PREVIEW+"reports/another.md",["1 از 4"],path="reports/another.md")
            step("«"+CONFIRM+token(a)+"»",[],path="reports/another.md",check=lambda a,b:b is None)
            step(CONFIRM+token(a),["پیش‌نمایش فعال"],path="reports/another.md")
        finally:
            r.close()
    return {"base_commit":subprocess.check_output(["git","rev-parse","HEAD"],text=True).strip(),
            "transcript":turns,"passed":all(t["passed"] for t in turns)}

if __name__ == "__main__":
    print(json.dumps(run(),ensure_ascii=False,indent=2))
