"""Keep bounded operation summaries, never a transcript of terminal input."""
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import uuid

from .config import settings
from .models import OperationResult
from .progress import ANSI
from .sources import Unavailable
from .storage import atomic_write, directory, lock, read_json


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def redact(text):
    text = ANSI.sub("", text)
    text = re.sub(r"(?i)\b(?:https?|ftp)://\S+", "[URL]", text)
    text = re.sub(r"(?im)^.*(?:token|passw|authorization|cookie|secret|api[-_]?key|парол|токен).*$",
                  "[redacted]", text)
    return "".join(c for c in text if c.isprintable() or c == "\n")[-2048:]


def history():
    try:
        entries = read_json(directory() / "history.json", 32 << 20)
    except FileNotFoundError:
        return []
    fields = {"id", "status", "backend", "time", "action", "changes", "log"}
    if not isinstance(entries, list) or any(
            not isinstance(e, dict) or not fields.issubset(e) or
            not all(isinstance(e[k], str) for k in fields) for e in entries):
        raise Unavailable("Повреждён журнал NEBRYX.")
    return entries


def record(plans, result: OperationResult, *, preview=False):
    changes = [f"{c.action} {c.package} {c.old} → {c.new}".rstrip()
               for p in plans for c in p.changes]
    item = dict(id=uuid.uuid4().hex[:12], status="planned" if preview else result.status.value,
                backend=", ".join(dict.fromkeys(p.backend for p in plans)),
                time=result.started, finished=result.finished, exit=result.code,
                action=plans[0].action, changes=redact("\n".join(changes)),
                log=redact(result.log))
    with lock("journal"):
        keep = settings()["history_limit"]
        entries = [item, *history()[:keep - 1]]
        atomic_write(directory(create=True) / "history.json",
                     json.dumps(entries, ensure_ascii=False) + "\n")


def describe(entry):
    return "\n".join(f"{key}  {value}" for key, value in entry.items())


def export_history(path):
    path = Path(path)
    entries = history()
    text = (json.dumps(entries, ensure_ascii=False, indent=2) if path.suffix == ".json"
            else "\n\n".join(map(describe, entries)))
    atomic_write(path, text + "\n")
    return str(path)
