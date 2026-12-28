"""Versioned, allowlisted user preferences."""
import json

from .storage import atomic_write, directory, read_json


SOURCES = ("Pacman", "AUR", "APT", "Flathub")


def validate(values):
    defaults = dict(language="ru", theme="system", sources=list(SOURCES),
                    scope="", large_text=False, history_limit=100)
    if not isinstance(values, dict) or values.keys() - defaults.keys():
        raise ValueError("Неизвестный параметр в настройках.")
    data = defaults | values
    if (data["language"] not in ("ru", "en") or
            data["theme"] not in ("system", "light", "dark") or
            data["scope"] not in ("", "--user", "--system") or
            type(data["large_text"]) is not bool or
            not isinstance(data["sources"], list) or
            any(s not in SOURCES for s in data["sources"]) or
            len(set(data["sources"])) != len(data["sources"]) or
            type(data["history_limit"]) is not int or
            not 10 <= data["history_limit"] <= 500):
        raise ValueError("Проверь настройки NEBRYX.")
    return data


def settings():
    path = directory(config=True) / "settings.json"
    try:
        data = read_json(path, 65536)
    except FileNotFoundError:
        return validate({})
    if isinstance(data, dict) and data.get("schema") == 1:
        return validate(data["settings"] if "settings" in data else None)
    # Unversioned preferences remain untouched until the next explicit save.
    return validate(data)


def save_settings(values):
    data = {"schema": 1, "settings": validate(values)}
    atomic_write(directory(config=True, create=True) / "settings.json",
                 json.dumps(data, ensure_ascii=False, indent=2) + "\n")
