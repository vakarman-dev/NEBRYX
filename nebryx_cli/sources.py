"""Read-only queries. A failed query must never be treated as an empty result."""
from dataclasses import dataclass
import http.client
import json
import os
import re
import shutil
import subprocess
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode
from urllib.request import urlopen


SOURCES = ("Pacman", "AUR", "Flathub")
SCOPES = ("--user", "--system")
PACKAGE = re.compile(r"[a-zA-Z0-9_+@][a-zA-Z0-9_+.@-]*")
APP_ID = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.-]*")


class Unavailable(Exception):
    pass


def helper() -> str | None:
    return next((cmd for cmd in ("yay", "paru") if shutil.which(cmd)), None)


def require_helper() -> str:
    if os.geteuid() == 0:
        raise Unavailable("Не запускай AUR helper от root.")
    command = helper()
    if not command:
        raise Unavailable("Для установки и обновления AUR нужен yay или paru.")
    return command


@dataclass(frozen=True)
class Match:
    source: str
    name: str
    scope: str = ""

    def install(self):
        if self.source == "Flathub":
            if self.scope not in SCOPES or not APP_ID.fullmatch(self.name):
                raise Unavailable("Некорректный ID или область Flatpak.")
            return ["flatpak", "install", self.scope, "flathub", self.name]
        if not PACKAGE.fullmatch(self.name):
            raise Unavailable("Некорректное имя пакета Pacman/AUR.")
        if self.source == "Pacman":
            return ["sudo", "pacman", "-S", "--needed", self.name]
        if self.source == "AUR":
            return [require_helper(), "-S", "--aur", "--needed", self.name]
        raise Unavailable("Неизвестный источник пакетов.")


def read(*args, timeout=20):
    local = args in (("pacman", "-Qq"), ("pacman", "-Q"))
    try:
        proc = subprocess.run(args, stdin=subprocess.DEVNULL, capture_output=True,
                              text=True, errors="replace", timeout=timeout,
                              env=dict(os.environ, LC_ALL="C") if local else None)
    except FileNotFoundError:
        raise Unavailable(f"Нет утилиты {args[0]}") from None
    except subprocess.TimeoutExpired:
        raise Unavailable(f"{args[0]} не отвечает") from None
    except OSError as exc:
        raise Unavailable(str(exc)) from exc
    # pacman -Slq can exit successfully with warnings about missing databases.
    warning = proc.stderr.strip()
    if local:
        # Pacman 7.1 also warns on -Q. Sync DBs are irrelevant for the local inventory.
        warning = "\n".join(line for line in warning.splitlines() if not re.fullmatch(
            r"warning: database file for '[^']+' does not exist \(use '-Sy' to download\)", line))
    if proc.returncode or warning:
        raise Unavailable(warning or f"{args[0]} завершился с кодом {proc.returncode}")
    return proc.stdout.splitlines()


def pacman_names(installed=False):
    names = set(read("pacman", "-Qq" if installed else "-Slq"))
    if any(not PACKAGE.fullmatch(name) for name in names):
        raise Unavailable("Некорректный ответ Pacman")
    if not installed and not names:
        raise Unavailable("Нет данных в базах Pacman")
    return names


def aur_rpc(term, partial=False, *, descriptions=False):
    """Structured results for both frontends. Accept a batch of exact names."""
    base = "https://aur.archlinux.org/rpc/v5/"
    if partial:
        url = base + "search/" + quote(term, safe="") + ("?by=name-desc" if descriptions else "?by=name")
    else:
        terms = [term] if isinstance(term, str) else term
        url = base + "info?" + urlencode([("arg[]", item.lower()) for item in terms])
    try:
        with urlopen(url, timeout=8) as response:
            payload = response.read(8 * 1024 * 1024 + 1)
            if len(payload) > 8 * 1024 * 1024:
                raise Unavailable("Слишком большой ответ AUR")
            data = json.loads(payload)
        if data.get("error"):
            raise Unavailable(str(data["error"]))
        if not isinstance(data["results"], list):
            raise ValueError
        names = {item["Name"] for item in data["results"]}
        if any(not PACKAGE.fullmatch(name) for name in names):
            raise ValueError
        return data["results"]
    except HTTPError as exc:
        raise Unavailable(f"Ошибка HTTP {exc.code}") from exc
    except (URLError, OSError, http.client.HTTPException) as exc:
        raise Unavailable("Нет ответа от сервера") from exc
    except (KeyError, ValueError, TypeError, AttributeError) as exc:
        raise Unavailable("Некорректный ответ AUR") from exc


def aur_names(term, partial=False):
    return {item["Name"] for item in aur_rpc(term, partial)}


def flathub_scope(requested=""):
    if requested and requested not in SCOPES:
        raise ValueError("Укажи область Flatpak --user или --system.")
    for scope in ((requested,) if requested else SCOPES):
        if "flathub" in read("flatpak", "remotes", scope, "--columns=name"):
            return scope
    raise Unavailable(f"Не настроен Flathub {requested}".rstrip())


def flatpak_apps(scope, remote=False, cached=False):
    args = ["flatpak", "remote-ls" if remote else "list", scope, "--app",
            "--columns=application,name" + ("" if remote else ",origin")]
    if remote:
        if cached:
            args.append("--cached")
        args.append("flathub")
    rows = read(*args, timeout=35)
    if remote and not rows:
        raise Unavailable("Flathub вернул пустой каталог")
    apps = []
    for row in rows:
        fields = row.split("\t")
        if len(fields) != (2 if remote else 3) or not APP_ID.fullmatch(fields[0]):
            raise Unavailable("Некорректный ответ Flatpak")
        apps.append(tuple(fields))
    return apps


def flathub_matches(scope, term, partial):
    apps = flatpak_apps(scope, remote=True)
    key = term.casefold()
    if partial:
        return {app: title for app, title in apps
                if key in app.casefold() or key in title.casefold()}
    ids = {app: title for app, title in apps if app.casefold() == key}
    return ids or {app: title for app, title in apps if title.casefold() == key}


def matches(source, term, partial=False):
    key = term.casefold()
    if source == "Flathub":
        scope = flathub_scope()
        ids = flathub_matches(scope, term, partial)
        return [Match(source, name, scope) for name in sorted(ids)]
    if source not in ("Pacman", "AUR"):
        raise Unavailable("Неизвестный источник пакетов.")
    names = pacman_names() if source == "Pacman" else aur_names(term, partial)
    return [Match(source, name) for name in sorted(names)
            if (key in name.casefold() if partial else key == name.casefold())]


def installed(match):
    if not match.scope:
        return match.name in pacman_names(installed=True)
    for app, _, origin in flatpak_apps(match.scope):
        if app == match.name:
            if origin != "flathub":
                raise Unavailable(f"{app} уже установлен из {origin or 'другого источника'}")
            return True
    return False
