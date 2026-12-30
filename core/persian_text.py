"""Small shared orthographic view for Persian recognition, not a rewrite engine.

Keep the original TurnInput for display/evidence/authority. Only canonicalize
well-defined Persian letter variants, optional short-vowel marks, elongation,
and ordinary spacing outside protected literals. Never use NFKC, fuzzy
substitution, digit concatenation or invisible-control removal as permission.
"""
import re
import unicodedata

_ARABIC = r"\u0621-\u063a\u0641-\u064a\u066e-\u06d3"
_LETTERS = str.maketrans({"ي":"ی","ى":"ی","ك":"ک"})
# Treat quoted spans, inline/fenced code and path/URL-shaped tokens as data.
# Unclosed quote/backtick openers protect the remaining fragment as well.
_LITERAL = re.compile(
    r'«[^»]*(?:»|$)|“[^”]*(?:”|$)|"(?:\\[\s\S]|[^"\\])*(?:"|$)|'
    r'```[\s\S]*?(?:```|$)|`[^`]*(?:`|$)|'
    r"(?<!\w)'[^'\r\n]*(?:'|$)|"
    r'(?<!\w)https?://[^\s«»“”"`]+|'
    r'(?<!\w)(?:[A-Za-z]:[\\/]|\\\\|/(?=[A-Za-zآ-ی._~]))[^\s«»“”"`؟?!؛،]+',
    re.I,
)
_VOWELS = re.compile(rf"(?<=[{_ARABIC}])[\u064b-\u0652\u0670]+")
_ELONGATION = re.compile(rf"(?<=[{_ARABIC}])\u0640+|\u0640+(?=[{_ARABIC}])")
_DIRECTION = re.compile(rf"(?<=[{_ARABIC}])[\u200e\u200f]+|[\u200e\u200f]+(?=[{_ARABIC}])")


def literal_spans(text):
    """Half-open protected spans in the original view."""
    return tuple((m.start(),m.end()) for m in _LITERAL.finditer(str(text or "")))


def mask_literals(text):
    """Hide literal data from automatic intent/number scans without joining tokens."""
    return _LITERAL.sub(" [literal] ",str(text or ""))


def map_prose(text, transform):
    """Apply lexical transformations only to non-literal spans."""
    raw=str(text or "")
    out=[];start=0
    for literal in _LITERAL.finditer(raw):
        out.extend((transform(raw[start:literal.start()]),literal.group()))
        start=literal.end()
    out.append(transform(raw[start:]))
    return "".join(out)


def normalize_prose(text, *, joiners="preserve", collapse=True, strip_marks=True):
    """Return a recognition view; preserve punctuation, numbers and literals.

    joiners='space' is for token-bound grammars; default keeps the half-space
    used by Persian morphological forms. collapse=False keeps line boundaries.
    Hamza/madda and unrelated combining marks are not vowel marks to erase.
    """
    if joiners not in {"preserve","space"}:
        raise ValueError("unsupported joiner policy")
    raw = str(text or "")
    def fragment(s):
        s = s.translate(_LETTERS)
        if strip_marks:
            s = _VOWELS.sub("",s)
            s = _ELONGATION.sub("",s)
            s = _DIRECTION.sub("",s)
        s = re.sub(r"\u200c+", " " if joiners=="space" else "\u200c",s)
        return re.sub(r"\s+"," ",s) if collapse else s
    return map_prose(raw,fragment).strip()


def ambiguous_action_text(text):
    """Full-turn side effects must not be made valid by hidden syntax."""
    raw=str(text or "").strip()
    return (len(raw.splitlines())>1 or
            any(unicodedata.category(c)=="Cf" and c!="\u200c" for c in raw))

def hidden_numeric_boundary(text):
    """A format mark between digits isn't an operator or decimal separator."""
    return bool(re.search(r"\d[\u200b-\u200f\u202a-\u202e\u2060-\u206f\ufeff]+\d",str(text or "")))
