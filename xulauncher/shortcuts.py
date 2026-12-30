"""Global dock shortcuts and their effective per-application assignments."""

import os
import subprocess

from gi.repository import Gdk, Gtk, Keybinder

from .config import DEFAULT_SHORTCUT
from .i18n import translate


SLOT_KEYS = tuple(f"<Super>{number}" for number in "1234567890")
TOGGLE_FALLBACK = "<Primary><Alt>space"
DOCK = None
SEARCH = "search"
OVERVIEW = "overview"
MINIMIZE = "minimize"
NAVIGATION_KEYS = (Gdk.KEY_Left, Gdk.KEY_Right, Gdk.KEY_Up, Gdk.KEY_Down, Gdk.KEY_Return, Gdk.KEY_KP_Enter)


def normalize(value):
    key, modifiers = Gtk.accelerator_parse(value.strip())
    if modifiers and Gtk.accelerator_valid(key, modifiers):
        return Gtk.accelerator_name(key, modifiers)
    return ""


def label(shortcut):
    key, modifiers = Gtk.accelerator_parse(shortcut)
    return Gtk.accelerator_get_label(key, modifiers) if key else shortcut


def xfce_grabs_super():
    if "xfce" not in os.environ.get("XDG_CURRENT_DESKTOP", "").casefold():
        return False

    def read(path):
        result = subprocess.run(
            ["xfconf-query", "-c", "xfce4-keyboard-shortcuts", "-p", path],
            capture_output=True, text=True, timeout=1,
        )
        return result.stdout.strip() if result.returncode == 0 else ""

    try:
        scope = "custom" if read("/commands/custom/override") == "true" else "default"
        return any(read(f"/commands/{scope}/{key}") for key in ("Super_L", "Super_R"))
    except (OSError, subprocess.TimeoutExpired):
        return False


