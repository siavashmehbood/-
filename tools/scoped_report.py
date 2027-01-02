"""Confined, no-clobber report publication (not registered as a generic tool).

The caller owns authorization. This adapter only accepts bounded bytes and a
literal path in an existing reports directory. Directory descriptors on POSIX
and non-delete-shared directory handles on Windows pin the path. A new inode is
written and synced before a no-replace hard link publishes it. A separate open
checks the published bytes; pre-existing different files are never modified.
"""
from contextlib import contextmanager, ExitStack
from dataclasses import dataclass
import hashlib
import os
from pathlib import Path
import secrets
import stat

from core.report_export import valid_report_path
from tools.scoped_inventory import _safe_stat

MAX_BYTES = 64 * 1024


def _identity(info):
    # Fail closed on filesystems without usable file identity.
    if not info.st_ino:
        raise PermissionError("file identity unavailable")
    return (info.st_dev, info.st_ino)


def _regular(info, *, links=1):
    if not _safe_stat(info) or not stat.S_ISREG(info.st_mode) or info.st_nlink != links:
        raise PermissionError("unsafe report file")
    return _identity(info)


def _directory(info):
    if not _safe_stat(info) or not stat.S_ISDIR(info.st_mode):
        raise PermissionError("unsafe report directory")
    return _identity(info)


class _Directory:
    def __init__(self, path, fd, identity, root_identity):
        self.path, self.fd = path, fd
        self.identity = [list(root_identity), list(identity)]

    def _args(self, name):
        return (name, {"dir_fd": self.fd}) if self.fd is not None else (self.path / name, {})

    def lstat(self, name):
        p, opts = self._args(name)
        return os.stat(p, follow_symlinks=False, **opts)

    def open(self, name, flags, mode=0o600):
        p, opts = self._args(name)
        return os.open(p, flags | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0), mode, **opts)

    def link(self, src, dst):
        if self.fd is not None:
            os.link(src, dst, src_dir_fd=self.fd, dst_dir_fd=self.fd, follow_symlinks=False)
        else:
            os.link(self.path / src, self.path / dst)

    def remove_temp(self, name, identity):
        # Never delete a pre-existing user file; only our randomly named inode.
        if _identity(self.lstat(name)) != identity:
            raise PermissionError("temporary report changed")
        p, opts = self._args(name)
        os.unlink(p, **opts)

    def still_bound(self):
        return [list(_directory(self.path.parent.lstat())),
                list(_directory(self.path.lstat()))] == self.identity


@contextmanager
def _windows_directory(path):
    """Pin each ordinary local directory component, excluding reparse points.

    A held handle that does not share DELETE prevents renaming/replacing its
    directory on Windows. Never traverse a UNC path, junction, or symlink.
    """
    import ctypes
    from ctypes import wintypes
    if not path.drive or path.drive.startswith("\\") or not path.is_absolute():
        raise PermissionError("local absolute drive required")
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    drive_type = kernel.GetDriveTypeW
    drive_type.argtypes = (wintypes.LPCWSTR,)
    drive_type.restype = wintypes.UINT
    if drive_type(path.anchor) != 3:  # DRIVE_FIXED; refuse mapped/network drives
        raise PermissionError("fixed local drive required")
    create = kernel.CreateFileW
    create.argtypes = (wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD,
                       wintypes.LPVOID, wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE)
    create.restype = wintypes.HANDLE
    close = kernel.CloseHandle
    close.argtypes = (wintypes.HANDLE,)
    close.restype = wintypes.BOOL
    class FileInfo(ctypes.Structure):
        _fields_ = [("attributes", wintypes.DWORD),
                    ("creation", wintypes.FILETIME), ("access", wintypes.FILETIME), ("write", wintypes.FILETIME),
                    ("volume", wintypes.DWORD), ("size_high", wintypes.DWORD), ("size_low", wintypes.DWORD),
                    ("links", wintypes.DWORD), ("index_high", wintypes.DWORD), ("index_low", wintypes.DWORD)]
    get_info = kernel.GetFileInformationByHandle
    get_info.argtypes = (wintypes.HANDLE, ctypes.POINTER(FileInfo))
    get_info.restype = wintypes.BOOL
    invalid = ctypes.c_void_p(-1).value
    with ExitStack() as stack:
        current = Path(path.anchor)
        ids = []
        for part in ("", *path.parts[1:]):
            if part:
                if part in {".", ".."}:
                    raise PermissionError("ambiguous root")
                current /= part
            # FILE_READ_ATTRIBUTES; SHARE_READ (not WRITE or DELETE);
            # OPEN_EXISTING; BACKUP_SEMANTICS|OPEN_REPARSE_POINT.
            handle = create(str(current), 0x80, 1, None, 3, 0x02200000, None)
            if handle == invalid or handle is None:
                raise ctypes.WinError(ctypes.get_last_error())
            stack.callback(close, handle)
            info = FileInfo()
            if not get_info(handle, ctypes.byref(info)):
                raise ctypes.WinError(ctypes.get_last_error())
            if not info.attributes & 0x10 or info.attributes & 0x400:
                raise PermissionError("unsafe directory handle")
            ids.append(_directory(current.lstat()))
        yield _Directory(path, None, ids[-1], ids[-2])


