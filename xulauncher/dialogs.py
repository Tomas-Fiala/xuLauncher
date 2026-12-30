"""Application picker and dock preferences."""

import calendar
import unicodedata
from datetime import date

from gi.repository import Gdk, GLib, Gtk, Pango

from .config import DEFAULT_SHORTCUT
from .i18n import LANGUAGES, translate, format_clock_date, format_month, weekday_abbreviations
from .shortcuts import DOCK, MINIMIZE, OVERVIEW, SEARCH


class DockDialog(Gtk.Dialog):
    def __init__(self, launcher, title, width, height):
        super().__init__(title=title, transient_for=launcher.window, modal=True, use_header_bar=True)
        self.set_skip_taskbar_hint(True)
        self.set_skip_pager_hint(True)
        self.set_position(Gtk.WindowPosition.CENTER)
        self.set_default_size(width, height)
        self.add_button(translate("Close"), Gtk.ResponseType.CLOSE)
        self.body = self.get_content_area()
        self.body.set_border_width(18)
        self.body.set_spacing(12)


def search_text(text):
    return "".join(char for char in unicodedata.normalize("NFKD", text.casefold())
                   if not unicodedata.combining(char))


class ApplicationList(Gtk.Box):
    def __init__(self, apps, placeholder, on_activate, height=235):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=8, margin=10)
        self.on_activate = on_activate
        self.query = ""
        self.search = Gtk.SearchEntry(placeholder_text=placeholder)
        self.pack_start(self.search, False, False, 0)
        self.listbox = Gtk.ListBox()
        self.listbox.set_activate_on_single_click(True)
        self.listbox.set_filter_func(self.matches)
        self.listbox.set_sort_func(self.compare)
        self.scroll = Gtk.ScrolledWindow()
        self.scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self.scroll.set_min_content_height(height)
        self.scroll.add(self.listbox)
        self.pack_start(self.scroll, True, True, 0)
        for app in apps:
            row = Gtk.ListBoxRow()
            row.desktop_id = app.get_id()
            row.title = search_text(app.get_display_name())
            row.words = search_text(" ".join(filter(None, (
                app.get_display_name(), app.get_generic_name(), app.get_id(),
                app.get_executable(), *(app.get_keywords() or ()),
            ))))
            box = Gtk.Box(spacing=10, margin=6)
            icon = app.get_icon()
            image = (Gtk.Image.new_from_gicon(icon, Gtk.IconSize.MENU) if icon else
                     Gtk.Image.new_from_icon_name("application-x-executable", Gtk.IconSize.MENU))
            image.set_pixel_size(22)
            box.add(image)
            label = Gtk.Label(label=app.get_display_name(), xalign=0, ellipsize=Pango.EllipsizeMode.END)
            box.pack_start(label, True, True, 0)
            row.add(box)
            self.listbox.add(row)
        empty = Gtk.Label(label=translate("No matching applications"), margin=14)
        empty.show()
        self.listbox.set_placeholder(empty)
        self.search.connect("changed", self.search_changed)
        self.search.connect("activate", lambda *_: self.activate_selected())
        self.search.connect("key-press-event", self.on_search_key)
        self.listbox.connect("row-activated", lambda _, row: self.activate(row))

    def matches(self, row):
        return all(word in row.words for word in self.query.split())

    def rank(self, row):
        if row.title == self.query:
            return 0, row.title
        if row.title.startswith(self.query):
            return 1, row.title
        return (2 if self.query in row.title else 3), row.title

    def compare(self, first, second):
        a, b = self.rank(first), self.rank(second)
        return (a > b) - (a < b)

    def candidates(self):
        return sorted((row for row in self.listbox.get_children() if row.get_child_visible()),
                      key=lambda row: row.get_index())

    def search_changed(self, *_):
        self.query = search_text(self.search.get_text()).strip()
        self.listbox.invalidate_filter()
        self.listbox.invalidate_sort()
        rows = self.candidates()
        self.listbox.select_row(rows[0] if rows else None)
        self.scroll.get_vadjustment().set_value(0)

    def on_search_key(self, _widget, event):
        if event.keyval not in (Gdk.KEY_Up, Gdk.KEY_Down):
            return False
        rows = self.candidates()
        selected = self.listbox.get_selected_row()
        if rows:
            step = 1 if event.keyval == Gdk.KEY_Down else -1
            index = rows.index(selected) + step if selected in rows else 0
            row = rows[max(0, min(index, len(rows) - 1))]
            self.listbox.select_row(row)
            area = row.get_allocation()
            self.scroll.get_vadjustment().clamp_page(area.y, area.y + area.height)
        return True

    def activate_selected(self):
        self.activate(self.listbox.get_selected_row())

    def activate(self, row):
        if row is not None and row.get_child_visible():
            self.on_activate(row.desktop_id, Gtk.get_current_event_time())


