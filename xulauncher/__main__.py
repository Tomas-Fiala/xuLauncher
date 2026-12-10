import os
import sys

from .config import Config
from .i18n import translate, set_language


def main():
    config = Config()
    set_language(config["language"])
    if os.environ.get("XDG_SESSION_TYPE") == "wayland" or not os.environ.get("DISPLAY"):
        print(translate("xuLauncher requires an X11 session, such as Xfce on Xubuntu."), file=sys.stderr)
        return 1
    try:
        import gi

        for namespace in ("Gtk", "Gdk", "GdkX11", "Keybinder", "Wnck"):
            gi.require_version(namespace, "3.0")
        from gi.repository import Gdk, GdkX11, Gtk
        from .dock import Launcher
    except (ImportError, ValueError) as error:
        print(translate("Missing xuLauncher dependency: {error}. See README.md.").format(error=error), file=sys.stderr)
        return 1
    ready, _ = Gtk.init_check()
    if not ready or not isinstance(Gdk.Display.get_default(), GdkX11.X11Display):
        print(translate("xuLauncher could not connect to the X11 session."), file=sys.stderr)
        return 1

    return Launcher(config).run(sys.argv)


if __name__ == "__main__":
    sys.exit(main())
