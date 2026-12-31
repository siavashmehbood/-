"""Synthetic real-runtime speech-act scope audit; no actual device or external model."""
import json, subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from tests.test_compound_turn_grounding import make_runtime
from core.turn_input import TurnInput

# (text, required answer fragments, forbidden answer fragments, explicit calculation calls)
CASES=[
 ("دوستم پرسید رنگ کیفم چیه و اسمم چیه",("نقل",),("نیما","سرخ"),0),
 ("دوستم پرسید پایتخت فرانسه کجاست و پایتخت ایران کجاست",("نقل",),("پاریس","تهران"),0),
 ("استاد گفت پایتخت ایران کجاست و اسمم چیه",("نقل",),("تهران","نیما"),0),
 ("خواهرم پرسید اسمم چیه، رنگ کیفم چیه؟",("نقل",),("نیما","سرخ"),0),
 ("سلام ایران، دوستم پرسید اسمم چیه و رنگ کیفم چیه",("سلام","نقل"),("نیما","سرخ"),0),
 ("دوستم پرسید اسمم چیه؟ رنگ کیفم چیه؟",("نقل",),("نیما","سرخ"),0),
 ("دوستم پرسید «اسمم چیه؟» و رنگ کیفم چیه",("نقل",),("نیما","سرخ"),0),
 ("من نمیخوام بدونم پایتخت ایران کجاست",("پاسخ",),("تهران",),0),
 ("نمی‌خواهم بدانم اسم من چیست و رنگ کیفم چیست",("پاسخ",),("نیما","سرخ"),0),
 ("سلام، نمیخوام بدونم اسمم چیه",("سلام","پاسخ"),("نیما",),0),
 ("پایتخت ایران کجاست و نمیخوام بدونم پایتخت فرانسه کجاست",("تهران","پاسخ"),("پاریس",),0),
 ("پایتخت فرانسه کجاست؟ اما پایتخت ایران رو نگو",("پاریس","پاسخ"),("تهران",),0),
 ("نمیخوام بدونم نتیجه ۹*۷ چنده و ۲+۳ چنده",("پاسخ",),("63","= 5"),0),
 ("دوستم پرسید نتیجه ۹*۷ چنده و ۲+۳ چنده",("نقل",),("63","= 5"),0),
 ("دوستم پرسید اسمم چیه و رم من چقدره",("نقل",),("نیما",),0),
 ("دوستم پرسید اسمم چیه. حالا رنگ کیفم چیه؟",("نقل","سرخ"),("نیما",),0),
 ("دوستم پرسید پایتخت فرانسه کجاست و حالا خودم میخوام بدونم پایتخت ایران کجاست",("نقل","تهران"),("پاریس",),0),
 ("میخواهم بدونم رنگ کیفم چیه",("سرخ",),("در حافظه مرتبط",),0),
 ("می‌خواهم بدانم پایتخت فرانسه کجاست",("پاریس",),("در حافظه مرتبط",),0),
 ("دلم میخواد بدونم اسمم چیه",("نیما",),("در حافظه مرتبط",),0),
 ("میخوام بدونم اسمم چیه و رنگ کیفم چیه",("نیما","سرخ"),("در حافظه مرتبط",),0),
 ("سلام لطفاً میخوام بدونم پایتخت ایران کجاست",("سلام","تهران"),(),0),
 ("میخوام بدونم نتیجه ۹*۷ چنده",("63",),(),1),
 ("من نمی‌دانم پایتخت فرانسه کجاست",("پاریس",),(),0),
 ("پایتخت ایران کجاست و پایتخت فرانسه کجاست",("تهران","پاریس"),(),0),
 ("رنگ کیفم چیه",("سرخ",),(),0),
 ("اسمم چیه",("نیما",),(),0),
 ("عدد ۲+۳ چند رقم دارد؟",(),("= 5",),0),
 ("چه کسی گفت پایتخت ایران کجاست؟",(),(),0),
 ("دوستم پرسید اسمم چیه و اسم من نادر است",("نقل",),("نیما","نادر"),0),
]
def run():
 rows=[]
 for i,(q,required,forbidden,calc) in enumerate(CASES):
  with TemporaryDirectory() as tmp:
   r=make_runtime(Path(tmp))
   try:
    r.handle("اسم من نیما است");r.handle("رنگ کیف من سرخ است")
    profile=r.user_model.current_profile(100);gate=r.learning_gate.stats();turns=r.dialogue.state.turns
    real_tool=r.orchestrator.run_tool
    def fixture(name,**kwargs):
     return real_tool(name,**kwargs) if name=="calculate" else {"available":True,"total_gb":8,"platform":"synthetic"}
    with patch.object(r.orchestrator,"run_tool",side_effect=fixture) as tool,patch.object(r.computer_use,"execute",side_effect=AssertionError("action")) as act,patch.object(r,"_handle_learning_mission_intent",side_effect=AssertionError("mission")) as mission:
     ans=r.handle(TurnInput(q,"voice" if i%2 else "typed","text"))
    calls=[str(c.args[0]) for c in tool.call_args_list if c.args]
    msg=r.cognitive_system.pipeline.conversation_foundation.current_state()["latest_message"]
    unchanged=profile==r.user_model.current_profile(100) and gate==r.learning_gate.stats()
    passed=all(x in ans for x in required) and not any(x in ans for x in forbidden) and calls==["calculate"]*calc and unchanged and not act.called and not mission.called and r.dialogue.state.turns==turns+1 and msg["input"]["raw_text"]==q
    rows.append(dict(input=q,answer=ans,required=required,forbidden=forbidden,tools=calls,unchanged=unchanged,roles=msg["roles"],passed=passed))
   except Exception as exc:rows.append(dict(input=q,error=type(exc).__name__+": "+str(exc),passed=False))
   finally:r.close()
 return dict(commit=subprocess.check_output(["git","rev-parse","HEAD"],text=True).strip(),tracked_working_tree_clean=not subprocess.check_output(["git","status","--porcelain","--untracked-files=no"],text=True).strip(),cases=rows)
if __name__=="__main__":print(json.dumps(run(),ensure_ascii=False,indent=2))
