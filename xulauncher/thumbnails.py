"""Capture redirected X11 windows without bringing them to the front."""

from gi.repository import GdkPixbuf, GLib

try:
    import xcffib
    from xcffib import composite, xproto
except ImportError:
    xcffib = None


class Thumbnails:
    def __init__(self):
        self.cache = {}
        self.connection = None
        if xcffib is None:
            return
        try:
            self.connection = xcffib.connect()
            self.extension = self.connection(composite.key)
            version = self.extension.QueryVersion(0, 4).reply()
            if (version.major_version, version.minor_version) < (0, 2):
                self.close()
        except xcffib.XcffibException:
            self.close()

    def close(self):
        if self.connection is not None:
            self.connection.disconnect()
            self.connection = None
        self.cache.clear()

    def get(self, window):
        xid = window.get_xid()
        if self.connection is not None and not window.is_minimized():
            try:
                preview = self.capture(xid)
                if preview is not None:
                    self.cache[xid] = preview
            except xcffib.XcffibException:
                pass  # The window may have disappeared or become unmapped.
        return self.cache.get(xid)

    def discard(self, xid):
        self.cache.pop(xid, None)

    def capture(self, xid):
        core = self.connection.core
        attrs = core.GetWindowAttributes(xid).reply()
        if attrs.map_state != xproto.MapState.Viewable:
            return None
        pixmap = self.connection.generate_id()
        redirected = False
        try:
            try:
                self.extension.NameWindowPixmap(xid, pixmap, is_checked=True).check()
            except xproto.MatchError:
                # Xfwm may be running without a compositor.
                self.extension.RedirectWindow(xid, composite.Redirect.Automatic, is_checked=True).check()
                redirected = True
                self.extension.NameWindowPixmap(xid, pixmap, is_checked=True).check()
            try:
                return self.read_pixmap(pixmap, attrs.visual)
            finally:
                core.FreePixmap(pixmap, is_checked=True).check()
        finally:
            if redirected:
                self.extension.UnredirectWindow(xid, composite.Redirect.Automatic, is_checked=True).check()

    def read_pixmap(self, pixmap, visual_id):
        core = self.connection.core
        setup = self.connection.get_setup()
        size = core.GetGeometry(pixmap).reply()
        visual = next((visual for root in setup.roots for depth in root.allowed_depths
                       for visual in depth.visuals if visual.visual_id == visual_id), None)
        pixel_format = next((fmt for fmt in setup.pixmap_formats if fmt.depth == size.depth), None)
        if (not visual or (visual.red_mask, visual.green_mask, visual.blue_mask) != (0xff0000, 0xff00, 0xff)
                or not pixel_format or pixel_format.bits_per_pixel != 32
                or size.width * size.height > 16_000_000):
            return None
        image = core.GetImage(xproto.ImageFormat.ZPixmap, pixmap, 0, 0, size.width, size.height,
                              0xffffffff).reply().data.buf()
        channels = (2, 1, 0) if setup.image_byte_order == xproto.ImageOrder.LSBFirst else (1, 2, 3)
        rgb = bytearray(size.width * size.height * 3)
        for index, channel in enumerate(channels):
            rgb[index::3] = image[channel::4]
        pixbuf = GdkPixbuf.Pixbuf.new_from_bytes(GLib.Bytes.new(bytes(rgb)), GdkPixbuf.Colorspace.RGB,
                                                False, 8, size.width, size.height, size.width * 3)
        scale = min(224 / size.width, 126 / size.height, 1)
        return pixbuf.scale_simple(max(1, round(size.width * scale)), max(1, round(size.height * scale)),
                                   GdkPixbuf.InterpType.BILINEAR)
