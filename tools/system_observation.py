"""Small standard-library, local read-only hardware observations.

Do not infer RAM from architecture or CPU model from CPU count. If the host
API doesn't return a real value, expose unavailability instead.
"""
import os
import platform


def _windows_total_bytes():
    import ctypes
    from ctypes import wintypes
    class MemoryStatus(ctypes.Structure):
        _fields_=[("dwLength",wintypes.DWORD),("dwMemoryLoad",wintypes.DWORD),
                  ("ullTotalPhys",ctypes.c_ulonglong),("ullAvailPhys",ctypes.c_ulonglong),
                  ("ullTotalPageFile",ctypes.c_ulonglong),("ullAvailPageFile",ctypes.c_ulonglong),
                  ("ullTotalVirtual",ctypes.c_ulonglong),("ullAvailVirtual",ctypes.c_ulonglong),
                  ("ullAvailExtendedVirtual",ctypes.c_ulonglong)]
    status=MemoryStatus();status.dwLength=ctypes.sizeof(status)
    if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
        return None
    return int(status.ullTotalPhys)


def observe_system_section(section):
    if section=="ram":
        try:
            if os.name=="nt":total=_windows_total_bytes()
            else:
                pages,size=os.sysconf("SC_PHYS_PAGES"),os.sysconf("SC_PAGE_SIZE")
                total=pages*size if type(pages) is int and type(size) is int and pages>0 and size>0 else None
            if type(total) is not int or total<=0:total=None
        except (OSError,ValueError,AttributeError,TypeError):total=None
        return {"available":total is not None,"total_bytes":total}
    if section=="cpu":
        model=platform.processor().strip() or None
        count=os.cpu_count()
        return {"available":bool(model),"model":model,"logical_cores":count}
    raise ValueError("unsupported system section")
