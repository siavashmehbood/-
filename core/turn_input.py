"""Immutable transport metadata; one input to the existing CognitiveSystem.

A transcript is text evidence, not an authorization to operate the computer.
The presentation choice never changes the semantic parser or learning gate.
"""
from dataclasses import dataclass


@dataclass(frozen=True)
class TurnInput:
    raw_text: str
    modality: str = "typed"
    reply_mode: str = "text"

    def __post_init__(self):
        if not isinstance(self.raw_text, str):
            raise TypeError("raw_text must be text")
        if self.modality not in {"typed", "voice"}:
            raise ValueError("unsupported input modality")
        if self.reply_mode not in {"text", "audio"}:
            raise ValueError("unsupported reply mode")

    @property
    def text(self):
        return self.raw_text.strip()

    def __str__(self):
        return self.raw_text

    @classmethod
    def coerce(cls, value):
        return value if isinstance(value, cls) else cls(str(value or ""))

    def provenance(self):
        return {"modality":self.modality, "reply_mode":self.reply_mode}

    def observed(self):
        return {**self.provenance(), "raw_text":self.raw_text}
