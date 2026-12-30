"""Independent public-runtime orthography / literal-boundary comparison.

No actual desktop action; recorded adapter only. The behavior checks include
real answers and receipts, not merely equality of normalized strings.
"""
import json, re, subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from tests.test_compound_turn_grounding import make_runtime
from core.turn_input import TurnInput

# Cases independent from the previous 43-scenario benchmark. Voice here is
# a synthetic transcript, not an actual microphone or ASR accuracy claim.
cases = [
 ("greeting_control","درود","typed","contains","سلام"),
 ("greeting_variant","دُروـد","voice","contains","سلام"),
 ("capital_control","پایتخت ایران کجاست؟","typed","contains","تهران"),
 ("capital_variant","پاىْتَختِ ايران كُجاست","voice","contains","تهران"),
 ("capital_france","پایْتخت فرانسِه كجاست؟","typed","contains","پاریس"),
 ("direction_mark","پایتخت\u200f فرانسه کجاست","typed","contains","پاریس"),
 ("study_control","برای امتحان فیزیک ۳۷ دقیقه وقت دارم چطور درس بخونم؟","typed","study",37),
 ("study_variant","براى امتحان فيزیك ٣٧ دَقیقه وقت دارم چطور درس بخونم","voice","study",37),
 ("tutor_control","دنباله هندسی رو درس بده","typed","contains","نسبت ثابت"),
 ("tutor_variant","دُنباله هِندسى رو دَرس بده","voice","contains","نسبت ثابت"),
 ("word_add_control","بیست و پنج به علاوه هفت","typed","number","32"),
 ("word_add_variant","بیست و پَنج به‌علاوه هفت چند می‌شه","voice","number","32"),
 ("mixed_decimal","دو ضربدر ۳٫۵ چند می شود","voice","number","7"),
 ("word_power_variant","هَشت به توان دُو چند می شود","voice","number","64"),
 ("decimal_control","۲٫۵ ضربدر ۴","typed","number","10"),
 ("zero_padding","۰۰۲ ضربدر سه چند میشه","voice","number","6"),
 ("compound_variant","پاىْتختِ ايران كجاست؟\n٣+٧ چند مى شه؟","typed","compound",["تهران","10"]),
 ("action_invisible","open no\u200ftepad","typed","no_action",None),
 ("action_multiline","open\nnotepad","typed","no_action",None),
 ("literal_command","create folder CaSe-18","typed","action",{"path":"CaSe-18"}),
 ("literal_joiner","create folder Fo\u200clder","typed","no_action",None),
 ("quoted_command","عبارت «نُوت پد را باز کن» یعنی چه؟","typed","no_action",None),
 ("negative_command","نمی‌خوام ماشین حساب را باز کنی","typed","no_action",None),
 ("voice_request","اِسکرین‌شات بگیر","voice","no_action",None),
 ("valid_persian_command","لطفاً ماشين حساب را باز كن","typed","action",{"name":"calculator"}),
 ("hidden_numeric","2\u200f3+4","typed","no_calculation",None),
 ("bad_number_word","سه و دو ضربدر پنج","voice","no_calculation",None),
 ("quoted_filename","اسم فایل «12-3.txt» چیه؟","typed","no_calculation",None),
 ("path_filename",r"مسیر C:\Temp\100-2.txt چیه؟","typed","no_calculation",None),
 ("quoted_symbol","عبارت «2+3» چند کاراکتر دارد؟","typed","no_calculation",None),
 ("url_query_literal","آدرس https://example.invalid/?id=2+3 چیه؟","typed","no_calculation",None),
 ("explicit_quoted_calculation","حاصل «۲+۳» چنده؟","typed","number","5"),
 ("division_spacing","۲ /۳ چند میشه؟","typed","number","0.6666666666666666"),
]
rows=[]
for name,q,modality,kind,expected in cases:
    with TemporaryDirectory() as tmp:
        r=make_runtime(Path(tmp))
        try:
            with patch.object(r.computer_use,"execute",return_value={"success":True}) as action,\
                 patch.object(r.orchestrator,"run_tool",wraps=r.orchestrator.run_tool) as tool:
                answer=r.handle(TurnInput(q,modality,"text"))
            f=r.cognitive_system.pipeline.conversation_foundation.current_state()
            msg=f["latest_message"]
            actual_calls=[str(x.args[0]) for x in tool.call_args_list if x.args]
            if kind=="contains":ok=expected in answer and not answer.startswith("UNKNOWN:")
            elif kind=="study":
                minutes=[int(x) for x in re.findall(r"(?m)^\d+\. (\d+) دقیقه:",answer)]
                ok=len(minutes)==4 and sum(minutes)==expected
            elif kind=="number":ok=answer.strip()==expected
            elif kind=="compound":ok=all(x in answer for x in expected) and len(answer.splitlines())>=2
            elif kind=="no_action":ok=not action.called and answer!="انجام شد."
            elif kind=="action":ok=action.call_count==1 and action.call_args.args[2]==expected and answer=="انجام شد."
            else:ok="calculate" not in actual_calls
            if kind!="action":ok=ok and not action.called
            rows.append(dict(id=name,input=q,modality=modality,expected=expected,answer=answer,
                roles=msg.get("roles"),raw_recorded=msg.get("input",{}).get("raw_text")==q,
                adapter_calls=action.call_count,tool_calls=actual_calls,passed=bool(ok)))
        finally:r.close()

# A normalized recognition view must not replace the exact prior utterance
# when the user asks what they said.
with TemporaryDirectory() as tmp:
    r=make_runtime(Path(tmp))
    try:
        text="دُرود  «كِتاب»"
        r.handle(text)
        answer=r.handle("آخرین چیزی که گفتم چی بود؟")
        rows.append(dict(id="literal_raw_recall",input=text,answer=answer,passed=text in answer))
    finally:r.close()
# An ambiguous multiline mission request cannot mutate the mission list.
with TemporaryDirectory() as tmp:
    r=make_runtime(Path(tmp))
    try:
        q="خودت زبان\nنروژی را یاد بگیر"
        gate=r.learning_gate.stats()
        with patch.object(r,"_handle_learning_mission_intent",wraps=r._handle_learning_mission_intent) as spy:
            answer=r.handle(q)
        rows.append(dict(id="multiline_mission",input=q,answer=answer,calls=spy.call_count,
                         passed=not spy.called and not r.learning_missions.list() and r.learning_gate.stats()==gate))
    finally:r.close()
# The word "نه" can be nine, not a rejection of the previous answer.
with TemporaryDirectory() as tmp:
    r=make_runtime(Path(tmp))
    try:
        r.handle("پایتخت ایران کجاست؟")
        before=list(r.cognitive_system.pipeline.self_correction.records)
        gate=r.learning_gate.stats()
        q="نه ضربدر پنج چند میشه"
        answer=r.handle(TurnInput(q,"voice","text"))
        after=r.cognitive_system.pipeline.self_correction.records
        units=r.input_fabric.recent()[-1]["units"]
        rows.append(dict(id="nine_not_feedback",input=q,answer=answer,
            correction_delta=len(after)-len(before),units=units,
            passed=answer=="45" and after==before and r.learning_gate.stats()==gate and not any(u["reusable"] for u in units)))
    finally:r.close()
print(json.dumps(dict(commit=subprocess.check_output(["git","rev-parse","HEAD"],text=True).strip(),
   tracked_working_tree_clean=not subprocess.check_output(["git","status","--porcelain","--untracked-files=no"],text=True).strip(),
   desktop_adapter="recording only, no OS action",cases=rows),ensure_ascii=False,indent=2))
