"""Private NEBRYX state and atomic exports. No profile or PATH changes."""
import fcntl
import json
import os
from contextlib import contextmanager
from pathlib import Path
import stat
import tempfile

from .sources import Unavailable


def directory(config=False, create=False):
    key, default = (("XDG_CONFIG_HOME", ".config") if config else
                    ("XDG_STATE_HOME", ".local/state"))
    base = Path(os.getenv(key, ""))
    path = (base if base.is_absolute() else Path.home() / default) / "nebryx"
    if create:
        path.mkdir(mode=0o700, parents=True, exist_ok=True)
    if path.exists() or path.is_symlink():
        info = path.lstat()
        if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o022:
            raise Unavailable(f"Проверь владельца и права {path}.")
        if create and info.st_mode & 0o077:
            path.chmod(0o700)
    return path


def read_json(path, limit=8 << 20):
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as source:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise ValueError(f"{path} · нужен обычный файл")
        data = source.read(limit + 1)
    if len(data) > limit:
        raise ValueError(f"{path} · слишком большой файл")
    return json.loads(data)


def atomic_write(path, text):
    path = Path(path)
    if path.is_symlink() or (path.exists() and not path.is_file()):
        raise ValueError(f"Недопустимый путь {path}")
    fd, temp = tempfile.mkstemp(prefix=".nebryx-", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as target:
            target.write(text)
            target.flush()
            os.fsync(target.fileno())
        os.replace(temp, path)
    finally:
        Path(temp).unlink(missing_ok=True)


@contextmanager
def lock(name="operation"):
    fd = os.open(directory(create=True) / f"{name}.lock",
                 os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise Unavailable("Другая операция NEBRYX ещё выполняется.") from None
        yield
    finally:
        os.close(fd)
