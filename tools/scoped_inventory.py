"""Bounded metadata-only inventory of one explicit project-relative directory."""
import hashlib
import json
import os
from pathlib import Path
from collections import Counter
import stat

from core.inspection_goal import valid_scope, EXCLUDED

MAX_FILES=5000
MAX_ENTRIES=10000
MAX_DEPTH=12

def _safe_stat(info):
    return not (stat.S_ISLNK(info.st_mode) or getattr(info,"st_file_attributes",0)&getattr(stat,"FILE_ATTRIBUTE_REPARSE_POINT",0x400))

def scan(root, scope):
    root=Path(root).resolve(strict=True)
    if not valid_scope(scope):
        raise ValueError("invalid_scope")
    target=root
    for part in scope.split("/"):
        target=target/part
        info=target.lstat()
        if not _safe_stat(info) or not stat.S_ISDIR(info.st_mode):
            raise PermissionError("unsafe_directory")
        if root not in target.resolve(strict=True).parents:
            raise PermissionError("outside_project")
    rows=[];seen=0
    stack=[(target,0)]
    while stack:
        directory,depth=stack.pop()
        if depth>MAX_DEPTH or not _safe_stat(directory.lstat()) or root not in directory.resolve(strict=True).parents:
            raise PermissionError("unsafe_or_deep_directory")
        with os.scandir(directory) as entries:
            for entry in entries:
                seen+=1
                if seen>MAX_ENTRIES:raise ValueError("inventory_limit")
                # Internal and hidden directories/files are not in the report.
                if entry.name.startswith(".") or entry.name.casefold() in EXCLUDED:continue
                p=Path(entry.path);info=entry.stat(follow_symlinks=False)
                if not _safe_stat(info) or root not in p.resolve(strict=True).parents:
                    raise PermissionError("link_or_outside_project")
                if stat.S_ISDIR(info.st_mode):stack.append((p,depth+1))
                elif stat.S_ISREG(info.st_mode):
                    rows.append({"path":p.relative_to(target).as_posix(),"bytes":info.st_size})
                    if len(rows)>MAX_FILES:raise ValueError("inventory_limit")
    return sorted(rows,key=lambda x:x["path"])

def summarize(rows):
    counts=Counter(Path(x["path"]).suffix.lower() or "[no-extension]" for x in rows)
    return {"files":len(rows),"bytes":sum(x["bytes"] for x in rows),
            "by_extension":dict(sorted(counts.items())),
            "digest":hashlib.sha256(json.dumps(rows,ensure_ascii=False,sort_keys=True).encode()).hexdigest(),
            "largest":sorted(rows,key=lambda x:(-x["bytes"],x["path"]))[:5]}
