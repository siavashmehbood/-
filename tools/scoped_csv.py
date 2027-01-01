"""Bounded exact CSV data analysis: explicit selected columns, no formula execution."""
import csv
import hashlib
import io
import os
import re
import stat
from pathlib import Path
from collections import defaultdict
from decimal import Decimal,localcontext
from fractions import Fraction

from core.inspection_goal import valid_csv_scope, valid_column
from core.persian_numbers import DIGITS
from tools.scoped_inventory import _safe_stat

MAX_BYTES=1024*1024
MAX_ROWS=10000
MAX_GROUPS=100
NUMBER=re.compile(r"[+-]?[0-9]{1,12}(?:\.[0-9]{1,6})?")
VALUE=re.compile(r"-?[0-9]{1,24}(?:/[1-9][0-9]{0,20})?")

def _read(root,scope):
    if not valid_csv_scope(scope):raise ValueError("invalid_csv_scope")
    root=Path(root).resolve(strict=True);p=root
    for i,part in enumerate(scope.split("/")):
        p=p/part;st=p.lstat()
        if not _safe_stat(st) or root not in p.resolve(strict=True).parents:
            raise PermissionError("link_or_outside_project")
        if i<len(scope.split("/"))-1 and not stat.S_ISDIR(st.st_mode):raise PermissionError("invalid_directory")
    if not stat.S_ISREG(st.st_mode) or st.st_size>MAX_BYTES:raise ValueError("invalid_file_or_limit")
    fd=os.open(p,os.O_RDONLY|getattr(os,"O_BINARY",0)|getattr(os,"O_NOFOLLOW",0))
    with os.fdopen(fd,"rb") as f:
        current=os.fstat(f.fileno())
        if not stat.S_ISREG(current.st_mode) or not os.path.samestat(st,current) or current.st_size>MAX_BYTES:
            raise PermissionError("file_changed")
        raw=f.read(MAX_BYTES+1)
        end=os.fstat(f.fileno())
        if len(raw)>MAX_BYTES or end.st_mtime_ns!=current.st_mtime_ns or end.st_size!=current.st_size:
            raise ValueError("file_changed_or_limit")
    return raw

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
