"""GTK dock window, application actions, and global shortcuts."""

import os
from datetime import datetime
from pathlib import Path

import cairo
from gi.repository import Gdk, GdkX11, Gio, GLib, Gtk, Pango, Wnck

from .catalog import Catalog
from .config import Config
from .dialogs import ApplicationList, AppPicker, DockCalendar, Preferences, WindowPicker
from .glass import Glass
from .i18n import translate, format_clock_date, set_language
from .overview import WindowOverview
from .shortcuts import NAVIGATION_KEYS, SEARCH, Shortcuts
from .thumbnails import Thumbnails
from .workarea import WorkArea


PIN_TARGETS = [Gtk.TargetEntry.new("application/x-xulauncher-pin", Gtk.TargetFlags.SAME_APP, 0)]
RESIZE_DURATION_US = 200_000


class Launcher(Gtk.Application):
    def __init__(self, config=None):
        super().__init__(application_id="cz.xulauncher.Dock")
        self.config = config if config is not None else Config()
        self.docks = {}
        self.layout_id = 0

    def do_activate(self):
        if hasattr(self, "shortcuts"):
            if self.docks:
                self.target().reveal()
            return
        self.display = Gdk.Display.get_default()
        self.catalog = Catalog()
        self.config.set_default_pins(self.catalog.defaults())
        set_language(self.config["language"])
        self.catalog_monitor = Gio.AppInfoMonitor.get()
        self.catalog_monitor.connect("changed", self.catalog_changed)
        self.handle = Wnck.Handle.new(Wnck.ClientType.PAGER)
        self.screen = self.handle.get_default_screen()
        self.screen.force_update()
        self.shortcuts = Shortcuts(self)
        self.provider = Gtk.CssProvider()
        self.provider.load_from_path(str(Path(__file__).with_name("dock.css")))
        screen = self.display.get_default_screen()
        Gtk.StyleContext.add_provider_for_screen(
            screen, self.provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
        )
        for signal in ("monitors-changed", "size-changed"):
            screen.connect(signal, self.layout_changed)
        self.hold()
        self.sync_monitors()

    def layout_changed(self, *_):
        if not self.layout_id:
            self.layout_id = GLib.idle_add(self.sync_monitors)

    def sync_monitors(self):
        self.layout_id = 0
        # Mirrored outputs share one rectangle and one dock.
        outputs = {}
        for index in range(self.display.get_n_monitors()):
            monitor = self.display.get_monitor(index)
            rect = monitor.get_geometry()
            outputs.setdefault((rect.x, rect.y, rect.width, rect.height), monitor)
        for monitor in outputs.values():
            if monitor not in self.docks:
                self.docks[monitor] = Dock(self, monitor)
            else:
                self.docks[monitor].monitor_changed()
        for monitor in list(self.docks):
            if monitor not in outputs.values():
                self.docks.pop(monitor).close()
        return GLib.SOURCE_REMOVE

    def target(self):
        for dock in self.docks.values():
            if dock.overview or dock.dialog or dock.window.has_toplevel_focus() or dock.window_picker():
                return dock
        pointer = self.display.get_default_seat().get_pointer()
        _, x, y = pointer.get_position()
        return self.docks.get(self.display.get_monitor_at_point(x, y)) or next(iter(self.docks.values()))

    def save(self, key, value):
        return self.target().save(key, value)

    def catalog_changed(self, *_):
        self.catalog.refresh()
        self.queue_render()

    def queue_render(self):
        for dock in self.docks.values():
            dock.queue_render()

    def do_shutdown(self):
        if self.layout_id:
            GLib.source_remove(self.layout_id)
        if hasattr(self, "shortcuts"):
            self.shortcuts.cleanup(set())
        for dock in self.docks.values():
            dock.close()
        Gtk.Application.do_shutdown(self)


