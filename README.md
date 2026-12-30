# xuLauncher

**English** · [Čeština](README.cs.md)

xuLauncher is a GTK dock for Xubuntu and other X11 desktops. It sits at the center of each monitor's bottom edge and gives you quick access to pinned apps, open windows, and application search.

## Install on Xubuntu

Download the `.deb` from the [releases page](https://github.com/Tomas-Fiala/xuLauncher/releases), then run this command in the download directory with the matching version.

```bash
sudo apt install ./xulauncher_0.4.0~beta6_all.deb
```

In an X11 session, open **xuLauncher** from the application menu or run `xulauncher`. The dock requires GTK 3 and libwnck 43 or newer.

## Features

- **Pinned and running apps.** Right-click the clock or dock menu button to pin an app or open settings. Drag pinned icons to reorder them. The first ten pins get number shortcuts. Running apps also appear in the dock.
- **Window selection.** Hover over or click an app icon with several open windows to choose a window from a list or thumbnail previews. Selecting a visible window minimizes it. Selecting a minimized or fully covered window brings it forward. If X11 cannot provide an image, the dock uses the last available preview or the app icon.
- **Application search.** The magnifying glass and **Super+B** open search for installed applications, including unpinned apps. Search matches names regardless of accents. Use the arrow keys to select a result and **Enter** to launch it.
- **Settings → Appearance → Dock Background** offers Classic or Glass at dock or monitor width. Glass blurs a strip of the desktop using XComposite and falls back to a translucent tint when unavailable. Wallpaper changes can take up to 15 seconds to appear.
- **Multiple displays.** Each monitor has its own dock with shared pins and settings. The dock follows changes to the screen layout, including portrait displays. Search and overview shortcuts use the monitor under the pointer when no dock is active. xuGrid uses the remaining work area on each monitor in fixed mode.
- **Always Show Compact Dock** is enabled by default in **Settings → Appearance**. Maximized windows stop above the dock on each monitor. After a move or resize, ordinary windows snap back above the dock and shrink vertically only if necessary. Only the focused app icon grows. Hovering leaves the dock at its compact size.
- **Auto-hide and appearance.** Disable the compact dock option to restore auto-hide. The dock hides when a window overlaps it. Briefly hold the pointer at the center of the bottom edge or hold **Super** to reveal it. Mouse-edge reveal is automatically suspended while a fullscreen application (including borderless fullscreen) has focus. You can also disable **Reveal at Bottom Edge** in **Settings → Appearance**, for example when playing a windowed game. Settings cover always-on-top behavior, compact mode, animation, icon size, and light, dark, or system themes. Click the clock to open the calendar.
- **Language.** English is the default. Choose **Čeština** or **Deutsch** under **Settings → Appearance → Language**. The change takes effect immediately and is saved for the next launch.

## Keyboard controls

| Shortcut | Action |
| --- | --- |
| **Super+Space** | Toggle dock focus. **Esc** returns focus to the app. In auto-hide mode these keys toggle visibility and hide the dock, respectively. |
| **Hold Super** | Temporarily reveal the dock without taking focus. It hides again on release if a window overlaps it and the pointer is outside the dock. |
| **Super+1** to **Super+9**, **Super+0** | Open the corresponding pinned app. For apps with several windows, keep holding **Super** and press the same number to cycle. Release **Super** to confirm. |
| **Left / Right** | Move between app icons when the dock has focus or while holding **Super**. |
| **Up / Down** | **Up** opens the selected app's window picker. In the picker, use either arrow to move between windows. **Down** from the last item closes the picker. |
| **Enter** | Confirm a highlighted window or open the selected app. With the window picker open, releasing **Super** also confirms the highlighted window. Selecting an app with only one window still requires **Enter**. |
| **Super+B** | Open application search. |
| **Super+V** | Show a fullscreen overview of open and minimized windows across workspaces. Select with the arrow keys and **Enter**, or click a window. **Esc** dismisses the overview. |
| **Super+M** | Minimize the active window. |

**Settings → Keyboard Shortcuts** shows which shortcuts the dock registered. You can change the dock toggle and each pinned app's shortcut. If a default combination is taken, the dock tries **Ctrl+Alt+number**, **Ctrl+Alt+Space**, **Ctrl+Alt+B**, **Ctrl+Alt+V**, or **Ctrl+Alt+M** as applicable.

For navigation while holding **Super**, free any conflicting **Super+arrow** shortcuts in Xfce's **Window Manager → Keyboard** settings. You can also focus the dock with **Super+Space** and use the arrow keys on their own. If Xfce assigns **Super** by itself to the application menu, remove that assignment to enable the dock's Super shortcuts and hold-to-reveal behavior.

## Run from source or build the package

```bash
sudo apt install python3-gi python3-cairo python3-xcffib gir1.2-gtk-3.0 gir1.2-wnck-3.0 gir1.2-keybinder-3.0
/usr/bin/python3 -m xulauncher
```

From the project directory, run `sh packaging/build-deb.sh` to build the `.deb` in `dist/`. Preferences are stored in `${XDG_CONFIG_HOME:-~/.config}/xulauncher/config.json`.
