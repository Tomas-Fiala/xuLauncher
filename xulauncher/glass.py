"""Frost the desktop strip behind a dock without sampling application windows."""

from math import pi

import xcffib
from gi.repository import Gdk, GdkPixbuf, Gio, GLib, Wnck


def frost(strip, width, height):
    # Bilinear reduction averages the source pixels. Two passes soften the
    # edges of the sample cells before interpolation back to logical pixels.
    linear = GdkPixbuf.InterpType.BILINEAR
    small = strip.scale_simple(max(1, width // 10), max(1, height // 10), linear)
    small = small.scale_simple(max(1, width // 18), max(1, height // 18), linear)
    return small.scale_simple(width, height, linear)


class Glass:
    def __init__(self, dock):
        self.dock = dock
        self.strip = None
        self.subscription = 0
        self.timer = 0
        self.pending = 0
        dock.frame.connect("draw", self.draw)

    def stop(self):
        if self.subscription:
            self.bus.signal_unsubscribe(self.subscription)
            self.subscription = 0
        for source in (self.timer, self.pending):
            if source:
                GLib.source_remove(source)
        self.timer = self.pending = 0
        self.strip = None

    def configure(self):
        self.stop()
        dock = self.dock
        mode = dock.config["background"]
        width = dock.output.get_geometry().width
        full = mode == "wide"
        dock.scroller.set_max_content_width(width if full else max(120, width - 24))
        dock.scroller.set_size_request(width if full else -1, -1)
        style = dock.frame.get_style_context()
        for name, enabled in (("glass", mode != "classic"), ("wide", full)):
            (style.add_class if enabled else style.remove_class)(name)
        if mode != "classic":
            self.invalidate()
            # Xfdesktop repaints asynchronously after an xfconf change.
            self.bus = dock.app.get_dbus_connection()
            if self.bus:
                self.subscription = self.bus.signal_subscribe(
                    "org.xfce.Xfconf", "org.xfce.Xfconf", "PropertyChanged",
                    "/org/xfce/Xfconf", "xfce4-desktop", Gio.DBusSignalFlags.NONE,
                    self.invalidate)
            # Also catch slideshows and desktops that do not use xfconf.
            self.timer = GLib.timeout_add_seconds(15, self.invalidate)
        dock.frame.queue_draw()

    def invalidate(self, *_):
        if not self.pending and not self.dock.closed and self.dock.config["background"] != "classic":
            self.pending = GLib.timeout_add(180, self.refresh)
        return GLib.SOURCE_CONTINUE

    def refresh(self):
        self.pending = 0
        dock = self.dock
        area = dock.output.get_geometry()
        scale = dock.output.get_scale_factor()
        height = min(area.height, max(144, dock.window.get_size().height + 32))
        left = area.x * scale
        bottom = (area.y + area.height) * scale
        capture = dock.window_thumbnails()
        self.strip = None
        for win in dock.screen.get_windows():
            if win.get_window_type() != Wnck.WindowType.DESKTOP or not capture.connection:
                continue
            x, y, w, h = win.get_client_window_geometry()
            if not (x <= left and left + area.width * scale <= x + w and
                    y <= bottom - height * scale and bottom <= y + h):
                continue
            region = (left - x, bottom - height * scale - y, area.width * scale, height * scale)
            try:
                strip = capture.capture(win.get_xid(), region)
            except xcffib.XcffibException:
                continue
            if strip:
                self.strip = frost(strip, area.width, height)
                break
        dock.frame.queue_draw()
        return GLib.SOURCE_REMOVE

    def draw(self, widget, cr):
        if self.strip is None:
            return False
        width, height = widget.get_allocated_width(), widget.get_allocated_height()
        cr.save()
        if self.dock.config["background"] != "wide":
            radius = 16 if self.dock.compact else 22
            cr.move_to(0, height)
            cr.arc(radius, radius, radius, pi, 1.5 * pi)
            cr.arc(width - radius, radius, radius, 1.5 * pi, 2 * pi)
            cr.line_to(width, height)
            cr.close_path()
            cr.clip()
        Gdk.cairo_set_source_pixbuf(cr, self.strip, (width - self.strip.get_width()) // 2,
                                    height - self.strip.get_height())
        cr.paint_with_alpha(.94)
        cr.restore()
        return False
