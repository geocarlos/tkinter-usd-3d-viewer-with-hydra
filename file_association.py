"""Per-user Windows Explorer integration: makes USD files open in this viewer
by double-click, from the "Open with" list, and from a right-click entry.

Everything is written under HKEY_CURRENT_USER, so no admin rights are needed.
An extension that already has a default app keeps it: only the right-click
entry and the "Open with" listing are added for it.
"""

import ctypes
import importlib.util
import os
import sys
import winreg

APP_NAME = "Tkinter USD 3D Viewer"
PROG_ID = "TkinterUsdViewer.File"
EXTENSIONS = (".usd", ".usda", ".usdc", ".usdz")

_CLASSES = r"Software\Classes"
_APP_DIR = os.path.dirname(os.path.abspath(__file__))


def launch_command():
    """The command Explorer runs; pythonw.exe avoids a console window."""
    python = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
    if not os.path.exists(python):
        python = sys.executable
    return f'"{python}" "{os.path.join(_APP_DIR, "app.py")}" "%1"'


def _icon_path():
    # Next to app.py when installed, under packaging/ in a source checkout.
    for candidate in ("icon.ico", os.path.join("packaging", "icon.ico")):
        path = os.path.join(_APP_DIR, candidate)
        if os.path.exists(path):
            return path
    return None


def _set(key_path, name, value):
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, key_path) as key:
        winreg.SetValueEx(key, name, 0, winreg.REG_SZ, value)


def _get(root, key_path, name=""):
    try:
        with winreg.OpenKey(root, key_path) as key:
            return winreg.QueryValueEx(key, name)[0]
    except OSError:
        return None


def _delete_value(key_path, name):
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path, 0, winreg.KEY_SET_VALUE) as key:
            winreg.DeleteValue(key, name)
    except OSError:
        pass


def _delete_tree(key_path):
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path) as key:
            children = [winreg.EnumKey(key, i) for i in range(winreg.QueryInfoKey(key)[0])]
    except OSError:
        return
    for child in children:
        _delete_tree(f"{key_path}\\{child}")
    winreg.DeleteKey(winreg.HKEY_CURRENT_USER, key_path)


def _context_menu_key(ext):
    # SystemFileAssociations entries show whatever the default app is.
    return rf"{_CLASSES}\SystemFileAssociations\{ext}\shell\{PROG_ID}"


def _default_handler(ext):
    """The app a double-click opens now: the user's own pick in Windows (which
    outranks everything and can't be set by programs), else the registered one."""
    user_choice = _get(winreg.HKEY_CURRENT_USER,
                       rf"Software\Microsoft\Windows\CurrentVersion\Explorer\FileExts\{ext}\UserChoice",
                       "ProgId")
    return user_choice or _get(winreg.HKEY_CLASSES_ROOT, ext)


def _notify_explorer():
    SHCNE_ASSOCCHANGED = 0x08000000
    ctypes.windll.shell32.SHChangeNotify(SHCNE_ASSOCCHANGED, 0, None, None)


def register():
    """Add the Explorer entries. Returns the extensions whose existing
    default app was left in place."""
    missing = [m for m in ("pxr", "pyopengltk") if importlib.util.find_spec(m) is None]
    if missing:
        raise RuntimeError(f"{sys.executable} can't run the viewer (missing {', '.join(missing)}). "
                           "Run --register with the viewer's own conda environment.")

    command, icon = launch_command(), _icon_path()
    prog_id_key = rf"{_CLASSES}\{PROG_ID}"
    _set(prog_id_key, "", "USD 3D Scene")
    _set(rf"{prog_id_key}\shell\open", "FriendlyAppName", APP_NAME)
    _set(rf"{prog_id_key}\shell\open\command", "", command)
    if icon:
        _set(rf"{prog_id_key}\DefaultIcon", "", icon)

    kept = []
    for ext in EXTENSIONS:
        _set(rf"{_CLASSES}\{ext}\OpenWithProgids", PROG_ID, "")
        menu_key = _context_menu_key(ext)
        _set(menu_key, "MUIVerb", f"Open with {APP_NAME}")
        _set(rf"{menu_key}\command", "", command)
        if icon:
            _set(menu_key, "Icon", icon)

        if not _default_handler(ext):
            _set(rf"{_CLASSES}\{ext}", "", PROG_ID)
        elif _default_handler(ext) != PROG_ID:
            kept.append(ext)
    _notify_explorer()
    return kept


def unregister():
    """Remove only what register() added."""
    for ext in EXTENSIONS:
        ext_key = rf"{_CLASSES}\{ext}"
        _delete_tree(_context_menu_key(ext))
        _delete_value(rf"{ext_key}\OpenWithProgids", PROG_ID)
        if _get(winreg.HKEY_CURRENT_USER, ext_key) == PROG_ID:
            _delete_value(ext_key, "")
    _delete_tree(rf"{_CLASSES}\{PROG_ID}")
    _notify_explorer()
