"""Public runtime multi-turn reference audit with synthetic owned objects."""
import json,subprocess
from tempfile import TemporaryDirectory
from pathlib import Path
from unittest.mock import patch
from tests.test_compound_turn_grounding import make_runtime
from runtime.app import IranRuntime

# Required and forbidden output fragments per turn; exact final durable values.
SETUP=("رنگ کیف من آبی است","رنگ ساعت من قرمز است","مدل کیف من نورا است","مدل ساعت من آریا است")
def step(q,req=(),ban=()):return (q,req,ban)
CASES=[
 ("two_then_query",[step("رنگ کیفم چیه و رنگ ساعتم چیه؟",("آبی","قرمز")),step("رنگش چیه؟",("کدام",),("قرمز","آبی"))],("آبی","قرمز")),
 ("reverse_order",[step("رنگ ساعتم چیه و رنگ کیفم چیه؟",("آبی","قرمز")),step("رنگش چیه؟",("کدام",),("آبی","قرمز"))],("آبی","قرمز")),
 ("two_then_write",[step("رنگ کیفم چیه و رنگ ساعتم چیه؟"),step("نه رنگش زرد است",("کدام",),("باشه، رنگ ساعت",))],("آبی","قرمز")),
 ("two_then_restart",[step("رنگ کیفم چیه و رنگ ساعتم چیه؟"),step("__restart__"),step("نه رنگش زرد است",("کدام",),())],("آبی","قرمز")),
 ("two_then_explicit",[step("رنگ کیفم چیه و رنگ ساعتم چیه؟"),step("رنگش چیه؟",("کدام",),("آبی","قرمز")),step("نه منظورم کیف بود",("کیف",)),step("رنگش چیه؟",("آبی",),("قرمز",)),step("نه رنگش سبز است",("سبز",))],("سبز","قرمز")),
 ("correct_referent",[step("رنگ کیفم چیه؟",("آبی",)),step("نه، منظورم ساعت بود",("ساعت",)),step("رنگش چیه؟",("قرمز",),("آبی",)),step("نه رنگش زرد است",("زرد",))],("آبی","زرد")),
 ("correct_restart",[step("رنگ کیفم چیه؟"),step("نه منظورم ساعت بود",("ساعت",)),step("__restart__"),step("مدلش چیه؟",("آریا",),("نورا",))],("آبی","قرمز")),
 ("unknown_ref",[step("رنگ کیفم چیه؟"),step("نه منظورم چمدان بود",("کدام",),()),step("نه رنگش زرد است",("کدام",),())],("آبی","قرمز")),
 ("vague_other",[step("رنگ کیفم چیه؟"),step("رنگ اون یکی چیه؟",("کدام",),("آبی","قرمز")),step("نه رنگش زرد است",("کدام",),())],("آبی","قرمز")),
 ("within_compound",[step("رنگ کیفم چیه و رنگ ساعتم چیه و مدلش چیه؟",("آبی","قرمز","کدام"),("آریا","نورا")),step("نه رنگش زرد است",("کدام",),())],("آبی","قرمز")),
 ("missing_attribute",[step("وزن کیفم چیه و رنگ ساعتم چیه؟",("قرمز",)),step("رنگش چیه؟",("کدام",),("آبی","قرمز"))],("آبی","قرمز")),
 ("same_entity",[step("رنگ کیفم چیه و مدلش چیه؟",("آبی","نورا"),("قرمز","آریا")),step("رنگش چیه؟",("آبی",),("قرمز",)),step("نه رنگش سفید است",("سفید",))],("سفید","قرمز")),
 ("explicit_new_topic",[step("رنگ کیفم چیه و رنگ ساعتم چیه؟"),step("مدل کیفم چیه؟",("نورا",)),step("نه رنگش زرد است",("زرد",))],("زرد","قرمز")),
 ("unrelated_question",[step("رنگ کیفم چیه؟"),step("پایتخت فرانسه کجاست؟",("پاریس",)),step("نه رنگش زرد است",("کدام",),())],("آبی","قرمز")),
 ("unrelated_quantity",[step("رنگ کیفم چیه؟"),step("من ۸ مداد دارم و ۳ تا خریدم. چند مداد دارم؟",("11",)),step("نه رنگش زرد است",("کدام",),())],("آبی","قرمز")),
 ("command_expiry",[step("رنگ کیفم چیه و رنگ ساعتم چیه؟"),step("/help"),step("نه رنگش زرد است",("کدام",),())],("آبی","قرمز")),
 ("reported_no_binding",[step("رنگ کیفم چیه؟"),step("دوستم پرسید رنگ ساعتم چیه",("نقل",),("قرمز",)),step("نه رنگش زرد است",("کدام",),())],("آبی","قرمز")),
 ("third_explicit",[step("رنگ کیفم چیه و رنگ ساعتم چیه و مدل کیفم چیه؟",("آبی","قرمز","نورا")),step("نه رنگش زرد است",("کدام",),())],("آبی","قرمز")),
]

def run():
 rows=[]
 for name,turns,expected in CASES:
  with TemporaryDirectory() as tmp:
   root=Path(tmp);r=make_runtime(root);transcript=[]
   try:
    for q in SETUP:r.handle(q)
    gate=r.learning_gate.stats()
    for q,required,forbidden in turns:
     if q=="__restart__":r.close();r=IranRuntime(root);r.internet_access.disable();continue
     before=r.dialogue.state.turns
     with patch.object(r.computer_use,"execute",side_effect=AssertionError("action")) as act,patch.object(r.orchestrator,"run_tool",side_effect=AssertionError("tool")) as tool:
      ans=r.handle(q)
     ok=all(x in ans for x in required) and not any(x in ans for x in forbidden) and not act.called and not tool.called
     # Slash commands need not count as normal turns.
     ok=ok and (q.startswith("/") or r.dialogue.state.turns==before+1)
     transcript.append(dict(input=q,answer=ans,scope=r.dialogue.state.references.get("active_owned_property_entity"),passed=bool(ok)))
    actual=tuple(r.user_model.owned_property("رنگ",x)["object"] for x in ("کیف","ساعت"))
    unchanged=gate==r.learning_gate.stats()
    behavior=actual==expected and all(x["passed"] for x in transcript)
    rows.append(dict(name=name,turns=transcript,expected=expected,actual=actual,unchanged_gate=unchanged,behavior_pass=behavior,passed=behavior and unchanged))
   except Exception as exc:rows.append(dict(name=name,error=repr(exc),passed=False))
   finally:r.close()
 return dict(commit=subprocess.check_output(["git","rev-parse","HEAD"],text=True).strip(),tracked_working_tree_clean=not subprocess.check_output(["git","status","--porcelain","--untracked-files=no"],text=True).strip(),cases=rows)
if __name__=="__main__":print(json.dumps(run(),ensure_ascii=False,indent=2))
