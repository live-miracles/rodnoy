"""Lets only one rodnoy run at a time: two would fight over the GPU and the SRT port."""

import sys

# The installer looks for this name too, to tell whether rodnoy is running.
_NAME = "rodnoy"
_ALREADY_EXISTS = 183


def claim() -> bool:
    """Whether this is the only rodnoy. If not, the window of the other one comes to the front."""
    if sys.platform != "win32":
        return True
    import ctypes

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    # Held until this program ends.
    kernel32.CreateMutexW(None, False, _NAME)
    if ctypes.get_last_error() != _ALREADY_EXISTS:
        return True
    _show_other_window()
    return False


def _show_other_window() -> None:
    if sys.platform != "win32":
        return
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.WinDLL("user32")
    restore = 9

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def show_if_rodnoy(window: int, _: int) -> bool:
        title = ctypes.create_unicode_buffer(64)
        user32.GetWindowTextW(wintypes.HWND(window), title, 64)
        if not title.value.startswith("rodnoy "):
            return True
        user32.ShowWindow(wintypes.HWND(window), restore)
        user32.SetForegroundWindow(wintypes.HWND(window))
        return False

    user32.EnumWindows(show_if_rodnoy, 0)