class DockCalendar(Gtk.Box):
    def __init__(self, today):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=4, margin=8)
        self.selected = today
        header = Gtk.Box(spacing=4)
        self.previous = self.month_button("go-previous-symbolic", translate("Previous Month"), -1)
        self.next = self.month_button("go-next-symbolic", translate("Next Month"), 1)
        self.heading = Gtk.Label(hexpand=True)
        header.add(self.previous)
        header.add(self.heading)
        header.add(self.next)
        self.add(header)

        grid = Gtk.Grid(column_homogeneous=True, row_spacing=2)
        for column, weekday in enumerate(weekday_abbreviations()):
            grid.attach(Gtk.Label(label=weekday), column, 0, 1, 1)
        self.days = []
        for index in range(42):
            button = Gtk.ToggleButton(relief=Gtk.ReliefStyle.NONE)
            button.get_style_context().add_class("calendar-day")
            button.connect("clicked", self.day_clicked)
            button.connect("key-press-event", self.day_key)
            grid.attach(button, index % 7, index // 7 + 1, 1, 1)
            self.days.append(button)
        self.add(grid)
        self.show_date(today)

    def month_button(self, icon, label, step):
        button = Gtk.Button.new_from_icon_name(icon, Gtk.IconSize.BUTTON)
        button.set_tooltip_text(label)
        button.get_accessible().set_name(label)
        button.connect("clicked", lambda *_: self.change_month(step))
        return button

    def change_month(self, step):
        year, month = divmod(self.selected.year * 12 + self.selected.month - 1 + step, 12)
        if date.min.year <= year <= date.max.year:
            day = min(self.selected.day, calendar.monthrange(year, month + 1)[1])
            self.show_date(date(year, month + 1, day))

    def day_clicked(self, button):
        self.show_date(button.date).grab_focus()

    def day_key(self, button, event):
        shifts = {Gdk.KEY_Left: -1, Gdk.KEY_Right: 1, Gdk.KEY_Up: -7, Gdk.KEY_Down: 7}
        if event.keyval in shifts:
            ordinal = button.date.toordinal() + shifts[event.keyval]
            if date.min.toordinal() <= ordinal <= date.max.toordinal():
                self.show_date(date.fromordinal(ordinal)).grab_focus()
            return True
        return False

    def show_date(self, selected):
        self.selected = selected
        self.heading.set_text(format_month(selected))
        self.previous.set_sensitive((selected.year, selected.month) != (date.min.year, 1))
        self.next.set_sensitive((selected.year, selected.month) != (date.max.year, 12))
        first = selected.replace(day=1)
        start = first.toordinal() - first.weekday()
        for index, button in enumerate(self.days):
            ordinal = start + index
            valid = date.min.toordinal() <= ordinal <= date.max.toordinal()
            button.date = date.fromordinal(ordinal) if valid else None
            button.set_sensitive(valid)
            button.set_label(str(button.date.day) if valid else "")
            button.handler_block_by_func(self.day_clicked)
            button.set_active(button.date == selected)
            button.handler_unblock_by_func(self.day_clicked)
            button.set_opacity(1 if valid and button.date.month == selected.month else 0.55)
            button.get_accessible().set_name(format_clock_date(button.date) if valid else "")
        self.selected_button = self.days[selected.toordinal() - start]
        return self.selected_button


class WindowPicker(Gtk.ScrolledWindow):
    def __init__(self, windows, app_name, on_activate, thumbnails, max_height, modifiers, keyboard):
        super().__init__(propagate_natural_height=True, max_content_height=max_height)
        self.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self.set_size_request(288, -1)
        self.modifiers = modifiers
        self.keyboard = keyboard
        self.previous_window = None
        self.pointer_left_at = None
        self.on_activate = on_activate
        self.preview_id = 0
        self.listbox = Gtk.ListBox(activate_on_single_click=True, margin=6)
        self.listbox.set_focus_vadjustment(self.get_vadjustment())
        self.listbox.connect("row-activated", self.activate)
        self.add(self.listbox)
        previews = []
        for window in windows:
            row = Gtk.ListBoxRow()
            row.window = window
            title = window.get_name() or app_name
            label = Gtk.Label(label=title, xalign=0, ellipsize=Pango.EllipsizeMode.END, max_width_chars=32)
            box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL if thumbnails else Gtk.Orientation.HORIZONTAL,
                          spacing=8, margin=7)
            image = Gtk.Image.new_from_pixbuf(window.get_icon())
            if thumbnails:
                image.set_size_request(224, 126)
                previews.append((row, image))
            box.pack_start(image, False, False, 0)
            box.pack_start(label, True, True, 0)
            row.add(box)
            row.set_tooltip_text(title)
            self.listbox.add(row)

        if previews:
            pending = iter(previews)

            def preview_next():
                for row, image in pending:
                    if row.get_parent() is self.listbox:
                        if preview := thumbnails.get(row.window):
                            image.set_from_pixbuf(preview)
                        return GLib.SOURCE_CONTINUE
                self.preview_id = 0
                return GLib.SOURCE_REMOVE

            self.preview_id = GLib.idle_add(preview_next)
            self.connect("destroy", self.stop_previews)

    def stop_previews(self, *_):
        if self.preview_id:
            GLib.source_remove(self.preview_id)
            self.preview_id = 0

    def select_next(self):
        rows = self.listbox.get_children()
        if rows:
            selected = self.listbox.get_selected_row()
            index = selected.get_index() + 1 if selected else 0
            self.select_row(index % len(rows))

    def select_row(self, index):
        if index < 0:
            return False
        row = self.listbox.get_row_at_index(index)
        if row is None:
            return False
        self.listbox.select_row(row)
        row.grab_focus()
        return True

    def remove_window(self, window):
        for row in self.listbox.get_children():
            if row.window == window:
                selected = row.is_selected()
                row.destroy()
                if selected and self.keyboard:
                    self.select_next()
                break
        return bool(self.listbox.get_children())

    def activate(self, _listbox, row):
        self.on_activate(row.window, Gtk.get_current_event_time())


