import errno
import json
import os
from pathlib import Path


def atomic_write_json(path, value, backup=True):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    import uuid
    temp = path.with_name(path.name + '.' + uuid.uuid4().hex + '.tmp')
    if backup and path.exists():
        previous = path.read_bytes()
        try:
            json.loads(previous)
        except (ValueError, UnicodeError):
            pass  # Preserve the last valid backup when recovering a damaged primary.
        else:
            path.with_suffix(path.suffix + '.bak').write_bytes(previous)
    payload = json.dumps(value, ensure_ascii=False, indent=2).encode('utf-8')
    with temp.open('wb') as handle:
        handle.write(payload)
        handle.flush()
        os.fsync(handle.fileno())
    try:
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)
    try:
        directory = os.open(str(path.parent), os.O_RDONLY)
        os.fsync(directory)
        os.close(directory)
    except OSError:
        pass


def load_json_with_backup(path, default):
    path = Path(path)
    for candidate in (path, path.with_suffix(path.suffix + '.bak')):
        if not candidate.exists():
            continue
        try:
            return json.loads(candidate.read_text(encoding='utf-8'))
        except (OSError, ValueError, TypeError):
            continue
    return default


# Short cross-thread/process transactions; never hold a queue lock over network I/O.
from contextlib import contextmanager
import threading
import time
_LOCKS = {}
_LOCKS_GUARD = threading.Lock()
_HELD_LOCKS = threading.local()


def _initialize_lock_file(path):
    """Publish the marker once; contenders never write before acquiring it."""
    path.parent.mkdir(parents=True, exist_ok=True)
    for _ in range(200):
        try:
            with path.open('xb', buffering=0) as marker:
                marker.write(b'0')
                os.fsync(marker.fileno())
            return
        except FileExistsError:
            try:
                if path.stat().st_size >= 1:
                    return
            except FileNotFoundError:
                pass
            # A creator may still be publishing the byte. Do not append to its
            # file: Windows denies writes when another process locks byte zero.
            time.sleep(.005)
    raise TimeoutError('Lock marker was not initialized: ' + str(path))


def _acquire_windows_byte_lock(handle, msvcrt, *, timeout=25.0):
    """Wait for byte zero without the CRT's one-second retry starvation.

    LK_LOCK retries only ten times and can raise EDEADLK with several
    legitimate competing writers. Use nonblocking attempts with a bounded
    short backoff; permission/device errors unrelated to locking still fail.
    No caller enters the transaction unless the OS lock was acquired.
    """
    deadline = time.monotonic() + timeout
    contention = {errno.EACCES, errno.EAGAIN, errno.EDEADLK}
    delay = .01
    while True:
        handle.seek(0)
        try:
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            return
        except OSError as exc:
            if exc.errno not in contention:
                raise
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError("Timed out waiting for Windows persistence lock") from exc
            time.sleep(min(delay, remaining))
            delay = min(delay * 1.5, .05)


@contextmanager
def file_lock(path):
    path = Path(path).resolve()
    with _LOCKS_GUARD:
        lock = _LOCKS.setdefault(str(path), threading.RLock())
    with lock:
        held = getattr(_HELD_LOCKS, 'paths', None)
        if held is None:
            held = _HELD_LOCKS.paths = set()
        key = str(path)
        if key in held:
            # RLock promises same-thread reentry; a second OS handle would
            # deadlock on flock or conflict with our own Windows byte lock.
            yield
            return
        _initialize_lock_file(path)
        with path.open('r+b', buffering=0) as handle:
            handle.seek(0)
            if os.name == 'nt':
                import msvcrt
                _acquire_windows_byte_lock(handle, msvcrt)
            else:
                import fcntl
                fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
            held.add(key)
            try:
                yield
            finally:
                held.remove(key)
                handle.seek(0)
                if os.name == 'nt': msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
                else: fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


@contextmanager
def json_transaction(path, default):
    path = Path(path)
    with file_lock(path.with_suffix(path.suffix + '.lock')):
        value = load_critical_json(path, default)
        before = json.dumps(value, sort_keys=True)
        yield value
        if json.dumps(value, sort_keys=True) != before or not path.exists():
            atomic_write_json(path, value)


class StateCorruptionError(RuntimeError):
    """Existing durable state cannot be read; never silently reset it."""

def load_critical_json(path, default, validator=None):
    path = Path(path)
    present = False
    for candidate in (path, path.with_suffix(path.suffix + '.bak')):
        if not candidate.exists():
            continue
        present = True
        try:
            value = json.loads(candidate.read_text(encoding='utf-8'))
            if not isinstance(value, type(default)) or (validator is not None and not validator(value)):
                continue
            if validator is not None and candidate != path:
                # A syntactically valid but structurally corrupt primary must
                # not overwrite the known-good backup on the next save.
                atomic_write_json(path, value, backup=False)
            return value
        except (OSError, ValueError, UnicodeError):
            continue
    if present:
        raise StateCorruptionError('Unreadable durable state: ' + str(path))
    return default


class RuntimeAlreadyRunning(RuntimeError):
    """Another runtime owns the learned stores in this data directory."""


def acquire_runtime_ownership(path):
    """Hold a nonblocking OS lock until the returned handle is closed.

    The file remains on disk; process termination releases its lock, so stale
    PID files cannot strand a queue. This is separate from short queue locks.
    """
    path = Path(path)
    _initialize_lock_file(path)
    handle = path.open('r+b', buffering=0)
    try:
        handle.seek(0)
        if os.name == 'nt':
            import msvcrt
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError as exc:
        handle.close()
        raise RuntimeAlreadyRunning('Data directory is already owned or cannot be locked: ' + str(path.parent)) from exc
    return handle