@contextmanager
def _pinned(root):
    root = Path(root).absolute()
    path = root / "reports"
    if os.name == "nt":
        with _windows_directory(path) as directory:
            yield directory
        return
    if os.name != "posix" or not hasattr(os, "O_NOFOLLOW") or not hasattr(os, "O_DIRECTORY"):
        raise PermissionError("unsupported directory protection")
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    with ExitStack() as stack:
        fd = os.open(path.anchor, flags)
        stack.callback(os.close, fd)
        ids = [_directory(os.fstat(fd))]
        for part in path.parts[1:]:
            if part in {".", ".."}:
                raise PermissionError("ambiguous root")
            fd = os.open(part, flags, dir_fd=fd)
            stack.callback(os.close, fd)
            ids.append(_directory(os.fstat(fd)))
        yield _Directory(path, fd, ids[-1], ids[-2])


def directory_binding(root, scope):
    if not valid_report_path(scope):
        raise ValueError("invalid report path")
    with _pinned(root) as directory:
        if not directory.still_bound():
            raise PermissionError("report directory changed")
        return directory.identity


def _read(directory, filename, *, expected_identity=None):
    # Independent open and readback, length and identity checked before reading.
    before = directory.lstat(filename)
    identity = _regular(before)
    if before.st_size > MAX_BYTES or (expected_identity is not None and identity != expected_identity):
        raise PermissionError("report changed or too large")
    with os.fdopen(directory.open(filename, os.O_RDONLY), "rb") as f:
        mid = os.fstat(f.fileno())
        if _regular(mid) != identity or mid.st_size != before.st_size or mid.st_mtime_ns != before.st_mtime_ns:
            raise PermissionError("report changed")
        data = f.read(MAX_BYTES + 1)
        after = os.fstat(f.fileno())
    bound = directory.lstat(filename)
    if (_regular(after) != identity or _regular(bound) != identity
            or len(data) != before.st_size or len(data) > MAX_BYTES
            or after.st_size != before.st_size or bound.st_size != before.st_size
            or after.st_mtime_ns != before.st_mtime_ns or bound.st_mtime_ns != before.st_mtime_ns
            or not directory.still_bound()):
        raise PermissionError("report changed")
    return data


@dataclass(frozen=True)
class ExportReceipt:
    status: str
    scope: str
    digest: str
    size: int


def publish(root, scope, content, expected_directory):
    """New-file-only publication; exceptions are never success receipts."""
    if not valid_report_path(scope) or type(content) is not bytes or not 1 <= len(content) <= MAX_BYTES:
        raise ValueError("invalid export")
    filename = scope.split("/")[1]
    digest = hashlib.sha256(content).hexdigest()
    with _pinned(root) as directory:
        if directory.identity != expected_directory or not directory.still_bound():
            raise PermissionError("directory binding changed")
        try:
            previous = _read(directory, filename)
        except FileNotFoundError:
            previous = None
        if previous is not None:
            if previous != content:
                raise FileExistsError("different report already exists")
            return ExportReceipt("EXISTING_UNCHANGED", scope, digest, len(content))
        temporary = ".iran-report-" + secrets.token_hex(16) + ".tmp"
        fd = directory.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL)
        identity = None
        try:
            with os.fdopen(fd, "wb") as f:
                identity = _regular(os.fstat(f.fileno()))
                f.write(content)
                f.flush()
                os.fsync(f.fileno())
            if (_regular(directory.lstat(temporary)) != identity
                    or not directory.still_bound()):
                raise PermissionError("temporary report or directory changed")
            # Link creation fails atomically if the destination name exists;
            # no rename/replace, truncation, or write-open of that name.
            directory.link(temporary, filename)
        finally:
            if identity is not None:
                directory.remove_temp(temporary, identity)
        if directory.fd is not None:
            os.fsync(directory.fd)
        if _read(directory, filename, expected_identity=identity) != content:
            raise OSError("independent readback mismatch")
        return ExportReceipt("CREATED_VERIFIED", scope, digest, len(content))


def verify_published(root, scope, content, expected_directory):
    """A fresh directory binding and independent read, not a writer assertion."""
    if not valid_report_path(scope) or type(content) is not bytes or not 1 <= len(content) <= MAX_BYTES:
        raise ValueError("invalid verification scope")
    with _pinned(root) as directory:
        if directory.identity != expected_directory:
            raise PermissionError("directory binding changed")
        return _read(directory, scope.split("/")[1]) == content
