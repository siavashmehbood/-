"""Unseen synthetic purchase-planning decisions from historical receipts only."""
import json
import subprocess
from tempfile import TemporaryDirectory
from pathlib import Path
from unittest.mock import patch
from tests.test_compound_turn_grounding import make_runtime
from runtime.app import IranRuntime

def quote(name,item,unit,shipping,stock,days):
    return "\n".join((f"کالای پیشنهاد {name}: {item}",f"قیمت نهایی واحد پیشنهاد {name}: {unit} تومان",
        f"هزینه نهایی ارسال پیشنهاد {name}: {shipping} تومان",f"موجودی پیشنهاد {name}: {stock} عدد",
        f"زمان تحویل پیشنهاد {name}: {days} روز"))+"\n"

def query(gid,names,item,n,budget,days,mode="ترکیبی"):
    return f"انتخاب مستند خرید از پرونده {gid} پیشنهادهای {names} برای کالای {item} تعداد {n} عدد با بودجه {budget} تومان و مهلت {days} روز روش {mode}"

def run():
    turns=[]
    with TemporaryDirectory() as tmp:
        root=Path(tmp)
        # Same item, but cheapest listed unit is not cheapest delivered order.
        original={
          "a.txt":quote("سپهر","دفتر آ۴",40,150,8,2),
          "b.md":quote("باران","دفتر آ۴",55,10,6,1),
          "c.txt":quote("آوا","دفتر آ۴",48,0,4,5),
        }
        for filename,body in original.items():(root/filename).write_text(body,encoding="utf-8")
        r=make_runtime(root);r.internet_access.disable()
        def step(q,need,reads=(),forbid=()):
            with patch.object(r.registry,"run",wraps=r.registry.run) as spy:ans=r.handle(q)
            got=[c.args[0] for c in spy.call_args_list if c.args]
            turns.append({"input":q,"answer":ans,"reads":got,"passed":all(x in ans for x in need)
                          and not any(x in ans for x in forbid) and got==list(reads)})
        try:
            for gid,path in enumerate(original,1):
                step(f"هدف: جستجوی واژه‌های پیشنهاد در فایل {path}",[f"هدف {gid}"])
                step(f"اجرای هدف {gid}",["تطابق واژگانی تأییدشده"],("scoped_text_lines","scoped_text_evidence","scoped_text_evidence"))
            step("ساخت پرونده مستند از هدف ۱ و ۲ و ۳",["پرونده مستند 4"])
            labels="سپهر، باران، آوا";item="دفتر آ۴"
            # 4 items: B=230, A=310, C=192 but late. Explicit delivered-cost choice.
            step(query(4,labels,item,4,400,2),["باران: 4 عدد","کمترین هزینه = 230 تومان","c.txt، سطر 5","هیچ خریدی انجام نشد"])
            # 10 items total: A8+B2=590 (smallest A8, cheapest unit), deadline excludes C.
            step(query(4,labels,item,10,600,2),["سپهر: 8 عدد","باران: 2 عدد","کمترین هزینه = 590 تومان","مانده بودجه = 10 تومان"])
            step(query(4,labels,item,10,580,2),["بودجه کافی نیست","کمبود بودجه = 10 تومان"],forbid=("پیشنهاد شدنی",))
            step(query(4,labels,item,10,800,2,"تک فروشنده"),["کمبود تعداد = 2 عدد","حداکثر قابل تأمین = 8 عدد"],forbid=("کمترین هزینه =",))
            # Relax deadline: C4 + A6 = 582, C4+B6=532; all 10 items.
            q=query(4,labels,item,10,600,5)
            step(q,["باران: 6 عدد","آوا: 4 عدد","کمترین هزینه = 532 تومان"])
            r.close()
            (root/"b.md").write_text(original["b.md"].replace("55 تومان","90 تومان"),encoding="utf-8")
            r=IranRuntime(root);r.internet_access.disable()
            step(q,["باران: 6 عدد","آوا: 4 عدد","کمترین هزینه = 532 تومان"],forbid=("90 تومان",))
            step("هدف: جستجوی واژه‌های پیشنهاد در فایل b.md",["هدف 5"])
            step("اجرای هدف ۵",["تطابق واژگانی تأییدشده"],("scoped_text_lines","scoped_text_evidence","scoped_text_evidence"))
            step("ساخت پرونده مستند از هدف ۱ و ۲ و ۳ و ۵",["پرونده مستند 6"])
            step(query(6,labels,item,10,600,5),["داده قطعی کافی نیست","قیمت نهایی واحد پیشنهاد باران","ناسازگار"],forbid=("کمترین هزینه =",))
            # New historical collection explicitly selects the corrected version instead.
            step("ساخت پرونده مستند از هدف ۱ و ۳ و ۵",["پرونده مستند 7"])
            step(query(7,labels,item,10,800,5),["سپهر: 8 عدد","آوا: 2 عدد","کمترین هزینه = 566 تومان"])
            step(query(7,labels,"دفتر دیگری",10,800,5),["داده قطعی کافی نیست","کالا"],forbid=("کمترین هزینه =",))
        finally:r.close()
    return {"base_commit":subprocess.check_output(["git","rev-parse","HEAD"],text=True).strip(),"transcript":turns,"passed":all(t["passed"] for t in turns)}
if __name__=="__main__":print(json.dumps(run(),ensure_ascii=False,indent=2))
