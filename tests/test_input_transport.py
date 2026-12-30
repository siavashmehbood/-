"""Input transport and capability authority through the public runtime."""
import json, sys, threading, time, wave
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import pytest
from core.turn_input import TurnInput
from core.turn_preflight import prepare_turn
from core.voice import VoskSpeechToText, VoiceAssistant
from runtime.app import IranRuntime
from tests.test_compound_turn_grounding import make_runtime

def snapshot(r):return r.cognitive_system.pipeline.conversation_foundation.current_state()

@pytest.mark.parametrize("query",[
    "نوت پد را باز کن","create folder Sample-A7","صدا را کمتر کن","اسکرین شات بگیر",
    "/internet on","/learn approve fixture","/run sample --tool open_application --expected yes",
    "خودت هندسه تحلیلی را یاد بگیر","مأموریت زبان ترکی را متوقف کن",
])
def test_transcript_requires_explicit_typed_side_effect_request(tmp_path,query):
    r=make_runtime(tmp_path)
    try:
        gate=r.learning_gate.stats()
        r.cognitive_system.pipeline.last_language_status="ready"
        with patch.object(r.computer_use,"execute") as execute, \
             patch.object(r,"_handle_command") as cmd, \
             patch.object(r,"_handle_learning_mission_intent") as mission:
            answer=r.handle(TurnInput(query,"voice","audio"))
            assert not execute.called and not cmd.called and not mission.called
        assert "تایپ" in answer and "اجرا نشده" in answer
        assert r.cognitive_system.pipeline.last_language_status=="not_used" and r.cognitive_system.last_trace is None
        f=snapshot(r)
        assert f["latest_message"]["roles"]["route"]=="voice_confirmation"
        assert f["latest_message"]["input"]=={"raw_text":query,"modality":"voice","reply_mode":"audio"}
        assert "requested_action" not in f["slots"]
        assert f["events"][-1]["data"]["verification"]=="NOT_EXECUTED"
        assert r.learning_gate.stats()==gate and not r.learning_missions.list()
    finally:r.close()

def test_explicit_typed_repeat_only_executes_exact_literal(tmp_path):
    r=make_runtime(tmp_path)
    try:
        with patch.object(r.computer_use,"execute",return_value={"success":True}) as spy:
            assert "تایپ" in r.handle(TurnInput("create folder Fixture-A1","voice","audio"))
            r.handle("بله")
            assert not spy.called
            assert r.handle("create folder Fixture-A1")=="انجام شد."
            assert spy.call_count==1 and spy.call_args.args[2]=={"path":"Fixture-A1"}
        assert snapshot(r)["latest_message"]["input"]["modality"]=="typed"
    finally:r.close()

def test_same_core_answer_per_turn_provenance_and_restart(tmp_path):
    r=make_runtime(tmp_path)
    raw="اسم من چیه؟\n۲+۴ چند میشه؟"
    try:
        first=r.handle(raw)
        second=r.handle(TurnInput(raw,"voice","audio"))
        assert first==second and "6" in second
        f=snapshot(r)
        inputs=[e["data"]["input"] for e in f["events"] if e["type"]=="user"]
        assert inputs[-2:]==[{"modality":"typed","reply_mode":"text","raw_text":raw},
                             {"modality":"voice","reply_mode":"audio","raw_text":raw}]
        # InputFabric deduplicates content learning signals, not turn events.
        assert len(r.input_fabric.recent())==1
        assert r.input_fabric.recent()[0]["provenance"]["modality"]=="typed"
        assert "پاریس" in r.handle(TurnInput("  پایتخت فرانسه کجاست؟  ","voice","text"))
        assert snapshot(r)["latest_message"]["input"]["raw_text"]=="  پایتخت فرانسه کجاست؟  "
        assert r.input_fabric.recent()[-1]["provenance"]["modality"]=="voice"
        latest=snapshot(r)["latest_message"]
    finally:r.close()
    r=IranRuntime(tmp_path)
    try:
        assert snapshot(r)["latest_message"]==latest
        assert "5" in r.handle("۲+۳")
        assert snapshot(r)["latest_message"]["input"]["modality"]=="typed"
    finally:r.close()

def test_stale_packet_recomputed_without_losing_transport(tmp_path):
    r=make_runtime(tmp_path)
    try:
        p=r.cognitive_system.pipeline
        request=TurnInput("پایتخت فرانسه کجاست؟","voice","audio")
        packet=prepare_turn(p,request)
        assert not packet.matches(TurnInput(request.raw_text,"typed","text"),r.dialogue.state)
        r.handle("سلام")
        assert not packet.matches(request,r.dialogue.state)
        assert "پاریس" in p.run(request.text,preflight=packet)
        assert snapshot(r)["latest_message"]["input"]==request.observed()
    finally:r.close()

def test_empty_audio_not_dispatched_or_spoken():
    rt=SimpleNamespace(handle=lambda _:pytest.fail("empty transcript dispatched"))
    tts=SimpleNamespace(speak=lambda _:pytest.fail("empty transcript spoken"))
    stt=SimpleNamespace(transcribe_file=lambda _:"  ")
    assert not VoiceAssistant(rt,stt,tts).handle_audio_file("fixture.wav")["accepted"]

