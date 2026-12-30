"""Persistent per-user dock preferences."""

import json
import logging
import os
import tempfile
from pathlib import Path

from .i18n import DEFAULT_LANGUAGE, LANGUAGES, translate


DEFAULT_SHORTCUT = "<Super>space"


class Config:
    def __init__(self):
        root = os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config"
        self.path = Path(root) / "xulauncher" / "config.json"
        defaults = {
            "language": DEFAULT_LANGUAGE,
            "theme": "system",
            "background": "classic",
            "fixed_compact": True,
            "always_on_top": True,
            "compact_on_blur": True,
            "animate_dock": True,
            "reveal_on_edge": True,
            "show_clock": True,
            "icon_size": 40,
            "window_preview": "list",
            "toggle_shortcut": DEFAULT_SHORTCUT,
            "app_shortcuts": {},
        }
        try:
            loaded = json.loads(self.path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            loaded = {}
        except (OSError, ValueError) as error:
            logging.warning(translate("Could not load settings: %s"), error)
            loaded = {}
        if not isinstance(loaded, dict):
            loaded = {}
        self.values = {
            key: loaded[key] if type(loaded.get(key)) is type(default) else default
            for key, default in defaults.items()
        }
        pins = loaded.get("pinned")
        self.values["pinned"] = list(dict.fromkeys(
            entry for entry in pins
            if isinstance(entry, str) and entry.endswith(".desktop") and "/" not in entry
        )) if isinstance(pins, list) else None
        if self.values["language"] not in LANGUAGES:
            self.values["language"] = DEFAULT_LANGUAGE
        if self.values["background"] not in ("classic", "glass", "wide"):
            self.values["background"] = defaults["background"]
        if self.values["theme"] not in ("system", "light", "dark"):
            self.values["theme"] = defaults["theme"]
        if self.values["window_preview"] not in ("list", "thumbnails"):
            self.values["window_preview"] = defaults["window_preview"]
        self.values["icon_size"] = max(28, min(56, self.values["icon_size"]))
        self.values["app_shortcuts"] = {
            entry: shortcut for entry, shortcut in self.values["app_shortcuts"].items()
            if entry.endswith(".desktop") and "/" not in entry and isinstance(shortcut, str)
        }

    def __getitem__(self, key):
        return self.values[key]

    def set_default_pins(self, pins):
        if self.values["pinned"] is None:
            self.values["pinned"] = pins

    def set(self, key, value):
        new_values = {**self.values, key: value}
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd, temporary = tempfile.mkstemp(dir=self.path.parent)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as file:
                json.dump(new_values, file, ensure_ascii=False, indent=2)
                file.write("\n")
            os.replace(temporary, self.path)
        finally:
            Path(temporary).unlink(missing_ok=True)
        self.values = new_values
