"""Bounded exact CSV data analysis: explicit selected columns, no formula execution."""
import csv
import hashlib
import io
import re
from collections import defaultdict
from decimal import Decimal,localcontext
from fractions import Fraction

from core.inspection_goal import valid_csv_scope, valid_column
from core.persian_numbers import DIGITS

MAX_BYTES=1024*1024
MAX_ROWS=10000
MAX_GROUPS=100
NUMBER=re.compile(r"[+-]?[0-9]{1,12}(?:\.[0-9]{1,6})?")
VALUE=re.compile(r"-?[0-9]{1,24}(?:/[1-9][0-9]{0,20})?")

def _read(root,scope):
    from tools.scoped_file import read_scoped_bytes
    return read_scoped_bytes(root,scope,valid_csv_scope,MAX_BYTES,deny_hardlinks=True)

def scan(root,scope,column,group=""):
    if not valid_column(column) or (group and not valid_column(group)) or column==group:
        raise ValueError("invalid_columns")
    raw=_read(root,scope)
    reader=csv.reader(io.StringIO(raw.decode("utf-8-sig"),newline=""),strict=True)
    header=next(reader,None)
    if not header or len(header)>64 or len(set(header))!=len(header) or column not in header or (group and group not in header):
        raise ValueError("missing_or_duplicate_header")
    c=header.index(column);g=header.index(group) if group else None
    rows=[];groups=set()
    for row in reader:
        if len(row)!=len(header) or len(rows)>=MAX_ROWS or any(len(cell)>4096 for cell in row):
            raise ValueError("invalid_row_or_limit")
        number=row[c].strip().translate(DIGITS).replace("٫",".").replace("−","-")
        if not NUMBER.fullmatch(number):raise ValueError("invalid_number")
        label=row[g].strip() if g is not None else ""
        if g is not None and (not label or len(label)>80 or any(not x.isprintable() for x in label)):
            raise ValueError("invalid_group")
        groups.add(label)
        if len(groups)>MAX_GROUPS:raise ValueError("group_limit")
        rows.append({"value":number,"group":label})
    if not rows:raise ValueError("empty_data")
    return {"column":column,"group":group,"digest":hashlib.sha256(raw).hexdigest(),"rows":rows}

def _metric(values):
    return {"count":len(values),"total":str(sum(values,Fraction())),"min":str(min(values)),
            "max":str(max(values)),"mean":str(sum(values,Fraction())/len(values))}

def summarize(observation):
    groups=defaultdict(list);values=[]
    for row in observation["rows"]:
        v=Fraction(row["value"]);values.append(v);groups[row["group"]].append(v)
    return {"column":observation["column"],"group":observation["group"],"digest":observation["digest"],
            "overall":_metric(values),"groups":{k:_metric(v) for k,v in sorted(groups.items())} if observation["group"] else {}}

def independent_summary(root,scope,column,group=""):
    # Fresh file snapshot and exact independent decimal accumulation.
    observed=scan(root,scope,column,group)
    totals=defaultdict(lambda:[0,Decimal(0),None,None])
    overall=[0,Decimal(0),None,None]
    def add(bucket,v):
        bucket[0]+=1;bucket[1]+=v
        bucket[2]=v if bucket[2] is None else min(bucket[2],v)
        bucket[3]=v if bucket[3] is None else max(bucket[3],v)
    with localcontext() as ctx:
        ctx.prec=40
        for row in observed["rows"]:
            v=Decimal(row["value"]);add(overall,v)
            if group:add(totals[row["group"]],v)
    def finish(b):
        n,total,lo,hi=b
        return {"count":n,"total":str(Fraction(total)),"min":str(Fraction(lo)),"max":str(Fraction(hi)),"mean":str(Fraction(total)/n)}
    return {"column":column,"group":group,"digest":observed["digest"],"overall":finish(overall),
            "groups":{k:finish(v) for k,v in sorted(totals.items())}}

def valid_digest(d):
    return isinstance(d,str) and len(d)==64 and all(c in "0123456789abcdef" for c in d)

def validate_rows(value):
    if not isinstance(value,dict) or set(value)!={"column","group","digest","rows"}:return False
    if (not valid_column(value["column"]) or not isinstance(value["group"],str) or value["column"]==value["group"]
        or (value["group"] and not valid_column(value["group"]))
        or not valid_digest(value["digest"]) or not isinstance(value["rows"],list) or not 1<=len(value["rows"])<=MAX_ROWS):return False
    labels=set()
    for row in value["rows"]:
        if (not isinstance(row,dict) or set(row)!={"value","group"} or not isinstance(row["value"],str)
            or not NUMBER.fullmatch(row["value"]) or not isinstance(row["group"],str)
            or (bool(value["group"])!=bool(row["group"])) or len(row["group"])>80
            or any(not x.isprintable() for x in row["group"])):return False
        labels.add(row["group"])
    return len(labels)<=MAX_GROUPS

def validate_summary(value):
    if not isinstance(value,dict) or set(value)!={"column","group","digest","overall","groups"}:return False
    if (not valid_column(value["column"]) or not isinstance(value["group"],str) or value["column"]==value["group"]
        or (value["group"] and not valid_column(value["group"])) or
        not valid_digest(value["digest"]) or not isinstance(value["groups"],dict) or len(value["groups"])>MAX_GROUPS):return False
    def check(m):
        if (not isinstance(m,dict) or set(m)!={"count","total","min","max","mean"}
            or type(m["count"]) is not int or not 1<=m["count"]<=MAX_ROWS
            or not all(isinstance(m[k],str) and VALUE.fullmatch(m[k]) for k in ("total","min","max","mean"))):return False
        a,b,c,d=(Fraction(m[k]) for k in ("total","min","max","mean"))
        return b<=d<=c and a==d*m["count"]
    o=value["overall"]
    if not check(o):return False
    groups=value["groups"]
    if not value["group"]:return not groups
    if not groups or not all(isinstance(k,str) and 1<=len(k)<=80 and all(x.isprintable() for x in k) and check(v) for k,v in groups.items()):return False
    return (sum(x["count"] for x in groups.values())==o["count"]
            and sum(Fraction(x["total"]) for x in groups.values())==Fraction(o["total"])
            and min(Fraction(x["min"]) for x in groups.values())==Fraction(o["min"])
            and max(Fraction(x["max"]) for x in groups.values())==Fraction(o["max"]))