class AppPicker(DockDialog):
    def __init__(self, launcher):
        super().__init__(launcher, translate("Pin Application"), 410, 450)
        self.launcher = launcher
        self.add_button(translate("Pin"), Gtk.ResponseType.APPLY)
        self.set_response_sensitive(Gtk.ResponseType.APPLY, False)
        apps = (app for desktop_id, app in launcher.catalog.apps.items()
                if desktop_id not in launcher.config["pinned"])
        self.applications = ApplicationList(apps, translate("Search applications"), self.pin_app)
        self.body.pack_start(self.applications, True, True, 0)
        self.applications.listbox.set_activate_on_single_click(False)
        self.applications.listbox.connect("row-selected", self.row_selected)
        self.applications.search.grab_focus()

    def do_response(self, response):
        if response == Gtk.ResponseType.APPLY:
            self.applications.activate_selected()
        else:
            self.destroy()

    def row_selected(self, _listbox, row):
        self.set_response_sensitive(Gtk.ResponseType.APPLY, row is not None)

    def pin_app(self, desktop_id, _timestamp):
        self.launcher.pin(desktop_id)
        self.destroy()


class Preferences(DockDialog):
    def __init__(self, launcher):
        super().__init__(launcher, translate("xuLauncher Settings"), 540, -1)
        self.launcher = launcher
        self.grid = Gtk.Grid(column_spacing=15, row_spacing=12)
        notebook = Gtk.Notebook()
        self.body.pack_start(notebook, True, True, 0)
        self.grid.set_margin_start(14)
        self.grid.set_margin_end(14)
        self.grid.set_margin_top(14)
        self.grid.set_margin_bottom(14)
        notebook.append_page(self.grid, Gtk.Label(label=translate("Appearance")))
        self.row = 0

        self.language = Gtk.ComboBoxText()
        for value, label in LANGUAGES.items():
            self.language.append(value, label)
        self.language.set_active_id(launcher.config["language"])
        self.language.connect("changed", self.change_language)
        self.add_row(translate("Language"), self.language)

        theme = Gtk.ComboBoxText()
        for value, label in (("system", translate("Follow System")), ("light", translate("Light")), ("dark", translate("Dark"))):
            theme.append(value, label)
        theme.set_active_id(launcher.config["theme"])
        theme.connect("changed", self.change_theme)
        self.add_row(translate("Theme"), theme)

        background = Gtk.ComboBoxText()
        for value, label in (("classic", translate("Classic")), ("glass", translate("Glass · Dock Width")),
                             ("wide", translate("Glass · Full Width"))):
            background.append(value, label)
        background.set_active_id(launcher.config["background"])
        background.connect("changed", self.change_theme, "background")
        self.add_row(translate("Dock Background"), background)

        fixed = self.make_switch(translate("Always Show Compact Dock"), "fixed_compact")
        self.top = self.make_switch(translate("Always on Top"), "always_on_top")
        self.compact_switch = self.make_switch(translate("Shrink When Inactive"), "compact_on_blur")
        animation = self.make_switch(translate("Animate Dock Expansion"), "animate_dock")
        edge = self.make_switch(translate("Reveal at Bottom Edge"), "reveal_on_edge")
        self.auto_controls = (self.top, animation, edge)
        self.update_controls(fixed.get_active())
        self.make_switch(translate("Clock and Date"), "show_clock")

        size = Gtk.SpinButton.new_with_range(28, 56, 1)
        size.set_value(launcher.config["icon_size"])
        size.connect("value-changed", self.change_size)
        self.add_row(translate("Icon Size (px)"), size)

        preview = Gtk.ComboBoxText()
        for value, label in (("list", translate("List")), ("thumbnails", translate("Thumbnails"))):
            preview.append(value, label)
        preview.set_active_id(launcher.config["window_preview"])
        preview.connect("changed", self.change_preview)
        self.add_row(translate("Window Preview"), preview)

        notebook.append_page(self.shortcuts_page(), Gtk.Label(label=translate("Keyboard Shortcuts")))

        quit_button = Gtk.Button(label=translate("Quit xuLauncher"))
        quit_button.set_halign(Gtk.Align.START)
        quit_button.connect("clicked", lambda *_: launcher.quit())
        self.body.pack_start(quit_button, False, False, 0)

    def do_response(self, _response):
        self.destroy()

    def add_row(self, name, widget):
        label = Gtk.Label(label=name, xalign=0)
        self.grid.attach(label, 0, self.row, 1, 1)
        widget.set_halign(Gtk.Align.END)
        self.grid.attach(widget, 1, self.row, 1, 1)
        self.row += 1
        widget.get_accessible().set_name(name)

    def make_switch(self, label, key):
        toggle = Gtk.Switch(active=self.launcher.config[key])
        toggle.connect("notify::active", self.change_switch, key)
        self.add_row(label, toggle)
        return toggle

    def change_switch(self, control, _property, key):
        state = control.get_active()
        if not self.launcher.apply_preference(key, state):
            control.handler_block_by_func(self.change_switch)
            control.set_active(self.launcher.config[key])
            control.handler_unblock_by_func(self.change_switch)
        elif key in ("always_on_top", "fixed_compact"):
            self.update_controls(self.launcher.config["fixed_compact"])

    def update_controls(self, fixed):
        for control in self.auto_controls:
            control.set_sensitive(not fixed)
        self.compact_switch.set_sensitive(not fixed and self.top.get_active())

    def change_language(self, control):
        language = control.get_active_id()
        if language != self.launcher.config["language"]:
            if self.launcher.apply_preference("language", language):
                GLib.idle_add(self.reload_language, Gtk.get_current_event_time())
            else:
                control.set_active_id(self.launcher.config["language"])

    def reload_language(self, timestamp):
        if self.launcher.dialog is self:
            desktop_id = self.app_choice.get_active_id()
            app_shortcut = self.app_entry.get_text()
            toggle_shortcut = self.toggle_entry.get_text()
            self.destroy()
            self.launcher.open_dialog(Preferences, timestamp)
            preferences = self.launcher.dialog
            if desktop_id is not None:
                preferences.app_choice.set_active_id(desktop_id)
            preferences.app_entry.set_text(app_shortcut)
            preferences.toggle_entry.set_text(toggle_shortcut)
            preferences.language.grab_focus()
        return GLib.SOURCE_REMOVE

    def change_theme(self, control, key="theme"):
        if not self.launcher.apply_preference(key, control.get_active_id()):
            control.handler_block_by_func(self.change_theme)
            control.set_active_id(self.launcher.config[key])
            control.handler_unblock_by_func(self.change_theme)

    def change_size(self, control):
        if not self.launcher.apply_preference("icon_size", control.get_value_as_int()):
            control.handler_block_by_func(self.change_size)
            control.set_value(self.launcher.config["icon_size"])
            control.handler_unblock_by_func(self.change_size)

    def change_preview(self, control):
        if not self.launcher.apply_preference("window_preview", control.get_active_id()):
            control.handler_block_by_func(self.change_preview)
            control.set_active_id(self.launcher.config["window_preview"])
            control.handler_unblock_by_func(self.change_preview)

    def shortcuts_page(self):
        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10, margin=14)
        hint = Gtk.Label(
            label=translate("Enter a GTK shortcut such as <Control><Alt>u. Leave an application shortcut blank to disable it."),
            xalign=0, wrap=True,
        )
        page.add(hint)

        page.add(Gtk.Label(label=translate("Show or Hide Dock"), xalign=0))
        self.toggle_entry = Gtk.Entry(text=self.launcher.config["toggle_shortcut"],
                                      placeholder_text=DEFAULT_SHORTCUT)
        page.add(self.shortcut_editor(self.toggle_entry, self.apply_toggle_shortcut))
        self.toggle_status = Gtk.Label(xalign=0, wrap=True)
        page.add(self.toggle_status)
        page.add(Gtk.Label(label=translate("Search Applications · {shortcut}").format(
                           shortcut=self.launcher.shortcuts.description(SEARCH)),
                           xalign=0, wrap=True))
        for message, target in (("Window Overview · {shortcut}", OVERVIEW),
                                ("Minimize Active Window · {shortcut}", MINIMIZE)):
            page.add(Gtk.Label(label=translate(message).format(
                shortcut=self.launcher.shortcuts.description(target)), xalign=0, wrap=True))

        page.add(Gtk.Separator())
        page.add(Gtk.Label(label=translate("Pinned Application"), xalign=0))
        self.app_choice = Gtk.ComboBoxText()
        for desktop_id in self.launcher.config["pinned"]:
            app = self.launcher.catalog.app(desktop_id)
            title = app.get_display_name() if app else desktop_id.removesuffix(".desktop")
            self.app_choice.append(desktop_id, title)
        page.add(self.app_choice)

        self.app_entry = Gtk.Entry()
        self.app_editor = self.shortcut_editor(self.app_entry, self.apply_app_shortcut)
        reset = Gtk.Button(label=translate("Reset to Default"))
        reset.connect("clicked", self.reset_app_shortcut)
        self.app_editor.add(reset)
        page.add(self.app_editor)
        self.app_status = Gtk.Label(xalign=0, wrap=True)
        page.add(self.app_status)
        self.app_choice.connect("changed", self.update_app_shortcut)
        self.app_choice.set_active(0)
        self.update_app_shortcut()
        self.update_toggle_shortcut()
        return page

    @staticmethod
    def shortcut_editor(entry, callback):
        entry.connect("activate", callback)
        button = Gtk.Button(label=translate("Apply"))
        button.connect("clicked", callback)
        edit = Gtk.Box(spacing=6)
        edit.pack_start(entry, True, True, 0)
        edit.add(button)
        return edit

    def apply_toggle_shortcut(self, *_):
        error = self.launcher.shortcuts.change(DOCK, self.toggle_entry.get_text())
        if error:
            self.toggle_status.set_text(error)
        else:
            self.toggle_entry.set_text(self.launcher.config["toggle_shortcut"])
            self.update_toggle_shortcut()
            self.update_app_shortcut()

    def update_toggle_shortcut(self):
        self.toggle_status.set_text(self.launcher.shortcuts.description(DOCK))

    def apply_app_shortcut(self, *_):
        self.change_app_shortcut(self.app_entry.get_text())

    def reset_app_shortcut(self, *_):
        self.change_app_shortcut(None)

    def change_app_shortcut(self, value):
        desktop_id = self.app_choice.get_active_id()
        if desktop_id:
            error = self.launcher.shortcuts.change(desktop_id, value)
            if error:
                self.app_status.set_text(error)
            else:
                self.update_app_shortcut()
                self.update_toggle_shortcut()

    def update_app_shortcut(self, *_):
        desktop_id = self.app_choice.get_active_id()
        self.app_editor.set_sensitive(desktop_id is not None)
        if desktop_id is None:
            self.app_status.set_text(translate("No applications are pinned to the dock."))
            return
        shortcuts = self.launcher.shortcuts
        configured = self.launcher.config["app_shortcuts"].get(desktop_id)
        if configured is None:
            configured = shortcuts.effective.get(desktop_id, shortcuts.requested.get(desktop_id, ""))
        self.app_entry.set_text(configured)
        self.app_status.set_text(shortcuts.description(desktop_id))
