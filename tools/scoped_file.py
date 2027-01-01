"""Bounded read of an explicitly validated project-relative regular file."""
import os
import stat
from pathlib import Path
from tools.scoped_inventory import _safe_stat

def read_scoped_bytes(root,scope,valid_path,max_bytes,*,deny_hardlinks=False):
    if not valid_path(scope):raise ValueError("invalid_file_scope")
    root=Path(root).resolve(strict=True);p=root
    for i,part in enumerate(scope.split("/")):
        p=p/part;st=p.lstat()
        if not _safe_stat(st) or root not in p.resolve(strict=True).parents:
            raise PermissionError("link_or_outside_project")
        if i<len(scope.split("/"))-1 and not stat.S_ISDIR(st.st_mode):raise PermissionError("invalid_directory")
    if not stat.S_ISREG(st.st_mode) or st.st_size>max_bytes:raise ValueError("invalid_file_or_limit")
    if deny_hardlinks and st.st_nlink!=1:raise PermissionError("hardlink")
    fd=os.open(p,os.O_RDONLY|getattr(os,"O_BINARY",0)|getattr(os,"O_NOFOLLOW",0))
    with os.fdopen(fd,"rb") as f:
        current=os.fstat(f.fileno())
        if not stat.S_ISREG(current.st_mode) or not os.path.samestat(st,current) or current.st_size>max_bytes or (deny_hardlinks and current.st_nlink!=1):
            raise PermissionError("file_changed")
        raw=f.read(max_bytes+1)
        end=os.fstat(f.fileno())
        if len(raw)>max_bytes or end.st_mtime_ns!=current.st_mtime_ns or end.st_size!=current.st_size:
            raise ValueError("file_changed_or_limit")
    return raw
