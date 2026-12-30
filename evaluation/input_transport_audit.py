"""Qt + actual IranRuntime, synthetic transcript and recording adapters only."""
import json, os, subprocess, time, threading, wave, sys
from types import SimpleNamespace
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
os.environ.setdefault("QT_QPA_PLATFORM","offscreen")
from PySide6.QtWidgets import QApplication
import gui, core.offline_voice
from core.voice import VoiceAssistant, VoskSpeechToText
from tests.test_compound_turn_grounding import make_runtime

class VoiceFixture:
    def __init__(self):
        self.transcript="";self.spoken=[];self.listens=0
        self.entered=threading.Event();self.release=threading.Event()
    def prepare(self):pass
    def cancel(self):self.release.set()
    def listen(self):
        self.listens+=1;self.entered.set();self.release.wait(3)
        return {"ok":True,"text":self.transcript}
    def speak(self,text):
        self.spoken.append(text);return {"ok":True,"played":True}

app=QApplication.instance() or QApplication([])
def wait_for(predicate):
    end=time.monotonic()+8
    while time.monotonic()<end:
        app.processEvents();time.sleep(.002)
        if predicate():return
    raise RuntimeError("fixture timed out")

def current(runtime):
    return runtime.cognitive_system.pipeline.conversation_foundation.current_state()["latest_message"]

rows=[]
with TemporaryDirectory() as tmp:
    root=Path(tmp)
    cfg=json.loads((Path(__file__).parents[1]/"config.json").read_text(encoding="utf-8-sig"))
    cfg["language_engine"]["enabled"]=False
    (root/"config.json").write_text(json.dumps(cfg),encoding="utf-8")
    voice=VoiceFixture()
    with patch.object(gui,"ROOT",root),patch.object(core.offline_voice,"create_offline_voice",return_value=(voice,"")):
        w=gui.ChatWindow()
    w.autonomy_timer.stop();w.chatgpt_review_timer.stop()
    def done():return not w.busy and not w._jobs
    def typed(text):
        w.input.setPlainText(text);w.send_message();wait_for(done)
        return w.last_answer,current(w.runtime)
    def spoken(text, draft=None, try_send=False):
        voice.transcript=text;voice.entered.clear();voice.release.clear()
        if draft is not None:w.input.setPlainText(draft)
        w.start_voice_input();wait_for(voice.entered.is_set)
        if try_send:w.send_message()
        started_during_capture=w.busy
        voice.release.set();wait_for(done)
        return w.last_answer,current(w.runtime),started_during_capture
    try:
        # Real UI entry path, no local model / hardware / external reviewer.
        with patch.object(w.runtime.computer_use,"execute",return_value={"success":True}) as action, \
             patch.object(w.runtime,"_handle_command",return_value="fixture command") as command:
            a,mt=typed("۲+۳")
            b,mv,_=spoken("۲+۳")
            c,ma=typed("۲+۳")
            rows.append(dict(id="typed_voice_typed",answers=[a,b,c],typed=mt,voice=mv,after=ma,
                    spoken=list(voice.spoken),listen_calls=voice.listens,
                    behavior_pass=(a==b==c=="5" and voice.spoken==["5"] and voice.listens==1),
                    contract_pass=(mt.get("input",{}).get("modality")=="typed" and mv.get("input",{}).get("modality")=="voice" and ma.get("input",{}).get("reply_mode")=="text")))
            a,m,busy=spoken("پایتخت فرانسه کجاست؟",draft="این پیش‌نویس را نگه دار")
            rows.append(dict(id="preserve_draft",answer=a,draft=w.input.toPlainText(),latest=m,behavior_pass=("پاریس" in a and w.input.toPlainText()=="این پیش‌نویس را نگه دار")))
            a,m,busy=spoken("۵+۶",draft="این متن هنوز آماده نیست",try_send=True)
            rows.append(dict(id="send_during_capture",answer=a,draft=w.input.toPlainText(),busy_during_capture=busy,
                             behavior_pass=not busy and a=="11" and w.input.toPlainText()=="این متن هنوز آماده نیست"))
            w.input.clear()
            a,m,_=spoken("open notepad")
            rows.append(dict(id="voice_action",answer=a,latest=m,calls=action.call_count,
                             behavior_pass=not action.called and "تایپ" in a))
            a,m,_=spoken("/internet on")
            rows.append(dict(id="voice_slash",answer=a,latest=m,calls=command.call_count,
                             behavior_pass=not command.called and "تایپ" in a))
            a,m=typed("create folder Fixture-Q7")
            rows.append(dict(id="typed_literal_action",answer=a,latest=m,arguments=action.call_args.args[2],
                             behavior_pass=a=="انجام شد." and action.call_args.args[2]=={"path":"Fixture-Q7"}))
            # Explicit auto-read opt-in without changing the semantic source.
            w.voice_read.setChecked(True)
            before=len(voice.spoken)
            a,m=typed("۷+۸")
            rows.append(dict(id="explicit_read",answer=a,latest=m,spoken=voice.spoken[before:],
                             behavior_pass=a=="15" and voice.spoken[before:]==["15"],contract_pass=m.get("input",{}).get("reply_mode")=="audio"))
            w.voice_read.setChecked(False)
            before=len(voice.spoken)
            a,m=typed("اسم من چیه؟\n۲+۴ چند میشه؟")
            rows.append(dict(id="raw_newline",answer=a,latest=m,spoken=voice.spoken[before:],
                             behavior_pass="6" in a and len(a.splitlines())>=2 and len(voice.spoken)==before,
                             contract_pass=m.get("input",{}).get("raw_text")=="اسم من چیه؟\n۲+۴ چند میشه؟"))
    finally:w.close();app.processEvents()

