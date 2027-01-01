"""Bounded local lexical evidence; no semantic truth/learning/action claim."""
import hashlib
import re
from collections import defaultdict
from core.inspection_goal import valid_text_scope,valid_text_query
from core.persian_text import normalize_prose
from core.persian_numbers import DIGITS
from tools.scoped_file import read_scoped_bytes
from tools.scoped_csv import valid_digest

MAX_BYTES=256*1024
MAX_LINES=4000
MAX_LINE=1024
MAX_MATCHES=8
TOKEN=re.compile(r"[^\W_]+", re.UNICODE)

def tokens(text):
    return tuple(TOKEN.findall(normalize_prose(text,joiners="space").casefold().translate(DIGITS)))

def query_terms(query):
    if not valid_text_query(query):raise ValueError("invalid_query")
    result=tuple(dict.fromkeys(tokens(query)))
    if not 1<=len(result)<=6:raise ValueError("invalid_query")
    return result

def _line_ok(line):
    return isinstance(line,str) and len(line)<=MAX_LINE and all(c.isprintable() or c in "\t\u200c" for c in line)

def scan(root,scope,query):
    query_terms(query)
    raw=read_scoped_bytes(root,scope,valid_text_scope,MAX_BYTES,deny_hardlinks=True)
    text=raw.decode("utf-8-sig")
    lines=text.replace("\r\n","\n").split("\n")
    if lines and lines[-1]=="":lines.pop()
    if len(lines)>MAX_LINES or not all(_line_ok(line) for line in lines):raise ValueError("invalid_text_or_limit")
    return {"query":query,"digest":hashlib.sha256(raw).hexdigest(),"lines":lines}

def summarize(observation):
    terms=set(query_terms(observation["query"]))
    selected=[{"line":n,"text":line} for n,line in enumerate(observation["lines"],1) if terms<=set(tokens(line))]
    return {"query":observation["query"],"digest":observation["digest"],"line_count":len(observation["lines"]),
            "match_count":len(selected),"matches":selected[:MAX_MATCHES]}

def independent_evidence(root,scope,query):
    # Fresh read; independently retrieve via postings intersection.
    snap=scan(root,scope,query);postings=defaultdict(set)
    for n,line in enumerate(snap["lines"],1):
        for token in tokens(line):postings[token].add(n)
    matched=sorted(set.intersection(*(postings[t] for t in query_terms(query))))
    return {"query":query,"digest":snap["digest"],"line_count":len(snap["lines"]),"match_count":len(matched),
            "matches":[{"line":n,"text":snap["lines"][n-1]} for n in matched[:MAX_MATCHES]]}

def _query_ok(query):
    try:query_terms(query);return True
    except ValueError:return False

def validate_lines(value):
    return (isinstance(value,dict) and set(value)=={"query","digest","lines"}
            and _query_ok(value["query"]) and valid_digest(value["digest"])
            and isinstance(value["lines"],list) and len(value["lines"])<=MAX_LINES
            and all(_line_ok(line) for line in value["lines"]))

def validate_evidence(value):
    if (not isinstance(value,dict) or set(value)!={"query","digest","line_count","match_count","matches"}
            or not _query_ok(value["query"]) or not valid_digest(value["digest"])
            or type(value["line_count"]) is not int or not 0<=value["line_count"]<=MAX_LINES
            or type(value["match_count"]) is not int or not 0<=value["match_count"]<=value["line_count"]
            or not isinstance(value["matches"],list) or len(value["matches"])!=min(value["match_count"],MAX_MATCHES)):
        return False
    terms=set(query_terms(value["query"]));numbers=[]
    for row in value["matches"]:
        if (not isinstance(row,dict) or set(row)!={"line","text"} or type(row["line"]) is not int
                or not 1<=row["line"]<=value["line_count"] or not _line_ok(row["text"]) or not terms<=set(tokens(row["text"]))):return False
        numbers.append(row["line"])
    return numbers==sorted(set(numbers))