class Dock:
    def __init__(self, app, monitor):
        self.app = app
        self.output = monitor
        self.config = app.config
        self.handle = app.handle
        self.screen = app.screen
        self.shortcuts = app.shortcuts
        self.catalog = app.catalog
        self.quit = app.quit
        self.connections = []
        self.closed = False
        self.window = None
        self.dialog = None
        self.overview = None
        self.menu = None
        self.flyout = None
        self.flyout_anchor = None
        self.picker_id = 0
        self.navigation_key = None
        self.thumbnails = None
        self.hover_id = 0
        self.hover_blocked = False
        self.dragged_pin = None
        self.drop_marker = None
        self.window_signals = {}
        self.pending_bounds = set()
        self.refresh_id = 0
        self.position_id = 0
        self.compact_id = 0
        self.clock_id = 0
        self.visibility_id = 0
        self.compact = self.config["fixed_compact"]
        self.expansion = 0.0 if self.compact else 1.0
        self.resize_tick = 0
        self.manually_hidden = False
        self.auto_hidden = False
        self.reveal_until = 0
        self.super_peeking = False
        self.suppress_super_peek = False
        self.edge_inside = False
        self.edge_since = None
        self.edge_revealed = False
        self.last_active_xid = 0
        self.keep_above = None
        self.clock_labels = None

        self.window = Gtk.ApplicationWindow(application=app, title="xuLauncher")
        # xuGrid reads partial struts from DOCK windows on each output.
        self.window.set_type_hint(Gdk.WindowTypeHint.DOCK)
        self.window.set_decorated(False)
        self.window.set_resizable(False)
        self.window.set_skip_taskbar_hint(True)
        self.window.set_skip_pager_hint(True)
        self.window.set_focus_on_map(False)
        self.window.set_gravity(Gdk.Gravity.NORTH_WEST)
        self.window.stick()
        self.display = self.window.get_display()
        screen = self.window.get_screen()
        if visual := screen.get_rgba_visual():
            self.window.set_visual(visual)
        self.window.get_style_context().add_class("xu-window")
        self.gtk_settings = self.window.get_settings()
        for prop in ("gtk-theme-name", "gtk-application-prefer-dark-theme"):
            self.listen(self.gtk_settings, f"notify::{prop}", self.apply_theme)
        self.listen(self.gtk_settings, "notify::gtk-enable-animations", self.update_motion_preference)
        self.window.connect("style-updated", self.apply_theme)
        self.window.connect("size-allocate", self.queue_position)
        self.window.connect("unmap", self.finish_resize)
        self.window.add_events(Gdk.EventMask.ENTER_NOTIFY_MASK | Gdk.EventMask.LEAVE_NOTIFY_MASK)
        self.window.connect("enter-notify-event", self.pointer_entered)
        self.window.connect("leave-notify-event", self.pointer_left)
        self.window.connect("notify::has-toplevel-focus", self.queue_compact)
        self.window.connect("key-press-event", self.on_window_key)
        self.window.connect("delete-event", self.on_close)

        self.scroller = Gtk.ScrolledWindow()
        self.scroller.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.NEVER)
        self.scroller.set_propagate_natural_width(True)
        self.scroller.set_propagate_natural_height(True)
        self.window.add(self.scroller)
        self.panel = Gtk.Box(spacing=4, hexpand=True, halign=Gtk.Align.CENTER)
        self.frame = Gtk.Box()
        self.frame.get_style_context().add_class("xu-dock")
        if self.compact:
            self.frame.get_style_context().add_class("compact")
        self.frame.add(self.panel)
        self.glass = Glass(self)
        self.update_panel_insets()
        self.update_motion_preference()
        self.scroller.add(self.frame)
        self.frame.show()
        self.scroller.show()
        self.window.realize()
        self.xid = GdkX11.X11Window.get_xid(self.window.get_window())
        self.display.sync()
        self.workarea = WorkArea(self.xid)
        for window in self.screen.get_windows():
            self.track_window(window)
        self.listen(self.screen, "window-opened", self.window_opened)
        self.listen(self.screen, "window-closed", self.window_closed)
        self.listen(self.screen, "active-window-changed", self.highlight_active)

        self.listen(self.screen, "active-workspace-changed", self.glass.invalidate)
        self.listen(screen, "composited-changed", self.glass.invalidate)
        self.monitor_changed()
        self.render()
        self.update_visibility()
        self.clock_id = GLib.timeout_add_seconds(1, self.update_clock)
        self.visibility_id = GLib.timeout_add(75, self.update_visibility)
        self.queue_compact()

    def listen(self, obj, signal, callback):
        self.connections.append((obj, obj.connect(signal, callback)))

    def close(self):
        self.closed = True
        self.glass.stop()
        for obj, handler in self.connections:
            obj.disconnect(handler)
        for xid, handlers in self.window_signals.items():
            win = self.handle.get_window(xid)
            if win:
                for handler in handlers:
                    win.disconnect(handler)
        for widget in (self.dialog, self.overview, self.menu):
            if widget:
                widget.destroy()
        if self.flyout:
            self.flyout.destroy()
        if self.thumbnails:
            self.thumbnails.close()
        for source in (self.refresh_id, self.position_id, self.compact_id, self.clock_id,
                       self.visibility_id, self.hover_id):
            if source:
                GLib.source_remove(source)
        self.window.destroy()
        self.workarea.close()

    def toggle(self, timestamp):
        active = self.screen.get_active_window()
        dock_active = active is not None and active.get_xid() == self.xid
        self.suppress_super_peek = True
        if self.dialog and self.dialog.is_visible():
            self.dialog.present_with_time(timestamp)
        elif self.config["fixed_compact"] and not dock_active:
            self.reveal(timestamp)
        elif (self.window.is_visible() and not self.super_peeking
              and (self.auto_hidden or self.keep_above or dock_active)):
            self.hide_dock()
        else:
            self.reveal(timestamp, over_windows=True)

    def reveal(self, timestamp=0, *, over_windows=False):
        self.manually_hidden = False
        self.edge_revealed = False
        if over_windows:
            self.reveal_until = GLib.get_monotonic_time() + 450_000
        self.update_visibility()
        if self.window.is_visible():
            self.set_compact(False)
            self.window.present_with_time(timestamp or Gtk.get_current_event_time())

    def hide_dock(self):
        self.suppress_super_peek = True
        self.select_tile(None)
        if self.menu:
            self.menu.popdown()
        if self.flyout:
            self.flyout.destroy()
        if self.config["fixed_compact"]:
            active = self.front_window()
            if active and not active.is_minimized():
                timestamp = Gtk.get_current_event_time() or GdkX11.x11_get_server_time(self.window.get_window())
                active.activate(timestamp)
            return
        if not self.auto_hidden:
            self.manually_hidden = True
        self.reveal_until = 0
        self.edge_inside = True
        self.edge_since = None
        self.edge_revealed = False
        self.window.hide()

    def front_window(self):
        if self.screen.get_showing_desktop():
            return None
        active = self.screen.get_active_window()
        if active is None or active.get_xid() == self.xid or active.get_pid() == os.getpid():
            return self.handle.get_window(self.last_active_xid) if self.last_active_xid else None
        if not active.is_minimized():
            self.last_active_xid = active.get_xid()
        return active

    def dock_origin(self, monitor, width, height):
        area = monitor.get_geometry()
        return (area.x + max(0, (area.width - width) // 2),
                area.y + max(0, area.height - height))

    def fullscreen_active(self):
        window = self.front_window()
        workspace = self.screen.get_active_workspace()
        if window is None or workspace is None or not window.is_visible_on_workspace(workspace):
            return False
        if window.get_window_type() in (Wnck.WindowType.DESKTOP, Wnck.WindowType.DOCK):
            return False
        area = self.output.get_geometry()
        scale = self.output.get_scale_factor()
        x, y, width, height = window.get_client_window_geometry()
        if window.is_fullscreen():
            return (x < (area.x + area.width) * scale and x + width > area.x * scale
                    and y < (area.y + area.height) * scale and y + height > area.y * scale)
        return (not window.is_maximized() and x <= area.x * scale and y <= area.y * scale
                and x + width >= (area.x + area.width) * scale
                and y + height >= (area.y + area.height) * scale)

    def hover_available(self):
        return (self.super_peeking or self.window.has_toplevel_focus()
                or not self.fullscreen_active())

    def overlaps_window(self, monitor):
        workspace = self.screen.get_active_workspace()
        if workspace is None or self.screen.get_showing_desktop():
            return False

        area = monitor.get_geometry()
        _, size = self.frame.get_preferred_size()
        width = area.width if self.config["background"] == "wide" else min(size.width, area.width - 24)
        height = size.height
        left, top = self.dock_origin(monitor, width, height)
        scale = monitor.get_scale_factor()
        left, top, right, bottom = (value * scale for value in (left, top, left + width, top + height))
        for window in self.screen.get_windows():
            if (window.get_xid() == self.xid or window.get_pid() == os.getpid()
                    or not window.is_visible_on_workspace(workspace)
                    or window.get_window_type() in (Wnck.WindowType.DESKTOP, Wnck.WindowType.DOCK)):
                continue
            x, y, window_width, window_height = window.get_geometry()
            if left < x + window_width and right > x and top < y + window_height and bottom > y:
                return True
        return False

    def pointer_at(self):
        pointer = self.display.get_default_seat().get_pointer()
        screen, x, y = pointer.get_position()
        return (x, y) if screen == self.window.get_screen() else (None, None)

    def pointer_in_dock(self, px, py):
        if px is None or not self.window.is_visible():
            return False
        x, y = self.window.get_position()
        width, height = self.window.get_size()
        return x <= px < x + width and y <= py < y + height

    def pointer_in_picker(self):
        px, py = self.pointer_at()
        if px is None:
            return False
        x, y = self.flyout.get_position()
        width, height = self.flyout.get_size()
        if x <= px < x + width and y <= py < y + height:
            return True
        x, y = self.window.get_position()
        anchor = self.flyout_anchor
        dx, dy = anchor.translate_coordinates(self.window, 0, 0)
        return (x + dx <= px < x + dx + anchor.get_allocated_width()
                and y + dy <= py < y + dy + anchor.get_allocated_height())

    def pointer_in_search(self, px, py):
        if not self.pointer_in_dock(px, py):
            return False
        x, y = self.window.get_position()
        dx, dy = self.search_button.translate_coordinates(self.window, 0, 0)
        return (x + dx <= px < x + dx + self.search_button.get_allocated_width()
                and y + dy <= py < y + dy + self.search_button.get_allocated_height())

    def update_visibility(self):
        fixed = self.config["fixed_compact"]
        if self.closed:
            return GLib.SOURCE_REMOVE
        if self.overview is not None:
            if not fixed and self.window.is_visible():
                self.window.hide()
            return GLib.SOURCE_CONTINUE
        monitor = self.monitor()
        if fixed and monitor and self.pending_bounds and self.workarea.current:
            self.enforce_bounds(monitor)
        auto_hidden = not fixed and monitor is not None and self.overlaps_window(monitor)
        fullscreen = self.fullscreen_active()
        edge_blocked = fullscreen or not self.config["reveal_on_edge"]
        super_held = (not self.shortcuts.super_grabbed
                      and bool(self.shortcuts.modifier_state() & Gdk.ModifierType.SUPER_MASK))
        if not super_held:
            self.suppress_super_peek = False
        elif self.edge_revealed:
            self.edge_revealed = False
        above = not fullscreen if fixed else (auto_hidden or self.config["always_on_top"])
        if self.keep_above != above:
            self.keep_above = above
            self.window.set_keep_above(above)
        visible = fixed or not self.manually_hidden
        px, py = self.pointer_at() if auto_hidden or self.hover_blocked else (None, None)
        if self.hover_blocked and not self.pointer_in_search(px, py):
            self.hover_blocked = False
        if edge_blocked and self.edge_revealed:
            self.edge_revealed = False
            self.reveal_until = 0
            if self.hover_id:
                GLib.source_remove(self.hover_id)
                self.hover_id = 0
            if self.flyout:
                self.flyout.destroy()
            if self.menu:
                self.menu.popdown()
            self.window.hide()
        if auto_hidden:
            area = monitor.get_geometry()
            edge = (
                px is not None
                and area.y + area.height - 2 <= py < area.y + area.height
                and abs(px - (area.x + area.width // 2)) <= min(80, area.width // 8)
            )
            now = GLib.get_monotonic_time()
            if edge and not self.edge_inside and not self.reveal_until and not edge_blocked:
                if self.edge_since is None:
                    self.edge_since = now
                elif now - self.edge_since >= 250_000:
                    self.reveal_until = now + 450_000
                    self.edge_revealed = True
                    self.edge_inside = True
                    self.set_compact(False)
            else:
                self.edge_since = None
                self.edge_inside = edge
            if self.super_peeking and not super_held and self.pointer_in_dock(px, py):
                self.reveal_until = now + 300_000
            dock_focused = not self.super_peeking and self.window.has_toplevel_focus()
            if self.window.is_visible() and (dock_focused or self.menu or self.dialog
                                             or self.flyout or self.dragged_pin):
                self.reveal_until = now + 300_000
            elif self.reveal_until:
                if self.pointer_in_dock(px, py):
                    self.reveal_until = now + 300_000
                elif self.reveal_until <= now:
                    self.reveal_until = 0
                    self.edge_revealed = False
            visible = bool(self.reveal_until)
        else:
            self.reveal_until = 0
            self.edge_inside = False
            self.edge_since = None
            self.edge_revealed = False
        self.auto_hidden = auto_hidden
        super_peeking = bool(monitor and super_held and not self.suppress_super_peek and not visible)
        if super_peeking != self.super_peeking:
            self.window.set_accept_focus(not super_peeking)
            if super_peeking:
                self.set_compact(False)
            else:
                self.queue_compact()
        self.super_peeking = super_peeking
        visible = visible or super_peeking
        if self.navigation_key is not None and not super_held and not self.window.has_toplevel_focus():
            picker = self.window_picker()
            if picker and picker.keyboard and not picker.modifiers and not self.flyout.has_toplevel_focus():
                self.flyout.destroy()
                picker = None
            if not (picker and picker.keyboard):
                self.select_tile(None)
        if visible and not self.window.is_visible():
            self.window.show_all()
            self.position()
        elif not visible and self.window.is_visible():
            self.window.hide()
        return GLib.SOURCE_CONTINUE

    def on_close(self, *_):
        self.quit()
        return True

    def on_window_key(self, _widget, event):
        if event.keyval == Gdk.KEY_Escape:
            if self.window_picker():
                return self.flyout_key(self.flyout, event)
            self.hide_dock()
            return True
        return self.on_navigation_key(event)

    def on_navigation_key(self, event):
        if event.state & Gtk.accelerator_get_default_mod_mask():
            return False
        return self.navigate_dock(event.keyval, event.time)

    def select_tile(self, key):
        if previous := self.tiles.get(self.navigation_key):
            previous.get_style_context().remove_class("keyboard-selected")
        self.navigation_key = key
        if button := self.tiles.get(key):
            button.get_style_context().add_class("keyboard-selected")
            if coords := button.translate_coordinates(self.frame, 0, 0):
                x, _ = coords
                self.scroller.get_hadjustment().clamp_page(x, x + button.get_allocated_width())

    def navigate_dock(self, keyval, timestamp, *, super_held=False):
        if keyval not in NAVIGATION_KEYS or not self.tiles or self.dialog or self.menu or self.dragged_pin:
            return False
        picker = self.window_picker()
        if self.flyout and not picker:
            return False
        if super_held and not self.window.is_visible():
            self.update_visibility()
            if not self.window.is_visible():
                return False

        keys = list(self.tiles)
        key = self.navigation_key
        if picker:
            key = next((item_key for item_key in keys if self.tiles[item_key] == self.flyout_anchor), key)
        if keyval in (Gdk.KEY_Left, Gdk.KEY_Right):
            step = -1 if keyval == Gdk.KEY_Left else 1
            index = keys.index(key) + step if key in keys else (0 if step > 0 else -1)
            if picker:
                self.dismiss_window_picker(picker, timestamp)
            self.select_tile(keys[index % len(keys)])
            return True

        if picker and picker.keyboard:
            if super_held and not picker.modifiers:
                picker.modifiers = Gdk.ModifierType.SUPER_MASK
                self.picker_id = GLib.timeout_add(30, self.check_window_picker, picker)
            return self.navigate_picker(picker, keyval, timestamp)
        if keyval == Gdk.KEY_Down:
            if picker:
                self.dismiss_window_picker(picker, timestamp)
                return True
            return False
        if key is None and keyval != Gdk.KEY_Up:
            return False

        self.select_tile(key if key in keys else keys[0])
        item = self.current_item(self.navigation_key)
        if item and len(item.windows) > 1:
            modifiers = Gdk.ModifierType.SUPER_MASK if super_held else None
            picker = self.show_window_picker(self.navigation_key, item, timestamp, keyboard=True, modifiers=modifiers)
            if picker:
                picker.select_row(len(item.windows) - 1)
        elif keyval in (Gdk.KEY_Return, Gdk.KEY_KP_Enter):
            self.open_item(self.navigation_key, timestamp)
        return True

    def navigate_picker(self, picker, keyval, timestamp):
        row = picker.listbox.get_selected_row()
        if keyval in (Gdk.KEY_Return, Gdk.KEY_KP_Enter):
            if row:
                self.choose_window(row.window, timestamp)
        elif keyval == Gdk.KEY_Up:
            picker.select_row(max(0, row.get_index() - 1) if row else 0)
        elif not picker.select_row(row.get_index() + 1 if row else 0):
            self.dismiss_window_picker(picker, timestamp)
        return True

    def dismiss_window_picker(self, picker, timestamp):
        if picker.modifiers and picker.previous_window:
            self.activate_window(picker.previous_window, timestamp)
        self.flyout.destroy()

    def monitor(self):
        return self.output

    def monitor_changed(self, *_):
        self.pending_bounds.update(self.window_signals)
        self.glass.configure()
        self.queue_position()

    def queue_position(self, *_):
        if not self.closed and not self.position_id:
            self.position_id = GLib.idle_add(self.position, True)

    def position(self, from_idle=False):
        if from_idle:
            self.position_id = 0
        elif self.position_id:
            GLib.source_remove(self.position_id)
            self.position_id = 0
        monitor = self.monitor()
        if monitor and self.window.is_visible():
            width, height = self.window.get_size()
            previous = self.workarea.current
            self.workarea.update(monitor, height if self.config["fixed_compact"] else 0)
            if previous != self.workarea.current:
                self.pending_bounds = set(self.window_signals) if self.workarea.current else set()
            x, y = self.dock_origin(monitor, width, height)
            self.window.move(x, y)
            if self.flyout:
                self.position_flyout(monitor, x, y)
        return GLib.SOURCE_REMOVE

    def pointer_entered(self, _widget, event):
        if event.detail != Gdk.NotifyType.INFERIOR:
            self.set_compact(False)
        return False

    def pointer_left(self, _widget, event):
        if event.detail != Gdk.NotifyType.INFERIOR:
            self.queue_compact()
        return False

    def queue_compact(self, *_):
        if self.closed:
            return
        if self.compact_id:
            GLib.source_remove(self.compact_id)
        self.compact_id = GLib.timeout_add(260, self.update_compact)

    def update_compact(self):
        self.compact_id = 0
        inside = self.pointer_in_dock(*self.pointer_at())
        self.set_compact(
            self.config["always_on_top"]
            and not self.auto_hidden
            and self.config["compact_on_blur"]
            and not (self.super_peeking or self.window.has_toplevel_focus() or inside or self.menu or self.dialog
                     or self.flyout or self.dragged_pin)
        )
        return GLib.SOURCE_REMOVE

    def set_compact(self, compact):
        compact = self.config["fixed_compact"] or compact
        if self.compact == compact:
            return
        self.compact = compact
        style = self.frame.get_style_context()
        if compact:
            style.add_class("compact")
        else:
            style.remove_class("compact")
        if self.resize_tick:
            self.window.remove_tick_callback(self.resize_tick)
            self.resize_tick = 0
        target = 0.0 if compact else 1.0
        if self.config["fixed_compact"] or not (self.motion_enabled() and self.window.get_mapped()) or self.expansion == target:
            self.apply_expansion(target)
            return

        initial = self.expansion
        started = self.window.get_frame_clock().get_frame_time()
        duration = RESIZE_DURATION_US * max(0.35, abs(target - initial))

        def resize_frame(_widget, clock):
            elapsed = max(0, clock.get_frame_time() - started)
            progress = min(1.0, elapsed / duration)
            eased = progress * progress * (3 - 2 * progress)
            self.apply_expansion(initial + (target - initial) * eased)
            self.resize_at_edge()
            if progress == 1.0:
                self.resize_tick = 0
                return GLib.SOURCE_REMOVE
            return GLib.SOURCE_CONTINUE

        self.resize_tick = self.window.add_tick_callback(resize_frame)

    def resize_at_edge(self):
        monitor = self.monitor()
        if monitor is None:
            return
        _, size = self.window.get_preferred_size()
        x, y = self.dock_origin(monitor, size.width, size.height)
        # Send size and position together so the dock remains flush during the animation.
        self.window.get_window().move_resize(x, y, size.width, size.height)

    def motion_enabled(self):
        return self.config["animate_dock"] and self.gtk_settings.props.gtk_enable_animations

    def update_motion_preference(self, *_):
        style = self.frame.get_style_context()
        if self.motion_enabled():
            style.add_class("animated")
        else:
            style.remove_class("animated")
            self.finish_resize()

    def finish_resize(self, *_):
        if self.resize_tick:
            self.window.remove_tick_callback(self.resize_tick)
            self.resize_tick = 0
            self.apply_expansion(0.0 if self.compact else 1.0)

    def apply_expansion(self, expansion):
        old_size = self.tile_size()
        self.expansion = expansion
        self.update_panel_insets()
        self.update_clock_scale()
        size = self.tile_size()
        if size != old_size:
            slot_size = round(size * 1.15)
            for slot in self.image_slots.values():
                slot.set_size_request(slot_size, slot_size)
            self.highlight_active()

    def update_panel_insets(self):
        extra = round(3 * self.expansion)
        self.panel.set_margin_top(3 + extra)
        self.panel.set_margin_bottom(3 + extra)
        self.panel.set_margin_start(6 + extra)
        self.panel.set_margin_end(6 + extra)

    def update_clock_scale(self):
        if self.clock_labels:
            time, date = self.clock_labels
            for label, size in ((time, 12 + 3 * self.expansion), (date, 9 + self.expansion)):
                pixels = round(size * Pango.SCALE)
                attrs = Pango.AttrList()
                attrs.insert(Pango.attr_size_new_absolute(pixels))
                label.set_attributes(attrs)

    def tile_size(self):
        size = self.config["icon_size"]
        small = round(size * 0.66)
        return round(small + (size - small) * self.expansion)

    def apply_theme(self, *_):
        if not hasattr(self, "frame"):
            return
        theme = self.config["theme"]
        if theme == "system":
            found, color = self.window.get_style_context().lookup_color("theme_bg_color")
            dark_bg = found and (0.2126 * color.red + 0.7152 * color.green + 0.0722 * color.blue) < 0.45
            dark = (
                dark_bg
                or "dark" in (self.gtk_settings.props.gtk_theme_name or "").casefold()
                or self.gtk_settings.props.gtk_application_prefer_dark_theme
            )
        else:
            dark = theme == "dark"
        style = self.frame.get_style_context()
        if dark and not style.has_class("dark"):
            style.add_class("dark")
        elif not dark and style.has_class("dark"):
            style.remove_class("dark")

    def queue_bounds(self, window, *_):
        if self.config["fixed_compact"]:
            self.pending_bounds.add(window.get_xid())

    def enforce_bounds(self, monitor):
        # Wait for the WM to finish a mouse drag before correcting its result.
        pointer = self.display.get_default_seat().get_pointer()
        root = self.window.get_screen().get_root_window()
        mask = root.get_device_position(pointer)[-1]
        if mask & (Gdk.ModifierType.BUTTON1_MASK | Gdk.ModifierType.BUTTON2_MASK |
                   Gdk.ModifierType.BUTTON3_MASK):
            return
        pending, self.pending_bounds = self.pending_bounds, set()
        scale = monitor.get_scale_factor()
        area = monitor.get_geometry()
        top = max(area.y, monitor.get_workarea().y) * scale
        bottom = (area.y + area.height - self.window.get_size().height) * scale
        if bottom <= top:
            return
        for xid in pending:
            win = self.handle.get_window(xid)
            if (not win or not self.is_overview_window(win) or win.is_minimized()
                    or win.is_fullscreen() or win.is_maximized_vertically() or win.is_shaded()):
                continue
            x, y, width, height = win.get_geometry()
            if y + height <= bottom or y >= (area.y + area.height) * scale:
                continue
            if self.display.get_monitor_at_point((x + width // 2) // scale,
                                                 (y + height // 2) // scale) != monitor:
                continue
            # Leave borderless fullscreen games alone, even without an EWMH flag.
            cx, cy, cw, ch = win.get_client_window_geometry()
            if (cx <= area.x * scale and cy <= area.y * scale
                    and cx + cw >= (area.x + area.width) * scale
                    and cy + ch >= (area.y + area.height) * scale):
                continue
            target_height = min(height, bottom - top)
            flags = Wnck.WindowMoveResizeMask.Y
            if target_height != height:
                flags |= Wnck.WindowMoveResizeMask.HEIGHT
            win.set_geometry(Wnck.WindowGravity.STATIC, flags,
                             x, bottom - target_height, width, target_height)

    def track_window(self, window):
        self.queue_bounds(window)
        handlers = [window.connect("state-changed", self.window_state_changed)]
        handlers.append(window.connect("geometry-changed", self.queue_bounds))
        for signal in ("class-changed", "icon-changed", "type-changed"):
            handlers.append(window.connect(signal, self.queue_render))
        self.window_signals[window.get_xid()] = handlers

    def window_state_changed(self, _window, changes, _state):
        self.queue_bounds(_window)
        if changes & Wnck.WindowState.SKIP_TASKLIST:
            self.queue_render()
        elif changes & Wnck.WindowState.MINIMIZED:
            self.highlight_active()

    def window_opened(self, _screen, window):
        self.track_window(window)
        self.queue_render()
        if self.overview is not None and self.is_overview_window(window):
            self.overview.refresh()

    def window_closed(self, _screen, window):
        self.pending_bounds.discard(window.get_xid())
        for handler in self.window_signals.pop(window.get_xid(), ()):
            window.disconnect(handler)
        if self.thumbnails:
            self.thumbnails.discard(window.get_xid())
        if (picker := self.window_picker()) and not picker.remove_window(window):
            self.flyout.destroy()
        self.queue_render()
        if self.overview is not None and any(item == window for item, _ in self.overview.cards):
            self.overview.refresh()

    def is_overview_window(self, window):
        return (window.get_xid() != self.xid and window.get_pid() != os.getpid()
                and not window.is_skip_tasklist()
                and window.get_window_type() in (Wnck.WindowType.NORMAL, Wnck.WindowType.DIALOG,
                                                 Wnck.WindowType.UTILITY))

    def overview_windows(self):
        return [window for window in reversed(self.screen.get_windows_stacked())
                if self.is_overview_window(window)]

    def toggle_overview(self, timestamp=0):
        if self.overview is not None:
            self.overview.destroy()
            return
        monitor = self.monitor()
        if monitor is None:
            return
        if self.menu:
            self.menu.popdown()
        if self.flyout:
            self.flyout.destroy()
        self.select_tile(None)
        self.suppress_super_peek = True
        active = self.front_window()
        thumbnails = self.window_thumbnails()
        previews = {window.get_xid(): thumbnails.get(window, 640, 380)
                    for window in self.overview_windows()}
        self.overview = WindowOverview(self, monitor, active, previews)
        self.window.set_keep_above(False)
        self.keep_above = False
        self.overview.set_keep_above(True)
        self.overview.connect("destroy", self.overview_closed)
        self.update_visibility()
        self.overview.show_all()
        if self.overview.selected is not None:
            self.overview.select(self.overview.selected)
        self.overview.present_with_time(timestamp or Gtk.get_current_event_time())

    def overview_closed(self, *_):
        self.overview = None
        self.update_visibility()
        self.queue_compact()

    def queue_render(self, *_):
        # Keep the menu anchor alive until the user finishes with it.
        if not self.closed and not self.refresh_id and not (self.menu or self.flyout or self.dragged_pin or self.hover_id):
            self.refresh_id = GLib.idle_add(self.render)

    def render(self):
        if self.refresh_id:
            self.refresh_id = 0
        if self.menu or self.flyout or self.dragged_pin or self.hover_id:
            return GLib.SOURCE_REMOVE
        self.items = self.catalog.groups(self.screen.get_windows(), self.config["pinned"], self.xid)
        for child in self.panel.get_children():
            child.destroy()
        self.tile_images = {}
        self.image_slots = {}
        self.tiles = {}
        self.clock_labels = None
        pinned = self.config["pinned"]
        if pinned:
            pin_box = self.make_pin_box()
            for desktop_id in pinned:
                pin_box.add(self.app_button(desktop_id, self.items[desktop_id], pinned=True))
            self.panel.add(pin_box)
            self.panel.add(self.separator())
        self.panel.add(self.clock_control())
        self.search_button = self.search_control()
        self.panel.add(self.search_button)
        running = [key for key in self.items if key not in pinned]
        if running:
            self.panel.add(self.separator())
            for key in running:
                self.panel.add(self.app_button(key, self.items[key]))
        self.panel.show_all()
        if self.navigation_key in self.tiles:
            self.tiles[self.navigation_key].get_style_context().add_class("keyboard-selected")
        else:
            self.navigation_key = None
        self.update_clock()
        self.apply_theme()
        self.highlight_active()
        self.queue_position()
        return GLib.SOURCE_REMOVE

    def highlight_active(self, *_):
        active = self.front_window()
        size = self.tile_size()
        for key, button in self.tiles.items():
            style = button.get_style_context()
            selected = active in self.items[key].windows and not active.is_minimized()
            if selected:
                style.add_class("active-app")
            else:
                style.remove_class("active-app")
            self.tile_images[key].set_pixel_size(round(size * 1.15) if selected else size)

    @staticmethod
    def separator():
        return Gtk.Separator(orientation=Gtk.Orientation.VERTICAL)

    def clock_control(self):
        button = Gtk.Button()
        button.set_focus_on_click(False)
        button.set_valign(Gtk.Align.CENTER)
        if self.config["show_clock"]:
            button.get_style_context().add_class("clock-button")
            button.add(self.make_clock())
            button.connect("clicked", self.open_calendar)
        else:
            button.add(Gtk.Image.new_from_icon_name("open-menu-symbolic", Gtk.IconSize.BUTTON))
            button.connect("clicked", lambda anchor: self.clock_menu(anchor, Gtk.get_current_event()))
        title = translate("Clock and Dock Menu") if self.config["show_clock"] else translate("Dock Menu")
        button.set_tooltip_text(
            translate("Calendar · right-click for the menu") if self.config["show_clock"] else title
        )
        button.get_accessible().set_name(title)
        button.connect("button-press-event", self.on_clock_press)
        button.connect("popup-menu", self.clock_menu)
        return button

    def open_calendar(self, button):
        today = datetime.now().astimezone().date()
        calendar = DockCalendar(today)
        self.show_flyout(button, calendar)
        calendar.selected_button.grab_focus()

    def search_control(self):
        icon = Gtk.Image.new_from_icon_name("system-search-symbolic", Gtk.IconSize.BUTTON)
        button = Gtk.Button(image=icon, valign=Gtk.Align.CENTER, focus_on_click=False)
        button.set_size_request(32, 32)
        button.get_accessible().set_name(translate("Launch Application"))
        button.set_tooltip_text(translate("Launch Application · {shortcut}").format(
            shortcut=self.shortcuts.description(SEARCH)))
        button.connect("clicked", self.search_flyout)
        button.connect("enter-notify-event", self.search_hover_enter)
        button.connect("leave-notify-event", self.hover_leave)
        return button

    def search_hover_enter(self, button, event):
        if (event.detail != Gdk.NotifyType.INFERIOR and not self.hover_id and not self.hover_blocked
                and self.hover_available()
                and not (self.flyout or self.menu or self.dialog or self.dragged_pin)):
            self.hover_id = GLib.timeout_add(260, self.search_hover_ready, button, event.time)
        return False

    def hover_leave(self, _button, event):
        if event.detail != Gdk.NotifyType.INFERIOR and self.hover_id:
            GLib.source_remove(self.hover_id)
            self.hover_id = 0
            self.queue_render()
        return False

    def search_hover_ready(self, button, timestamp):
        self.hover_id = 0
        if button.get_mapped() and self.hover_available() and not (self.menu or self.dialog or self.dragged_pin):
            self.search_flyout(button, timestamp)
        else:
            self.queue_render()
        return GLib.SOURCE_REMOVE

    def search_flyout(self, button, timestamp=0):
        if self.flyout and self.flyout_anchor == button:
            return
        self.hover_blocked = True
        apps = ApplicationList(self.catalog.apps.values(), translate("Application name"), self.launch_from_flyout)
        apps.set_size_request(320, -1)
        self.show_flyout(button, apps, timestamp)
        apps.search.grab_focus()
        apps.search_changed()

    def launch_from_flyout(self, desktop_id, timestamp):
        self.flyout.destroy()
        self.launch(desktop_id, timestamp)

    def open_search(self, timestamp):
        if self.dialog:
            self.dialog.present_with_time(timestamp or Gtk.get_current_event_time())
            return
        self.reveal_for_flyout()
        self.search_flyout(self.search_button, timestamp)

    def reveal_for_flyout(self):
        self.manually_hidden = False
        self.edge_revealed = False
        self.reveal_until = GLib.get_monotonic_time() + 450_000
        self.set_compact(False)
        self.update_visibility()

    def show_flyout(self, anchor, widget, timestamp=0, *, focus=True):
        if self.flyout:
            self.flyout.destroy()
        flyout = Gtk.Window(transient_for=self.window, decorated=False, resizable=False,
                            skip_taskbar_hint=True, skip_pager_hint=True)
        flyout.set_type_hint(Gdk.WindowTypeHint.UTILITY)
        flyout.set_keep_above(True)
        flyout.set_focus_on_map(focus)
        flyout.set_title(anchor.get_accessible().get_name())
        flyout.connect("destroy", self.flyout_closed)
        flyout.connect("key-press-event", self.flyout_key)
        flyout.connect("focus-out-event", self.flyout_focus_out)
        flyout.add(widget)
        widget.show_all()
        self.flyout = flyout
        self.flyout_anchor = anchor
        self.position()
        flyout.show()
        self.position()
        if focus:
            flyout.present_with_time(timestamp or Gtk.get_current_event_time())

    def position_flyout(self, monitor, x, y):
        flyout, anchor = self.flyout, self.flyout_anchor
        _, size = flyout.get_preferred_size()
        # A hidden toplevel can report zero requisition, so measure its visible child.
        _, content = flyout.get_child().get_preferred_size()
        width, height = max(size.width, content.width), max(size.height, content.height)
        offset, _ = anchor.translate_coordinates(self.window, 0, 0)
        area = monitor.get_geometry()
        left = x + offset + (anchor.get_allocated_width() - width) // 2
        left = max(area.x, min(left, area.x + area.width - width))
        top = max(area.y, y - height - 6)
        flyout.move(left, top)

    def flyout_key(self, flyout, event):
        picker = self.window_picker()
        if event.keyval == Gdk.KEY_Escape:
            if picker:
                self.dismiss_window_picker(picker, event.time)
            else:
                flyout.destroy()
            return True
        return bool(picker and picker.keyboard and self.on_navigation_key(event))

    def flyout_focus_out(self, flyout, _event):
        picker = self.window_picker()
        # A global shortcut's X11 keyboard grab can briefly take focus from the picker.
        if not (picker and picker.modifiers):
            flyout.destroy()
        return False

    def flyout_closed(self, flyout):
        if self.flyout == flyout:
            self.flyout = None
            self.flyout_anchor = None
            if self.picker_id:
                GLib.source_remove(self.picker_id)
                self.picker_id = 0
        self.queue_render()
        self.queue_compact()

    def on_clock_press(self, anchor, event):
        return self.clock_menu(anchor, event) if event.triggers_context_menu() else False

    def clock_menu(self, anchor, event=None):
        menu = Gtk.Menu()
        self.add_menu_item(menu, translate("Pin Application…"), self.pick_app)
        self.add_menu_item(menu, translate("Window Overview"),
                           lambda: self.toggle_overview(Gtk.get_current_event_time()))
        self.add_menu_item(menu, translate("Settings…"), self.preferences)
        return self.popup_menu_at(menu, anchor, event)

    def make_clock(self):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
        box.set_valign(Gtk.Align.CENTER)
        box.set_margin_start(5)
        box.set_margin_end(5)
        time = Gtk.Label(width_chars=5)
        time.get_style_context().add_class("clock")
        date = Gtk.Label()
        date.get_style_context().add_class("date")
        box.add(time)
        box.add(date)
        self.clock_labels = time, date
        self.update_clock_scale()
        return box

    def update_clock(self):
        if self.clock_labels:
            now = datetime.now().astimezone()
            time, date = self.clock_labels
            time.set_text(now.strftime("%H:%M"))
            date.set_text(format_clock_date(now, short=True))
            time.set_tooltip_text(format_clock_date(now))
        return GLib.SOURCE_CONTINUE

    def app_button(self, key, item, pinned=False):
        button = Gtk.Button()
        button.set_focus_on_click(False)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        box.set_valign(Gtk.Align.CENTER)
        app = self.catalog.app(item.desktop_id) if item.desktop_id else None
        icon = app.get_icon() if app else None
        if not icon and item.windows:
            pixbuf = item.windows[0].get_icon()
            if pixbuf:
                icon = pixbuf
        icon = icon or Gio.ThemedIcon.new("application-x-executable")
        image = Gtk.Image.new_from_gicon(icon, Gtk.IconSize.DIALOG)
        self.tile_images[key] = image
        image_slot = Gtk.Box()
        image_slot.set_size_request(round(self.tile_size() * 1.15), round(self.tile_size() * 1.15))
        image.set_halign(Gtk.Align.CENTER)
        image_slot.set_center_widget(image)
        self.image_slots[key] = image_slot
        box.add(image_slot)
        # Each visible task window has its own dot, wrapped for large groups.
        dots = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        dots.set_halign(Gtk.Align.CENTER)
        if not item.windows:
            dots.get_style_context().add_class("empty-dot")
        for start in range(0, len(item.windows), 6):
            row = Gtk.Box(spacing=2)
            row.set_halign(Gtk.Align.CENTER)
            dots.add(row)
            for _ in item.windows[start:start + 6]:
                dot = Gtk.Box()
                dot.get_style_context().add_class("window-dot")
                row.add(dot)
        box.add(dots)
        button.add(box)
        details = [item.name]
        if key in self.shortcuts.requested:
            details.append(self.shortcuts.description(key))
        if item.windows:
            details.append(translate("Open windows: {count}").format(count=len(item.windows)))
        button.set_tooltip_text("\n".join(details))
        button.get_accessible().set_name(", ".join(details))
        button.connect("clicked", lambda *_: self.open_item(key, Gtk.get_current_event_time()))
        button.connect("button-press-event", self.on_item_press, key)
        button.connect("popup-menu", lambda anchor: self.item_menu(anchor, key))
        if len(item.windows) > 1:
            button.connect("enter-notify-event", self.item_hover_enter, key)
            button.connect("leave-notify-event", self.hover_leave)
        self.tiles[key] = button
        if pinned:
            button.drag_source_set(Gdk.ModifierType.BUTTON1_MASK, PIN_TARGETS, Gdk.DragAction.MOVE)
            button.drag_source_set_icon_gicon(icon)
            button.connect("drag-begin", self.pin_drag_begin, key)
            button.connect("drag-data-get", self.pin_drag_data_get, key)
            button.connect("drag-end", self.pin_drag_end)
        return button

    def make_pin_box(self):
        box = Gtk.Box(spacing=4)
        box.drag_dest_set(Gtk.DestDefaults.MOTION | Gtk.DestDefaults.DROP, PIN_TARGETS, Gdk.DragAction.MOVE)
        box.connect("drag-motion", self.pin_drag_motion)
        box.connect("drag-leave", self.clear_drop_marker)
        box.connect("drag-data-received", self.pin_drop)
        return box

    def pin_drag_begin(self, _button, _context, desktop_id):
        self.dragged_pin = desktop_id
        if self.window_picker():
            self.flyout.destroy()

    def pin_drag_data_get(self, _button, _context, data, _info, _timestamp, desktop_id):
        data.set(data.get_target(), 8, desktop_id.encode("utf-8"))

    def pin_insertion(self, box, x):
        children = box.get_children()
        for index, button in enumerate(children):
            start, _ = button.translate_coordinates(box, 0, 0)
            if x < start + button.get_allocated_width() // 2:
                return index
        return len(children)

    def clear_drop_marker(self, *_):
        if self.drop_marker:
            button, side = self.drop_marker
            button.get_style_context().remove_class(side)
            self.drop_marker = None

    def pin_drag_motion(self, box, _context, x, _y, _time):
        if self.dragged_pin is None:
            return False
        children = box.get_children()
        index = self.pin_insertion(box, x)
        marker = (children[index], "drop-before") if index < len(children) else (children[-1], "drop-after")
        if marker != self.drop_marker:
            self.clear_drop_marker()
            self.drop_marker = marker
            marker[0].get_style_context().add_class(marker[1])
        return False

    def pin_drop(self, box, context, x, _y, data, _info, timestamp):
        pins = self.config["pinned"]
        source = self.dragged_pin
        accepted = source in pins and data.get_data() == source.encode("utf-8")
        if accepted:
            destination = self.pin_insertion(box, x)
            reordered = pins.copy()
            old_index = reordered.index(source)
            reordered.pop(old_index)
            reordered.insert(destination - (old_index < destination), source)
            accepted = reordered == pins or self.change_pins(reordered)
        Gtk.drag_finish(context, accepted, False, timestamp)

    def pin_drag_end(self, *_):
        self.dragged_pin = None
        self.clear_drop_marker()
        self.queue_render()
        self.queue_compact()

    def item_hover_enter(self, button, event, key):
        picker = self.window_picker()
        if (event.detail != Gdk.NotifyType.INFERIOR and not self.hover_id and self.navigation_key is None
                and self.hover_available()
                and not (self.menu or self.dialog or self.dragged_pin)
                and (not self.flyout or (picker and not picker.modifiers and self.flyout_anchor != button))):
            self.hover_id = GLib.timeout_add(260, self.item_hover_ready, button, key, event.time)
        return False

    def item_hover_ready(self, button, key, timestamp):
        self.hover_id = 0
        picker = self.window_picker()
        if (button.get_mapped() and self.hover_available() and self.navigation_key is None
                and not (self.menu or self.dialog or self.dragged_pin)
                and (not self.flyout or (picker and not picker.modifiers))):
            self.open_item(key, timestamp, hover=True)
        self.queue_render()
        return GLib.SOURCE_REMOVE

    def window_picker(self):
        if self.flyout and isinstance(widget := self.flyout.get_child(), WindowPicker):
            return widget
        return None

    def show_window_picker(self, key, item, timestamp, *, keyboard=False, modifiers=None):
        anchor = self.tiles.get(key)
        monitor = self.monitor()
        if anchor is None or monitor is None:
            return
        picker = self.window_picker()
        thumbnails = None
        if self.config["window_preview"] == "thumbnails":
            thumbnails = self.window_thumbnails()
        max_height = min(390, max(100, monitor.get_geometry().height - 110))
        previous_window = picker.previous_window if picker and picker.modifiers else self.front_window()
        picker = WindowPicker(item.windows, item.name, self.choose_window, thumbnails, max_height, modifiers, keyboard)
        if keyboard:
            picker.previous_window = previous_window
        self.show_flyout(anchor, picker, timestamp, focus=bool(modifiers))
        if modifiers or not keyboard:
            self.picker_id = GLib.timeout_add(30, self.check_window_picker, picker)
        return picker

    def check_window_picker(self, picker):
        if picker.modifiers:
            state = self.shortcuts.modifier_state()
            if (state & picker.modifiers) != picker.modifiers:
                row = picker.listbox.get_selected_row()
                self.picker_id = 0
                if row:
                    timestamp = GdkX11.x11_get_server_time(self.window.get_window())
                    self.choose_window(row.window, timestamp)
                else:
                    self.flyout.destroy()
                return GLib.SOURCE_REMOVE
        elif self.pointer_in_picker():
            picker.pointer_left_at = None
        else:
            now = GLib.get_monotonic_time()
            if picker.pointer_left_at is None:
                picker.pointer_left_at = now
            elif now - picker.pointer_left_at >= 250_000:
                self.picker_id = 0
                self.flyout.destroy()
                return GLib.SOURCE_REMOVE
        return GLib.SOURCE_CONTINUE

    def choose_window(self, window, timestamp):
        if self.is_window_visible(window):
            self.minimize_window(window)
        else:
            self.activate_window(window, timestamp)
        self.flyout.destroy()

    def is_window_visible(self, window):
        workspace = self.screen.get_active_workspace()
        if (workspace is None or self.screen.get_showing_desktop()
                or not window.is_visible_on_workspace(workspace)):
            return False

        monitors = cairo.Region()
        for index in range(self.display.get_n_monitors()):
            monitor = self.display.get_monitor(index)
            area = monitor.get_geometry()
            scale = monitor.get_scale_factor()
            monitors.union(cairo.RectangleInt(area.x * scale, area.y * scale,
                                              area.width * scale, area.height * scale))
        visible = cairo.Region(cairo.RectangleInt(*window.get_client_window_geometry()))
        visible.intersect(monitors)

        # Wnck lists windows from bottom to top. Ignore the dock and its own picker.
        for covering in reversed(self.screen.get_windows_stacked()):
            if visible.is_empty():
                break
            if covering == window:
                return True
            if (covering.get_xid() != self.xid and covering.get_pid() != os.getpid()
                    and covering.get_window_type() != Wnck.WindowType.DESKTOP
                    and covering.is_visible_on_workspace(workspace)):
                visible.subtract(cairo.RectangleInt(*covering.get_geometry()))
        return False

    def current_item(self, key):
        # Read current windows here as shortcuts can arrive before an idle redraw.
        items = self.catalog.groups(self.screen.get_windows(), self.config["pinned"], self.xid)
        return items.get(key)

    def open_item(self, key, timestamp, *, shortcut=None, hover=False):
        if item := self.current_item(key):
            if len(item.windows) > 1:
                if self.dialog:
                    self.dialog.present_with_time(timestamp or Gtk.get_current_event_time())
                    return
                picker = self.window_picker()
                if picker and self.flyout_anchor == self.tiles.get(key):
                    if not shortcut:
                        return
                    if picker.modifiers:
                        picker.select_next()
                        return
                if shortcut:
                    self.reveal_for_flyout()
                    modifiers = Gtk.accelerator_parse(shortcut)[1]
                    picker = self.show_window_picker(key, item, timestamp, keyboard=True, modifiers=modifiers)
                    if picker:
                        picker.select_row(0)
                else:
                    self.show_window_picker(key, item, timestamp)
                return
            if hover:
                return
            if shortcut and self.super_peeking:
                self.reveal_until = GLib.get_monotonic_time() + 450_000
            if self.window_picker():
                self.flyout.destroy()
            if item.windows:
                active = self.front_window()
                if active in item.windows and not active.is_minimized():
                    self.minimize_window(active)
                    return
                self.activate_window(item.windows[0], timestamp)
            elif item.desktop_id:
                self.launch(item.desktop_id, timestamp)

    def window_thumbnails(self):
        if self.thumbnails is None:
            self.thumbnails = Thumbnails()
        return self.thumbnails

    def minimize_active(self):
        active = self.screen.get_active_window()
        if active is not None and active.get_xid() != self.xid and active.get_pid() != os.getpid():
            self.minimize_window(active)

    def minimize_window(self, window):
        if not window.is_minimized() and window.get_actions() & Wnck.WindowActions.MINIMIZE:
            self.window_thumbnails().get(window)
            window.minimize()

    def activate_window(self, window, timestamp):
        if self.handle.get_window(window.get_xid()) is None:
            return
        workspace = window.get_workspace()
        if workspace is not None and workspace != self.screen.get_active_workspace():
            workspace.activate(timestamp)
        window.activate(timestamp)

    def launch(self, desktop_id, timestamp):
        app = self.catalog.app(desktop_id)
        if not app:
            self.error(translate("The application is no longer installed."))
            return
        context = self.display.get_app_launch_context()
        context.set_timestamp(timestamp)
        message = translate("Could not launch {app}.").format(app=app.get_display_name())
        try:
            if not app.launch([], context):
                self.error(message)
        except GLib.Error as error:
            self.error(message, str(error))

    def error(self, message, detail=None):
        parent = self.dialog or self.window
        dialog = Gtk.MessageDialog(
            transient_for=parent, modal=True, message_type=Gtk.MessageType.ERROR,
            buttons=Gtk.ButtonsType.NONE, text=message,
        )
        dialog.add_button(translate("Close"), Gtk.ResponseType.CLOSE)
        if detail:
            dialog.format_secondary_text(detail)
        dialog.run()
        dialog.destroy()

    def save(self, key, value):
        try:
            self.config.set(key, value)
        except OSError as error:
            self.error(translate("Could not save settings."), str(error))
            return False
        return True

    def change_pins(self, pinned):
        if not self.save("pinned", pinned):
            return False
        self.shortcuts.sync()
        self.app.queue_render()
        return True

    def pin(self, desktop_id):
        pins = self.config["pinned"]
        if desktop_id not in pins:
            self.change_pins([*pins, desktop_id])

    def move_pin(self, desktop_id, offset):
        pins = self.config["pinned"].copy()
        index = pins.index(desktop_id)
        pins[index], pins[index + offset] = pins[index + offset], pins[index]
        self.change_pins(pins)

    def on_item_press(self, anchor, event, key):
        return self.item_menu(anchor, key, event) if event.triggers_context_menu() else False

    def item_menu(self, anchor, key, event=None):
        item = self.items.get(key)
        if not item:
            return False
        if self.window_picker():
            self.flyout.destroy()
        menu = Gtk.Menu()

        for window in item.windows:
            title = window.get_name() or item.name
            self.add_menu_item(menu, title if len(title) <= 68 else f"{title[:67]}…",
                lambda win=window: self.activate_window(win, Gtk.get_current_event_time()))
        desktop_id = item.desktop_id
        if desktop_id:
            if item.windows:
                menu.append(Gtk.SeparatorMenuItem())
            if self.catalog.app(desktop_id):
                self.add_menu_item(menu, translate("Launch Another Instance") if item.windows else translate("Launch"),
                    lambda: self.launch(desktop_id, Gtk.get_current_event_time()))
            pins = self.config["pinned"]
            if desktop_id in pins:
                index = pins.index(desktop_id)
                if index > 0:
                    self.add_menu_item(menu, translate("Move Left"), lambda: self.move_pin(desktop_id, -1))
                if index + 1 < len(pins):
                    self.add_menu_item(menu, translate("Move Right"), lambda: self.move_pin(desktop_id, 1))
                self.add_menu_item(menu, translate("Unpin"), lambda: self.change_pins([entry for entry in pins if entry != desktop_id]))
            else:
                self.add_menu_item(menu, translate("Pin to Dock"), lambda: self.pin(desktop_id))
        return self.popup_menu_at(menu, anchor, event)

    @staticmethod
    def add_menu_item(menu, label, callback):
        entry = Gtk.MenuItem.new_with_label(label)
        entry.connect("activate", lambda *_: callback())
        menu.append(entry)

    def popup_menu_at(self, menu, anchor, event):
        self.menu = menu
        menu.attach_to_widget(anchor, None)
        menu.connect("deactivate", self.menu_closed)
        menu.show_all()
        menu.popup_at_widget(anchor, Gdk.Gravity.NORTH, Gdk.Gravity.SOUTH, event)
        return True

    def menu_closed(self, menu):
        self.menu = None
        GLib.idle_add(menu.destroy)
        self.queue_render()
        self.queue_compact()

    def open_dialog(self, dialog_type, timestamp=0):
        self.edge_revealed = False
        for dock in self.app.docks.values():
            if dock.dialog:
                dock.dialog.present_with_time(timestamp or Gtk.get_current_event_time())
                return
        self.dialog = dialog_type(self)
        self.dialog.connect("destroy", self.dialog_closed)
        self.dialog.show_all()
        self.dialog.present_with_time(timestamp or Gtk.get_current_event_time())

    def dialog_closed(self, *_):
        self.dialog = None
        self.queue_compact()

    def preferences(self, *_):
        self.open_dialog(Preferences)

    def pick_app(self, *_):
        self.open_dialog(AppPicker)

    def apply_preference(self, key, value):
        if not self.save(key, value):
            return False
        for dock in self.app.docks.values():
            dock.preference_changed(key, value)
        return True

    def preference_changed(self, key, value):
        if key == "background":
            self.glass.configure()
            self.queue_position()
        if key == "fixed_compact":
            if not value:
                # A hidden window does not get another size allocation.
                self.workarea.update(self.output, 0)
                self.pending_bounds.clear()
            self.manually_hidden = False
            self.edge_revealed = False
            self.finish_resize()
            self.set_compact(value)
            self.queue_position()
        if key == "animate_dock":
            self.update_motion_preference()
            return True
        if key == "language":
            set_language(value)
            self.update_clock()
            self.queue_render()
            return True
        self.update_visibility()
        self.apply_theme()
        self.queue_compact()
        self.queue_render()
        return True