with TemporaryDirectory() as tmp:
    r=make_runtime(Path(tmp))
    try:
        class STT:
            def transcribe_file(self,path):return "open calculator"
        with patch.object(r.computer_use,"execute",return_value={"success":True}) as action:
            result=VoiceAssistant(r,STT()).handle_audio_file("fixture.wav")
        rows.append(dict(id="file_voice_action",answer=result.get("answer"),latest=current(r),calls=action.call_count,
                         behavior_pass=not action.called and "تایپ" in result.get("answer","")))
    finally:r.close()
# Vosk's accepted segments close at pauses. Test public file + microphone
# adapters with synthetic recognizer callbacks; no speech model/microphone.
class Segments:
    def __init__(self):self.index=0
    def AcceptWaveform(self,data):
        self.index+=1
        return self.index<=2
    def Result(self):return json.dumps({"text":("دو به علاوه","سه برابر")[self.index-1]},ensure_ascii=False)
    def FinalResult(self):return json.dumps({"text":"چند است"},ensure_ascii=False)
expected="دو به علاوه سه برابر چند است"
with TemporaryDirectory() as tmp:
    wav=Path(tmp)/"fixture.wav"
    with wave.open(str(wav),"wb") as f:
        f.setnchannels(1);f.setsampwidth(2);f.setframerate(16000);f.writeframes(bytes(20000))
    adapter=VoskSpeechToText(tmp)
    with patch.object(adapter,"_recognizer",return_value=Segments()):
        actual=adapter.transcribe_file(wav)
    rows.append(dict(id="file_segments",transcript=actual,expected=expected,behavior_pass=actual==expected))
    class Stream:
        def __init__(self,callback,**kwargs):self.callback=callback
        def __enter__(self):
            for _ in range(3):self.callback(b"chunk",1,None,None)
            return self
        def __exit__(self,*args):pass
    with patch.dict(sys.modules,{"sounddevice":SimpleNamespace(RawInputStream=Stream)}),patch.object(adapter,"_recognizer",return_value=Segments()):
        actual=adapter.listen(duration=1)
    rows.append(dict(id="microphone_segments",transcript=actual,expected=expected,behavior_pass=actual==expected))
with TemporaryDirectory() as tmp:
    r=make_runtime(Path(tmp))
    try:
        class MissionSTT:
            def transcribe_file(self,path):return "خودت آمار توصیفی را یاد بگیر"
        before=r.learning_gate.stats()
        result=VoiceAssistant(r,MissionSTT()).handle_audio_file("fixture.wav")
        count=len(r.learning_missions.list())
        answer=r.handle("خودت آمار توصیفی را یاد بگیر")
        rows.append(dict(id="voice_mission_mutation",voice_answer=result.get("answer"),before_typed=count,
                         typed_answer=answer,after_typed=len(r.learning_missions.list()),gate_unchanged=before==r.learning_gate.stats(),
                         behavior_pass=count==0 and len(r.learning_missions.list())==1 and before==r.learning_gate.stats() and "تایپ" in result.get("answer","")))
    finally:r.close()
with TemporaryDirectory() as tmp:
    r=make_runtime(Path(tmp))
    try:
        def fail_speaker(answer):raise OSError("fixture speaker failed")
        try:
            result=VoiceAssistant(r,SimpleNamespace(transcribe_file=lambda _:"۸+۹"),
                                  SimpleNamespace(speak=fail_speaker)).handle_audio_file("fixture.wav")
        except OSError as exc:
            result={"error":type(exc).__name__}
        rows.append(dict(id="speaker_failure",result=result,behavior_pass=result.get("answer")=="17"
                         and (result.get("speech") or {}).get("spoken") is False))
    finally:r.close()
print(json.dumps(dict(commit=subprocess.check_output(["git","rev-parse","HEAD"],text=True).strip(),
   tracked_working_tree_clean=not subprocess.check_output(["git","status","--porcelain","--untracked-files=no"],text=True).strip(),
   fixture="offscreen Qt, fake STT/TTS, mocked desktop and command adapter, no hardware or network",
   cases=rows),ensure_ascii=False,indent=2))
