"""Publish the dock's reserved space to EWMH window managers."""

from struct import pack

import xcffib
from xcffib import xproto


class WorkArea:
    def __init__(self, xid):
        self.xid = xid
        self.connection = xcffib.connect()
        self.core = self.connection.core
        self.atoms = {}
        self.current = None

    def update(self, monitor, height):
        scale = monitor.get_scale_factor()
        area = monitor.get_geometry()
        # EWMH distances are measured from the virtual root, in physical pixels.
        root = self.connection.get_setup().roots[self.connection.pref_screen].root
        bottom = self.core.GetGeometry(root).reply().height
        depth = max(0, bottom - (area.y + area.height - height) * scale) if height else 0
        left = area.x * scale
        right = (area.x + area.width) * scale - 1
        values = (0, 0, 0, depth, 0, 0, 0, 0, 0, 0, left, right) if depth else ()
        if self.current == values:
            return
        for name, count in ((b'_NET_WM_STRUT_PARTIAL', 12), (b'_NET_WM_STRUT', 4)):
            if name not in self.atoms:
                self.atoms[name] = self.core.InternAtom(False, len(name), name).reply().atom
            atom = self.atoms[name]
            if values:
                self.core.ChangeProperty(xproto.PropMode.Replace, self.xid, atom,
                                         xproto.Atom.CARDINAL, 32, count,
                                         pack(f'={count}I', *values[:count]))
            else:
                self.core.DeleteProperty(self.xid, atom)
        self.connection.flush()
        self.current = values

    def close(self):
        self.connection.disconnect()
