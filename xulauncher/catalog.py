"""Desktop entries and their X11 window identities."""

import os
from collections import defaultdict
from dataclasses import dataclass

from gi.repository import Gio, Wnck


@dataclass
class DockItem:
    name: str
    desktop_id: str | None
    windows: list


def identity(value):
    return value.casefold().strip().removesuffix(".desktop") if value else ""


class Catalog:
    def __init__(self):
        self.refresh()

    def refresh(self):
        self.installed = {
            app.get_id(): app for app in Gio.AppInfo.get_all()
            if isinstance(app, Gio.DesktopAppInfo) and app.get_id()
        }
        self.apps = {desktop_id: app for desktop_id, app in self.installed.items() if app.should_show()}
        self.aliases = [defaultdict(list) for _ in range(4)]
        for desktop_id, app in self.apps.items():
            short_id = desktop_id.removesuffix(".desktop")
            aliases = (
                app.get_startup_wm_class(),
                short_id,
                short_id.rsplit(".", 1)[-1],
                os.path.basename(app.get_executable() or ""),
            )
            for index, value in zip(self.aliases, aliases):
                if key := identity(value):
                    index[key].append(desktop_id)

    def app(self, desktop_id):
        return self.installed.get(desktop_id)

    def defaults(self):
        browser = Gio.AppInfo.get_default_for_uri_scheme("https")
        browser_id = browser.get_id() if browser else None
        if browser_id == "xfce4-web-browser.desktop":
            browser_id = None
        candidates = [
            ("thunar.desktop", "org.xfce.Thunar.desktop"),
            (browser_id, "firefox.desktop", "firefox_firefox.desktop", "org.mozilla.firefox.desktop",
             "chromium.desktop", "chromium_chromium.desktop", "google-chrome.desktop",
             "com.google.Chrome.desktop", "microsoft-edge.desktop", "com.microsoft.Edge.desktop"),
            ("xfce4-terminal.desktop", "org.xfce.Terminal.desktop"),
            ("org.xfce.mousepad.desktop", "mousepad.desktop"),
        ]
        pins = []
        for options in candidates:
            if desktop_id := next((entry for entry in options if entry in self.installed), None):
                pins.append(desktop_id)
        return list(dict.fromkeys(pins))

    def match(self, window, pinned):
        group = identity(window.get_class_group_name())
        instance = identity(window.get_class_instance_name())
        names = {group, instance} - {""}
        # A generic instance name can be shared by unrelated windows using the same executable.
        match_keys = (names, names, names, {group or instance})
        for index, keys in zip(self.aliases, match_keys):
            candidates = {entry for name in keys for entry in index.get(name, ())}
            if candidates:
                return next((entry for entry in pinned if entry in candidates), min(candidates))
        return None

    def groups(self, windows, pinned, dock_xid):
        items = {}
        for desktop_id in pinned:
            app = self.app(desktop_id)
            items[desktop_id] = DockItem(
                app.get_display_name() if app else desktop_id.removesuffix(".desktop"), desktop_id, []
            )

        for window in windows:
            if (
                window.get_xid() == dock_xid
                or window.is_skip_tasklist()
                or window.get_window_type() not in (Wnck.WindowType.NORMAL, Wnck.WindowType.DIALOG)
            ):
                continue
            desktop_id = self.match(window, pinned)
            window_class = window.get_class_group_name() or window.get_class_instance_name()
            # Unidentified windows still get a tile and can be activated.
            key = desktop_id or ("window", identity(window_class) or window.get_xid())
            if key not in items:
                app = self.app(desktop_id) if desktop_id else None
                name = app.get_display_name() if app else window_class or window.get_name()
                items[key] = DockItem(name, desktop_id, [])
            items[key].windows.append(window)
        return items