def test_voice_output_failure_preserves_answer_and_provenance(tmp_path):
    r=make_runtime(tmp_path)
    shown=[]
    def fail(answer):
        assert shown==[answer]
        raise OSError("fixture speaker failed")
    try:
        assistant=VoiceAssistant(r,None,SimpleNamespace(speak=fail))
        outcome=assistant.handle_transcript("۸+۹",on_answer=shown.append)
        assert outcome["accepted"] and outcome["answer"]=="17"
        assert outcome["speech"]=={"spoken":False,"reason":"OSError"}
        assert snapshot(r)["latest_message"]["input"]["reply_mode"]=="audio"
    finally:r.close()

class FakeRecognizer:
    def __init__(self):self.index=0
    def AcceptWaveform(self,data):
        self.index+=1
        return self.index<=2
    def Result(self):return json.dumps({"text":("اولین بخش","دومین بخش")[self.index-1]})
    def FinalResult(self):return json.dumps({"text":"آخرین بخش"})

def test_vosk_file_preserves_each_result_and_remaining_tail(tmp_path,monkeypatch):
    path=tmp_path/"fixture.wav"
    with wave.open(str(path),"wb") as f:
        f.setnchannels(1);f.setsampwidth(2);f.setframerate(16000);f.writeframes(bytes(20000))
    adapter=VoskSpeechToText(tmp_path)
    monkeypatch.setattr(adapter,"_recognizer",lambda:FakeRecognizer())
    assert adapter.transcribe_file(path)=="اولین بخش دومین بخش آخرین بخش"

def test_vosk_microphone_segments_and_cancel_during_decode(tmp_path,monkeypatch):
    adapter=VoskSpeechToText(tmp_path)
    class Stream:
        def __init__(self,callback,**kwargs):self.callback=callback
        def __enter__(self):
            for _ in range(3):self.callback(b"chunk",1,None,None)
            return self
        def __exit__(self,*args):pass
    monkeypatch.setitem(sys.modules,"sounddevice",SimpleNamespace(RawInputStream=Stream))
    monkeypatch.setattr(adapter,"_recognizer",lambda:FakeRecognizer())
    assert adapter.listen(duration=1)=="اولین بخش دومین بخش آخرین بخش"
    event=threading.Event()
    class CancelRecognizer(FakeRecognizer):
        def AcceptWaveform(self,data):
            result=super().AcceptWaveform(data);event.set();return result
    assert adapter._decode_chunks(CancelRecognizer(),[b"first",b"second"],event)==""

def test_gui_capture_owns_turn_and_preserves_typed_draft(tmp_path,monkeypatch):
    import os
    os.environ.setdefault("QT_QPA_PLATFORM","offscreen")
    from PySide6.QtWidgets import QApplication
    import gui,core.offline_voice
    cfg=json.loads((Path(__file__).parents[1]/"config.json").read_text(encoding="utf-8-sig"))
    cfg["language_engine"]["enabled"]=False
    (tmp_path/"config.json").write_text(json.dumps(cfg),encoding="utf-8")
    entered=threading.Event();release=threading.Event();spoken=[]
    playing=threading.Event();play_release=threading.Event();slow_play=threading.Event()
    def listen():
        entered.set();release.wait(3)
        return {"ok":True,"text":"۵+۶"}
    def cancel():
        release.set();play_release.set()
    def speak(text):
        spoken.append(text)
        if slow_play.is_set():
            playing.set();play_release.wait(3)
        return {"ok":True}
    voice=SimpleNamespace(prepare=lambda:None,cancel=cancel,listen=listen,speak=speak)
    monkeypatch.setattr(gui,"ROOT",tmp_path)
    monkeypatch.setattr(core.offline_voice,"create_offline_voice",lambda _:(voice,""))
    app=QApplication.instance() or QApplication([])
    w=gui.ChatWindow();w.autonomy_timer.stop();w.chatgpt_review_timer.stop()
    def wait_for(predicate):
        end=time.monotonic()+8
        while time.monotonic()<end:
            app.processEvents();time.sleep(.002)
            if predicate():return
        pytest.fail("GUI fixture timed out")
    try:
        draft="پیش نویس تایپی"
        w.input.setPlainText(draft);w.start_voice_input()
        wait_for(entered.is_set)
        assert not w.send.isEnabled()
        w.send_message()
        assert not w.busy
        w.input.setPlainText(draft+" جدید")
        release.set();wait_for(lambda:not w.busy and not w._jobs)
        assert w.last_answer=="11" and spoken==["11"]
        assert w.input.toPlainText()==draft+" جدید" and w.send.isEnabled()
        assert snapshot(w.runtime)["latest_message"]["input"]["modality"]=="voice"
        w.input.setPlainText("۷+۸");w.send_message()
        wait_for(lambda:not w.busy and not w._jobs)
        assert w.last_answer=="15" and spoken==["11"]
        assert snapshot(w.runtime)["latest_message"]["input"]["modality"]=="typed"
        w.voice_read.setChecked(True);w.input.setPlainText("۹+۱");w.send_message()
        wait_for(lambda:not w.busy and not w._jobs)
        assert spoken==["11","10"]
        assert snapshot(w.runtime)["latest_message"]["input"]["reply_mode"]=="audio"
        w.voice_read.setChecked(False)
        slow_play.set();w.play_last_answer();wait_for(playing.is_set)
        assert "voice_speak" in w._jobs
        w.input.setPlainText("۳+۴");w.send_message()
        wait_for(lambda:not w.busy and not w._jobs)
        assert play_release.is_set() and spoken==["11","10","10"] and w.last_answer=="7"
    finally:
        play_release.set()
        release.set();wait_for(lambda:not w.busy and not w._jobs)
        w.close();app.processEvents()
