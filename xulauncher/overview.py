"""Fullscreen window picker."""

from gi.repository import Gdk, Gio, Gtk, Pango

from .i18n import translate
from .thumbnails import fit_preview
from .scatter import arrange, neighbor


class WindowOverview(Gtk.ApplicationWindow):
    def __init__(self, launcher, monitor, active, previews):
        super().__init__(application=launcher.app, title=translate("Window Overview"), decorated=False,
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
        self.canvas = Gtk.Fixed(halign=Gtk.Align.CENTER, valign=Gtk.Align.CENTER)
        self.scroll.add(self.canvas)
        self.canvas.set_focus_vadjustment(self.scroll.get_vadjustment())

        hint = Gtk.Label(label=translate("Arrows  Select     ·     Enter  Show     ·     Esc  Close"))
        hint.get_style_context().add_class("overview-hint")
        layout.pack_end(hint, False, False, 0)
        self.refresh()

    def refresh(self):
        previous = self.active_xid
        if self.selected is not None:
            previous = self.cards[self.selected][0].get_xid()
        self.selected = None
        for child in self.canvas.get_children():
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
            self.canvas.add(empty)
        self.canvas.show_all()

    def populate(self, windows):
        width = max(120, self.monitor_area.width - 80)
        height = max(184, self.monitor_area.height - 138)
        records = [(win.get_xid(), *win.get_geometry()) for win in windows]
        self.rectangles = arrange(records, width, height)
        self.canvas.set_size_request(width, height)
        for window, (x, y, w, h) in zip(windows, self.rectangles):
            card = self.make_card(window, w, h - 32)
            card.show_all()
            _, size = card.get_preferred_size()
            self.canvas.put(card, x + (w - size.width) // 2, y + (h - size.height) // 2)
            self.cards.append((window, card))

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
        pixbuf = self.previews.get(window.get_xid())
        if pixbuf:
            image = fit_preview(pixbuf, width, height)
            preview = Gtk.Image.new_from_pixbuf(image)
            width = image.get_width()
        else:
            preview = Gtk.Image.new_from_gicon(icon, Gtk.IconSize.DIALOG)
            preview.set_pixel_size(56)
            preview.set_size_request(width, height)
        content.add(preview)
        caption = Gtk.Label(label=title, xalign=0, ellipsize=Pango.EllipsizeMode.END,
                            single_line_mode=True, max_width_chars=1)
        caption.set_size_request(width, -1)
        content.add(caption)

        card = Gtk.Button()
        card.get_style_context().add_class("overview-card")
        card.add(content)
        card.set_tooltip_text(" · ".join([title, *details]))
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
        directions = {Gdk.KEY_Left: (-1, 0), Gdk.KEY_Right: (1, 0),
                      Gdk.KEY_Up: (0, -1), Gdk.KEY_Down: (0, 1)}
        if key in directions:
            self.select(neighbor(self.rectangles, index, *directions[key]))
            return True
        return False

    def choose(self, window):
        timestamp = Gtk.get_current_event_time()
        self.destroy()
        self.launcher.activate_window(window, timestamp)
