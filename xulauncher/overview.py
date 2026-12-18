"""Fullscreen window picker."""

from math import ceil, sqrt

from gi.repository import Gdk, Gio, Gtk, Pango

from .i18n import translate
from .thumbnails import fit_preview


class WindowOverview(Gtk.ApplicationWindow):
    def __init__(self, launcher, monitor, active, previews):
        super().__init__(application=launcher, title=translate("Window Overview"), decorated=False,
                         skip_taskbar_hint=True, skip_pager_hint=True, modal=True)
        self.set_type_hint(Gdk.WindowTypeHint.UTILITY)
        self.launcher = launcher
        self.previews = previews
        self.active_xid = active.get_xid() if active else None
        self.cards = []
        self.selected = None
        self.get_style_context().add_class("xu-overview")
        self.connect("key-press-event", self.on_key)
        self.monitor_area = monitor.get_geometry()
        display = self.get_display()
        monitor_index = next(index for index in range(display.get_n_monitors())
                             if display.get_monitor(index) == monitor)
        self.fullscreen_on_monitor(self.get_screen(), monitor_index)

        layout = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, margin=22)
        self.add(layout)
        header = Gtk.Box(spacing=10)
        title = Gtk.Label(label=translate("Window Overview"), xalign=0)
        title.get_style_context().add_class("overview-title")
        header.pack_start(title, True, True, 0)
        close = Gtk.Button(image=Gtk.Image.new_from_icon_name("window-close-symbolic", Gtk.IconSize.BUTTON))
        close.set_tooltip_text(translate("Close overview (Esc)"))
        close.get_accessible().set_name(translate("Close overview"))
        close.connect("clicked", lambda *_: self.destroy())
        header.pack_end(close, False, False, 0)
        layout.pack_start(header, False, False, 0)

        self.scroll = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER)
        layout.pack_start(self.scroll, True, True, 0)
        self.grid = Gtk.Grid(column_spacing=16, row_spacing=16, halign=Gtk.Align.CENTER,
                             valign=Gtk.Align.CENTER, margin_top=12, margin_bottom=12)
        self.scroll.add(self.grid)
        self.grid.set_focus_vadjustment(self.scroll.get_vadjustment())

        hint = Gtk.Label(label=translate("Arrows  Select     ·     Enter  Show     ·     Esc  Close"))
        hint.get_style_context().add_class("overview-hint")
        layout.pack_end(hint, False, False, 0)
        self.refresh()

    def refresh(self):
        previous = self.active_xid
        if self.selected is not None:
            previous = self.cards[self.selected][0].get_xid()
        self.selected = None
        for child in self.grid.get_children():
            child.destroy()
        self.cards.clear()

        windows = self.launcher.overview_windows()
        if windows:
            self.populate(windows)
            index = next((index for index, (window, _) in enumerate(self.cards)
                          if window.get_xid() == previous), 0)
            self.select(index)
        else:
            empty = Gtk.Label(label=translate("No windows are open."), margin=24)
            self.grid.add(empty)
        self.grid.show_all()

    def populate(self, windows):
        available = max(120, self.monitor_area.width - 84)
        fit = max(1, (available + 16) // 225)
        ideal = len(windows) if len(windows) <= 3 else ceil(sqrt(len(windows)))
        self.columns = min(fit, ideal)
        width = min(400, (available - 16 * (self.columns - 1)) // self.columns - 22)
        rows = ceil(len(windows) / self.columns)
        height_per_row = (self.monitor_area.height - 114) // rows - 88
        height = min(round(width * 0.58), max(112, height_per_row))
        for index, window in enumerate(windows):
            card = self.make_card(window, width, height)
            self.grid.attach(card, index % self.columns, index // self.columns, 1, 1)
            self.cards.append((window, card))
            card.show_all()

    def make_card(self, window, width, height):
        launcher = self.launcher
        desktop_id = launcher.catalog.match(window, launcher.config["pinned"])
        app = launcher.catalog.app(desktop_id) if desktop_id else None
        icon = app.get_icon() if app else window.get_icon()
        if not icon:
            icon = Gio.ThemedIcon.new("application-x-executable")
        title = window.get_name() or window.get_class_group_name() or translate("Window")
        workspace = window.get_workspace()
        details = []
        if window.is_minimized():
            details.append(translate("Minimized"))
        if workspace is not None and workspace != launcher.screen.get_active_workspace():
            details.append(workspace.get_name() or translate("Workspace {number}").format(number=workspace.get_number() + 1))

        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        surface = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        surface.get_style_context().add_class("overview-preview")
        surface.set_size_request(width, height)
        pixbuf = self.previews.get(window.get_xid())
        if pixbuf:
            preview = Gtk.Image.new_from_pixbuf(fit_preview(pixbuf, width - 8, height - 8))
        else:
            preview = Gtk.Image.new_from_gicon(icon, Gtk.IconSize.DIALOG)
            preview.set_pixel_size(56)
        surface.set_center_widget(preview)
        content.add(surface)

        row = Gtk.Box(spacing=7)
        app_icon = Gtk.Image.new_from_gicon(icon, Gtk.IconSize.MENU)
        app_icon.set_pixel_size(18)
        row.pack_start(app_icon, False, False, 0)
        caption = Gtk.Label(label=title, xalign=0, ellipsize=Pango.EllipsizeMode.END, max_width_chars=24)
        row.pack_start(caption, True, True, 0)
        content.add(row)
        if details:
            status = Gtk.Label(label=" · ".join(details), xalign=0, ellipsize=Pango.EllipsizeMode.END,
                               max_width_chars=24)
            status.get_style_context().add_class("overview-hint")
            content.add(status)

        card = Gtk.Button()
        card.get_style_context().add_class("overview-card")
        card.add(content)
        card.set_tooltip_text(title)
        card.get_accessible().set_name(", ".join([title, *details]))
        card.connect("clicked", lambda *_: self.choose(window))
        return card

    def select(self, index):
        self.selected = index
        self.cards[index][1].grab_focus()

    def on_key(self, _widget, event):
        key = event.keyval
        if key == Gdk.KEY_Escape:
            self.destroy()
            return True
        if not self.cards:
            return False
        index = next((index for index, (_, card) in enumerate(self.cards) if card.has_focus()),
                     self.selected)
        if key in (Gdk.KEY_Left, Gdk.KEY_Right, Gdk.KEY_Up, Gdk.KEY_Down):
            if key == Gdk.KEY_Left:
                target = max(0, index - 1)
            elif key == Gdk.KEY_Right:
                target = min(len(self.cards) - 1, index + 1)
            elif key == Gdk.KEY_Up:
                target = index - self.columns if index >= self.columns else index
            else:
                target = min(index + self.columns, len(self.cards) - 1)
            self.select(target)
            return True
        return False

    def choose(self, window):
        timestamp = Gtk.get_current_event_time()
        self.destroy()
        self.launcher.activate_window(window, timestamp)
