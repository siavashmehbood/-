"""Local-first voice adapters. Optional dependencies never break text mode."""
from dataclasses import dataclass
from pathlib import Path
import json, os, subprocess, tempfile, wave

class VoiceUnavailable(RuntimeError): pass

class SpeechToText:
    def listen(self) -> str: raise NotImplementedError
    def transcribe_file(self, path) -> str: raise NotImplementedError

class VoskSpeechToText(SpeechToText):
    def __init__(self, model_path, sample_rate=16000):
        self.model_path=str(model_path); self.sample_rate=int(sample_rate)
        self._model = None
    def _recognizer(self):
        try:
            from vosk import Model, KaldiRecognizer
        except ImportError as exc: raise VoiceUnavailable("vosk optional dependency is not installed") from exc
        if not Path(self.model_path).is_dir(): raise VoiceUnavailable("vosk model not found")
        if self._model is None:
            self._model = Model(self.model_path)
        return KaldiRecognizer(self._model, self.sample_rate)
    @staticmethod
    def _decode_chunks(rec, chunks, cancel_event=None):
        """Retain finalized Vosk segments as well as the final unfinished tail."""
        segments=[]
        def append_result(raw):
            text=str(json.loads(raw).get("text","") or "").strip()
            if text:segments.append(text)
        for data in chunks:
            if cancel_event is not None and cancel_event.is_set():return ""
            if rec.AcceptWaveform(data):
                append_result(rec.Result())
        if cancel_event is not None and cancel_event.is_set():return ""
        append_result(rec.FinalResult())
        return " ".join(segments)

    def transcribe_file(self,path):
        with wave.open(str(path),"rb") as wf:
            if wf.getnchannels()!=1 or wf.getsampwidth()!=2:
                raise ValueError("Vosk WAV input must be mono 16-bit PCM")
            if wf.getframerate()!=self.sample_rate or wf.getcomptype()!="NONE":
                raise ValueError("Vosk WAV sample rate must match the configured PCM rate")
            rec=self._recognizer()
            return self._decode_chunks(rec,iter(lambda:wf.readframes(4000),b""))
    def listen(self, duration=5, cancel_event=None):
        try: import sounddevice as sd
        except ImportError as exc: raise VoiceUnavailable("sounddevice optional dependency is not installed") from exc
        rec=self._recognizer(); chunks=[]
        def callback(indata,frames,time,status): chunks.append(bytes(indata))
        try:
            with sd.RawInputStream(samplerate=self.sample_rate,blocksize=8000,dtype="int16",channels=1,callback=callback):
                import time as _time
                end = _time.monotonic() + max(1, min(15, float(duration)))
                while _time.monotonic() < end:
                    if cancel_event is not None and cancel_event.wait(.05):
                        return ""
                    if cancel_event is None: _time.sleep(.05)
        except Exception as exc: raise VoiceUnavailable(f"microphone unavailable: {type(exc).__name__}") from exc
        return self._decode_chunks(rec,chunks,cancel_event)

class TextToSpeech:
    def speak(self,text): raise NotImplementedError

class WindowsTextToSpeech(TextToSpeech):
    def speak(self,text):
        if os.name!="nt": raise VoiceUnavailable("Windows TTS is available only on Windows")
        safe=str(text).replace("'","''")
        script=("Add-Type -AssemblyName System.Speech; "
                "$s=New-Object System.Speech.Synthesis.SpeechSynthesizer; "
                f"$s.Speak('{safe}')")
        subprocess.run(["powershell","-NoProfile","-NonInteractive","-Command",script],
                       check=True,timeout=60,creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
        return {"spoken":True,"backend":"windows"}

class PiperTextToSpeech(TextToSpeech):
    def __init__(self, executable="piper", model_path=None):
        self.executable=executable; self.model_path=model_path
    def speak(self,text):
        if not self.model_path: raise VoiceUnavailable("Piper model is not configured")
        with tempfile.NamedTemporaryFile(suffix=".wav",delete=False) as out: output=out.name
        try:
            subprocess.run([self.executable,"--model",str(self.model_path),"--output_file",output],
                           input=str(text),text=True,encoding="utf-8",check=True,timeout=60,
                           creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
            with wave.open(output,"rb") as audio:
                if audio.getnframes() <= 0:
                    raise VoiceUnavailable("Piper produced empty audio")
            # Synthesis alone provides no evidence of speaker playback.
            return {"spoken":False,"synthesized":True,"backend":"piper","artifact":output}
        except Exception:
            Path(output).unlink(missing_ok=True)
            raise

@dataclass
class WakeWord:
    phrase: str="ایران"
    enabled: bool=True
    def detect(self,text):
        return bool(self.enabled and self.phrase.strip() and self.phrase.strip().lower() in str(text).lower())

class VoiceAssistant:
    """Voice is transport only: audio -> canonical runtime -> final text -> TTS."""
    def __init__(self,runtime,stt,tts=None,wake_word=None):
        self.runtime=runtime; self.stt=stt; self.tts=tts; self.wake_word=wake_word
    def handle_audio_file(self,path):
        return self.handle_transcript(self.stt.transcribe_file(path))
    def handle_transcript(self,text,*,on_answer=None):
        from core.turn_input import TurnInput
        text=str(text or "")
        if not text.strip():
            return {"accepted":False,"transcript":text,"reason":"no_speech"}
        if self.wake_word and self.wake_word.enabled and not self.wake_word.detect(text):
            return {"accepted":False,"transcript":text}
        answer=self.runtime.handle(TurnInput(text,"voice","audio" if self.tts else "text"))
        if on_answer is not None:on_answer(answer)
        speech=None
        if self.tts:
            try:speech=self.tts.speak(answer)
            except Exception as exc:
                # The cognitive answer was already produced; a speaker failure
                # must not erase it or invite repeating the request.
                speech={"spoken":False,"reason":type(exc).__name__}
        return {"accepted":True,"transcript":text,"answer":answer,"speech":speech}
