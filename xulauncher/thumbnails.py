"""Capture redirected X11 windows without bringing them to the front."""

from gi.repository import GdkPixbuf, GLib

try:
    import xcffib
    from xcffib import composite, xproto
except ImportError:
    xcffib = None


def fit_preview(pixbuf, width, height):
    scale = min(1, width / pixbuf.get_width(), height / pixbuf.get_height())
    if scale == 1:
        return pixbuf
    return pixbuf.scale_simple(
        max(1, round(pixbuf.get_width() * scale)), max(1, round(pixbuf.get_height() * scale)),
        GdkPixbuf.InterpType.BILINEAR,
    )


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

    def get(self, window, width=224, height=126):
        xid = window.get_xid()
        if self.connection is not None and not window.is_minimized():
            try:
                preview = self.capture(xid)
                if preview is not None:
                    self.cache.pop(xid, None)
                    self.cache[xid] = preview
                    if len(self.cache) > 64:
                        del self.cache[next(iter(self.cache))]
            except xcffib.XcffibException:
                pass  # The window may have disappeared or become unmapped.
        preview = self.cache.get(xid)
        return fit_preview(preview, width, height) if preview is not None else None

    def discard(self, xid):
        self.cache.pop(xid, None)

    def capture(self, xid, region=None):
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
                return self.read_pixmap(pixmap, attrs.visual, region)
            finally:
                core.FreePixmap(pixmap, is_checked=True).check()
        finally:
            if redirected:
                self.extension.UnredirectWindow(xid, composite.Redirect.Automatic, is_checked=True).check()

    def read_pixmap(self, pixmap, visual_id, region=None):
        core = self.connection.core
        setup = self.connection.get_setup()
        size = core.GetGeometry(pixmap).reply()
        x, y, width, height = region or (0, 0, size.width, size.height)
        if x < 0 or y < 0 or x + width > size.width or y + height > size.height:
            return None
        visual = next((visual for root in setup.roots for depth in root.allowed_depths
                       for visual in depth.visuals if visual.visual_id == visual_id), None)
        pixel_format = next((fmt for fmt in setup.pixmap_formats if fmt.depth == size.depth), None)
        if (not visual or (visual.red_mask, visual.green_mask, visual.blue_mask) != (0xff0000, 0xff00, 0xff)
                or not pixel_format or pixel_format.bits_per_pixel != 32
                or width * height > 16_000_000):
            return None
        image = core.GetImage(xproto.ImageFormat.ZPixmap, pixmap, x, y, width, height,
                              0xffffffff).reply().data.buf()
        channels = (2, 1, 0) if setup.image_byte_order == xproto.ImageOrder.LSBFirst else (1, 2, 3)
        rgb = bytearray(width * height * 3)
        for index, channel in enumerate(channels):
            rgb[index::3] = image[channel::4]
        pixbuf = GdkPixbuf.Pixbuf.new_from_bytes(GLib.Bytes.new(bytes(rgb)), GdkPixbuf.Colorspace.RGB,
                                                False, 8, width, height, width * 3)
        return pixbuf if region else fit_preview(pixbuf, 640, 380)
