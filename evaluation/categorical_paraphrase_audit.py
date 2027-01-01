"""Public runtime audit: fixed synthetic premise and relation paraphrases."""
import json,subprocess
from tempfile import TemporaryDirectory
from pathlib import Path
from unittest.mock import patch
from tests.test_compound_turn_grounding import make_runtime
from core.turn_input import TurnInput

# Each row specifies supported exact verdict, expected grounded answer, and
# forbidden fragments when ambiguous. No outside tools or learned state.
CASES=[
 ("همهٔ پلنگ‌ها گربه‌سان هستند و هیچ گربه‌سانی خزنده نیست. پازو یک پلنگ است. آیا پازو خزنده است؟","PREMISE_REFUTED","پازو یک خزنده نیست",()),
 ("تمام روباه‌ها سگ‌سان‌اند. هیچ سگ‌سانی گیاه نیست. نیما روباه است. آیا نیما گیاه است؟","PREMISE_REFUTED","نیما یک گیاه نیست",()),
 ("هر ژورا یک شب‌سان است. هیچ شب‌سانی یک باری نیست. تولا ژورا است. آیا تولا باری است؟","PREMISE_REFUTED","تولا یک باری نیست",()),
 ("هر تولا یک ماه‌سان است. هر ماه‌سانی یک نوتا است. پویا تولا است. آیا پویا نوتا است؟","PREMISE_ENTAILED","پویا یک نوتا است",()),
 ("هیچ خورشید‌سانی نوتا نیست. همهٔ ژوراها خورشید‌سان هستند. سارا ژورا است. آیا سارا نوتا است؟","PREMISE_REFUTED","سارا یک نوتا نیست",()),
 ("هر رانا یک گربه‌سان است. هیچ گربه‌سانی خزنده نیست. آیا هر رانا یک خزنده است؟","PREMISE_REFUTED","هر رانا یک خزنده نیست",()),
 ("هر رانا یک گربه‌سان است. هیچ گربه‌سانی خزنده نیست. سار رانا است. سار خزنده است. آیا سار خزنده است؟","PREMISE_CONFLICT","متناقض",()),
 ("هر رانا یک گربه‌سان است. هیچ گربه‌سانی خزنده نیست. سار یک خزنده است. آیا سار یک رانا است؟","PREMISE_REFUTED","سار یک رانا نیست",()),
 ("هر رانا یک گربه‌سان است. هیچ گربه‌سانی خزنده نیست. سار یک گربه‌سان است. آیا سار یک رانا است؟","PREMISE_UNKNOWN","UNKNOWN:",()),
 ("هر نوا یک آب است. هیچ آبی یک رنگ نیست. آوا نوا است. آیا آوا رنگ است؟","PREMISE_UNKNOWN","UNKNOWN:",()),
 ("هر نوا یک چوب است. هیچ چوبی یک رنگ نیست. آوا نوا است. آیا آوا رنگ است؟","PREMISE_UNKNOWN","UNKNOWN:",()),
 ("هر نوا یک خال‌دار است. هیچ خال‌داری یک رنگ نیست. آوا نوا است. آیا آوا رنگ است؟","PREMISE_UNKNOWN","UNKNOWN:",()),
 ("هر نوا یک سگ‌سان است. هیچ سگ‌سانی گیاه نیست. آوا نوا است. سارا سگ‌سانی است. آیا آوا گیاه است؟","PREMISE_UNKNOWN","UNKNOWN:",()),
 ("هر سگ‌سانی یک دسته است. آوا سگ‌سانی است. آیا آوا دسته است؟","PREMISE_ENTAILED","آوا یک دسته است",()),
 ("هیچ پرنده‌ای خزنده نیست. سایه پرنده است. آیا سایه خزنده است؟","PREMISE_REFUTED","سایه یک خزنده نیست",()),
 ("هر شابک یک نوا است. هیچ نوا یک شابک نیست. هر ریتا یک شابک است. نیکا لامک نیست. آیا نیکا ریتا نیست؟","PREMISE_ENTAILED","عضویت ناممکن",()),
 ("هر شابک یک نوا است. هیچ نوا یک شابک نیست. هر ریتا یک شابک است. آیا هر ریتا یک لامک است؟","PREMISE_CONFLICT","متناقض",()),
 ("مرکز سیاسی کشور فرانسه کدام شهر است؟","RELATION","پاریس",()),
 ("مرکز سیاسی ایران کجاست؟","RELATION","تهران",()),
 ("مرکز سیاسی کشور فرانسه چه شهری است؟","RELATION","پاریس",()),
 ("پایتخت کشور لوران کدام شهر است؟","UNKNOWN","UNKNOWN:",("تهران","پاریس")),
 ("مرکز سیاسی کشور لوران کدام شهر است؟","UNKNOWN","UNKNOWN:",("تهران","پاریس")),
 ("دوستم پرسید مرکز سیاسی کشور فرانسه کدام شهر است؟","NO_PROOF","نقل",("پاریس",)),
 ("نمیخوام بدونم مرکز سیاسی ایران کدام شهر است؟","NO_PROOF","پاسخ",("تهران",)),
]

def run():
 rows=[]
 for i,(q,status,fragment,forbidden) in enumerate(CASES):
  with TemporaryDirectory() as tmp:
   r=make_runtime(Path(tmp))
   try:
    facts=r.knowledge.stats()["facts"];profile=r.user_model.current_profile(100);gate=r.learning_gate.stats()
    with patch.object(r.orchestrator,"run_tool",side_effect=AssertionError("tool")) as tool,patch.object(r.computer_use,"execute",side_effect=AssertionError("action")) as act:
     ans=r.handle(TurnInput(q,"typed" if i%2 else "voice","text"))
    trace=r.dialogue.last_trace
    unchanged=facts==r.knowledge.stats()["facts"] and profile==r.user_model.current_profile(100) and gate==r.learning_gate.stats()
    if status=="RELATION":ok="verified_local_seed" in trace.evidence_sources and trace.verification_status=="PASS"
    elif status=="NO_PROOF":ok=not trace.reasoning_status.startswith("PREMISE_") and "verified_local_seed" not in trace.evidence_sources
    elif status=="UNKNOWN":ok=ans.startswith("UNKNOWN:")
    else:ok=trace.reasoning_status==status
    passed=ok and fragment in ans and not any(s in ans for s in forbidden) and unchanged and not tool.called and not act.called
    rows.append(dict(input=q,expected=status,answer=ans,status=trace.reasoning_status,evidence=trace.evidence_sources,unchanged=unchanged,passed=bool(passed)))
   except Exception as exc:rows.append(dict(input=q,error=repr(exc),passed=False))
   finally:r.close()
 return dict(commit=subprocess.check_output(["git","rev-parse","HEAD"],text=True).strip(),tracked_working_tree_clean=not subprocess.check_output(["git","status","--porcelain","--untracked-files=no"],text=True).strip(),cases=rows)
if __name__=="__main__":print(json.dumps(run(),ensure_ascii=False,indent=2))