class Shortcuts:
    def __init__(self, launcher):
        self.launcher = launcher
        self.config = launcher.config
        self.super_grabbed = xfce_grabs_super()
        self.registered = {}
        self.routes = {}
        self.effective = {}
        self.requested = {}
        self.keymap = Gdk.Keymap.get_for_display(Gdk.Display.get_default())
        self.keymap.connect("keys-changed", self.keymap_changed)
        Keybinder.init()
        self.sync()

    def binding_for(self, shortcut):
        key, modifiers = Gtk.accelerator_parse(shortcut)
        if not Gdk.KEY_0 <= key <= Gdk.KEY_9 or modifiers & Gdk.ModifierType.SHIFT_MASK:
            return shortcut

        # Keybinder uses the first XKB group. Look up the unshifted symbol on
        # the same number-row key, such as ecaron on the Czech 2 key.
        found, entries = self.keymap.get_entries_for_keyval(key)
        if found:
            first_group = [entry for entry in entries if entry.group == 0]
            if any(entry.level == 0 for entry in first_group):
                return shortcut
            for entry in first_group:
                if entry.level != 1:
                    continue
                translated, base, _, _, _ = self.keymap.translate_keyboard_state(entry.keycode, 0, 0)
                if translated:
                    return Gtk.accelerator_name(base, modifiers)
        return shortcut

    def keymap_changed(self, _keymap):
        unchanged = {
            shortcut for shortcut, binding in self.registered.items()
            if self.binding_for(shortcut) == binding
        }
        self.cleanup(unchanged)
        self.sync()
        self.launcher.queue_render()

    def uses_reserved_super(self, shortcut):
        _, modifiers = Gtk.accelerator_parse(shortcut)
        return self.super_grabbed and bool(modifiers & Gdk.ModifierType.SUPER_MASK)

    def modifier_state(self):
        pointer = self.launcher.display.get_default_seat().get_pointer()
        *_, state = Gdk.get_default_root_window().get_device_position(pointer)
        return self.keymap.add_virtual_modifiers(state)

    def bind(self, shortcut):
        if not shortcut or self.uses_reserved_super(shortcut):
            return False
        if shortcut not in self.registered:
            binding = self.binding_for(shortcut)
            if binding in self.registered.values():
                return False
            if not Keybinder.bind(binding, lambda _: self.dispatch(shortcut)):
                return False
            self.registered[shortcut] = binding
        return True

    def dispatch(self, shortcut):
        if shortcut in self.routes:
            desktop_id = self.routes[shortcut]
            timestamp = Keybinder.get_current_event_time()
            if not self.launcher.docks:
                return
            dock = self.launcher.target()
            if desktop_id is DOCK:
                dock.toggle(timestamp)
            elif desktop_id == SEARCH:
                dock.open_search(timestamp)
            elif desktop_id == OVERVIEW:
                dock.toggle_overview(timestamp)
            elif desktop_id == MINIMIZE:
                dock.minimize_active()
            elif desktop_id in NAVIGATION_KEYS:
                dock.navigate_dock(desktop_id, timestamp, super_held=True)
            else:
                dock.open_item(desktop_id, timestamp, shortcut=shortcut)

    def cleanup(self, keep):
        for shortcut in self.registered.keys() - keep:
            Keybinder.unbind(self.registered.pop(shortcut))

    def sync(self):
        toggle = normalize(self.config["toggle_shortcut"])
        overrides = self.config["app_shortcuts"]
        # Explicit assignments are tried before the defaults tied to positions.
        assignments = [(DOCK, toggle, TOGGLE_FALLBACK if toggle == DEFAULT_SHORTCUT else "")]
        defaults = []
        for position, desktop_id in enumerate(self.config["pinned"]):
            if desktop_id in overrides:
                assignments.append((desktop_id, normalize(overrides[desktop_id]), ""))
            elif position < len(SLOT_KEYS):
                shortcut = SLOT_KEYS[position]
                defaults.append((desktop_id, shortcut, f"<Control><Alt>{shortcut[-1]}"))

        routes = {}
        self.effective = {}
        self.requested = {}
        search = (SEARCH, "<Super>b", "<Primary><Alt>b")
        overview = (OVERVIEW, "<Super>v", "<Primary><Alt>v")
        minimize = (MINIMIZE, "<Super>m", "<Primary><Alt>m")
        for target, preferred, fallback in [*assignments, search, overview, minimize, *defaults]:
            self.requested[target] = preferred
            for shortcut in (preferred, normalize(fallback) if fallback else ""):
                if shortcut not in routes and self.bind(shortcut):
                    routes[shortcut] = target
                    self.effective[target] = shortcut
                    break
        for key in NAVIGATION_KEYS:
            shortcut = f"<Super>{Gdk.keyval_name(key)}"
            if shortcut not in routes and self.bind(shortcut):
                routes[shortcut] = key
        self.routes = routes
        self.cleanup(routes.keys())

    def change(self, target, value):
        # None restores the positional default. An empty string disables an application shortcut.
        shortcut = normalize(value) if value else ""
        if (value or target is DOCK) and not shortcut:
            return translate("Enter a shortcut with a modifier, such as <Control><Alt>u.")
        if target is DOCK and shortcut == DEFAULT_SHORTCUT:
            if not any(self.can_assign(option, target) for option in (shortcut, TOGGLE_FALLBACK)):
                return translate("The default shortcut and its fallback are unavailable. Enter a different shortcut.")
        elif shortcut:
            if self.uses_reserved_super(shortcut):
                return translate("Xfce uses Super on its own to open the menu. Enter a shortcut without Super.")
            if shortcut in self.routes and self.routes[shortcut] != target:
                return translate("Another dock item already uses this shortcut.")
            if not self.bind(shortcut):
                return translate("Could not register the shortcut. Xfce or another application may already use it.")
        if target is DOCK:
            saved = self.launcher.save("toggle_shortcut", shortcut)
        else:
            overrides = self.config["app_shortcuts"].copy()
            if value is None:
                overrides.pop(target, None)
            else:
                overrides[target] = shortcut
            saved = self.launcher.save("app_shortcuts", overrides)
        if not saved:
            self.cleanup(self.routes.keys())
            return translate("Could not save the shortcut.")
        self.sync()
        self.launcher.queue_render()
        return None

    def can_assign(self, shortcut, target):
        return (shortcut not in self.routes or self.routes[shortcut] == target) and self.bind(shortcut)

    def description(self, target):
        effective = self.effective.get(target)
        requested = self.requested.get(target)
        if effective:
            text = label(effective)
            if requested != effective:
                text = translate("{effective} (fallback for {requested})").format(effective=text, requested=label(requested))
            binding = self.registered[effective]
            if binding != effective:
                key, _ = Gtk.accelerator_parse(binding)
                character = Gdk.keyval_to_unicode(key)
                if character:
                    text = translate("{shortcut} · {key} key without Shift").format(shortcut=text, key=chr(character))
            return text
        return translate("{shortcut} (unavailable)").format(shortcut=label(requested)) if requested else translate("No shortcut")
