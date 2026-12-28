"""Run the sibling CLI in a normal terminal, preserving native sudo and editor prompts."""
import fcntl
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import threading
import time


_START_TIMEOUT = 15
_TERMINALS = (
    ("gnome-terminal", "--wait", "--"),
    ("konsole", "--nofork", "-e"),
    ("xfce4-terminal", "--disable-server", "-x"),
    ("mate-terminal", "--disable-factory", "-x"),
    ("kitty", "--"),
    ("alacritty", "-e"),
    ("foot", "--"),
    ("x-terminal-emulator", "-e"),
    ("xterm", "-e"),
)


def launch(args: list[str]) -> int:
    """Called outside the Qt thread. A terminal may detach before a command starts."""
    from .cli import parse
    from .sources import Unavailable

    if os.geteuid() == 0:
        raise Unavailable("Запусти NEBRYX от обычного пользователя.")
    action, options = parse(["nebryx", *args])
    if not (action in ("install", "remove", "update", "clean") or
            action == "drivers" and options.command == "install" or
            action == "backup" and options.command == "restore"):
        raise ValueError("Недопустимая операция терминала.")
    for name, *flags in _TERMINALS:
        executable = shutil.which(name)
        if executable:
            break
    else:
        raise Unavailable("Не найден терминал. Установи xterm или выполни команду в терминале.")

    with tempfile.TemporaryDirectory(prefix="nebryx-") as folder:
        # Keep user arguments out of terminal-specific option parsers entirely.
        request = Path(folder).resolve() / "request"
        request.write_text(json.dumps(args), encoding="utf-8")
        with request.with_name("result").open("x+", encoding="ascii") as status:
            command = [executable, *flags, "/usr/bin/python3", "-I", "-B",
                       str(Path(__file__).resolve()), str(request)]
            process = subprocess.Popen(command)
            try:
                deadline = time.monotonic() + _START_TIMEOUT
                while not os.fstat(status.fileno()).st_size and time.monotonic() < deadline:
                    if process.poll() not in (None, 0):
                        break
                    time.sleep(0.1)
                # The worker holds this lock from startup until the CLI exits.
                # Revoke any unclaimed request so a late terminal cannot execute it.
                fcntl.flock(status, fcntl.LOCK_EX)
                request.unlink(missing_ok=True)
                lines = status.read().splitlines()
            finally:
                # The user can keep the terminal open to read the output.
                if process.poll() is None:
                    threading.Thread(target=process.wait, daemon=True).start()
    if not lines:
        raise Unavailable("Терминал не запустил NEBRYX. Проверь графический сеанс.")
    if len(lines) != 2 or lines[0] != "started" or not lines[1].isdigit():
        raise Unavailable("Терминал закрылся без результата. Проверь журнал операций.")
    return int(lines[1])


def _worker(request: Path) -> int:
    """Unprivileged terminal side. Never launch arbitrary commands from a request."""
    if os.geteuid() == 0:
        return 2
    with request.with_name("result").open("r+", encoding="ascii") as status:
        fcntl.flock(status, fcntl.LOCK_EX)
        if status.read(1) or not request.is_file():
            return 1
        args = json.loads(request.read_text(encoding="utf-8"))
        if not isinstance(args, list) or not all(isinstance(s, str) for s in args):
            return 2
        status.write("started\n")
        status.flush()
        command = Path(__file__).resolve().parents[1] / "nebryx"
        try:
            child = subprocess.Popen([str(command), *args])
        except OSError as exc:
            print(exc, file=sys.stderr)
            code = 127
        else:
            while True:
                try:
                    code = child.wait()
                    break
                except KeyboardInterrupt:
                    # The foreground CLI receives Ctrl+C and restores terminal state.
                    continue
            if code < 0:
                code = 128 - code
        status.write(f"{code}\n")
    if sys.stdin.isatty():
        try:
            input(f"\nNEBRYX · exit {code} · Enter ↵ ")
        except (KeyboardInterrupt, EOFError):
            pass
    return code


if __name__ == "__main__":
    raise SystemExit(_worker(Path(sys.argv[1])))
