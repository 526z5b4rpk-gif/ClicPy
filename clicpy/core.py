"""High-level API: click a field, clear it, type a value."""

from __future__ import annotations

import time

from . import winapi as w
from .constants import CLEAR_MODES, TYPE_METHODS


def click(window: str | int | None, x: int, y: int, *, relative: bool = True,
          button: str = "left", clicks: int = 1) -> None:
    """Click at (x, y).

    ``window``: window title (or part of it), its handle, or None.
    ``relative``: if True, (x, y) is relative to the window's client area
    (still valid if the window is moved); otherwise screen coordinates.
    """
    hwnd = _resolve(window)
    activation_error = None
    if hwnd is not None:
        try:
            w.activate_window(hwnd)
        except w.ForegroundError as exc:
            activation_error = exc
        if relative:
            x, y = w.client_to_screen(hwnd, x, y)
    elif relative:
        raise ValueError("Relative coordinates require a window")

    if activation_error is not None:
        # Last resort: Windows always lets a mouse click activate a window.
        # Only click if the point is really on the target window (and not on
        # another window lying on top of it).
        under = w.window_at(x, y)
        if not w.same_window_family(under, hwnd):
            raise w.ForegroundError(
                f"{activation_error}\n  The point ({x}, {y}) is covered by "
                "another window: bring the target window to the front "
                "and try again."
            )
    w.mouse_click(x, y, button=button, clicks=clicks)
    if activation_error is not None and not w._wait_foreground(hwnd, 1.0):
        raise activation_error


def clear_field(mode: str = "ctrl-a", backspaces: int = 50) -> None:
    """Clear the field that has the focus.

    - ``ctrl-a``    : Ctrl+A then Delete (most common case)
    - ``home-end``  : Home, Shift+End, Delete (fields where Ctrl+A selects the whole screen)
    - ``backspace`` : End then ``backspaces`` presses of Backspace
    - ``none``      : clear nothing
    """
    if mode == "ctrl-a":
        w.hotkey(w.VK_CONTROL, ord("A"))
        w.press_key(w.VK_DELETE)
    elif mode == "home-end":
        w.press_key(w.VK_HOME)
        w.hotkey(w.VK_SHIFT, w.VK_END)
        w.press_key(w.VK_DELETE)
    elif mode == "backspace":
        w.press_key(w.VK_END)
        w.press_key(w.VK_BACK, times=backspaces)
    elif mode == "none":
        return
    else:
        raise ValueError(f"Unknown clear mode: {mode!r} (choices: {CLEAR_MODES})")


def write(text: str, interval: float = 0.0, method: str = "unicode") -> None:
    """Type ``text`` into the control that has the focus.

    - ``unicode`` : Unicode typing, any character, keyboard-layout independent (default)
    - ``keys``    : real keys for the keyboard layout (Java, Citrix, RDP...)
    - ``paste``   : paste through the clipboard (fast, long texts)
    """
    if method == "unicode":
        w.type_unicode(text, interval=interval)
    elif method == "keys":
        w.type_keys(text, interval=interval)
    elif method == "paste":
        w.paste_text(text)
    else:
        raise ValueError(f"Unknown typing method: {method!r} (choices: {TYPE_METHODS})")


def fill_field(window: str | int | None, x: int, y: int, value: str, *,
               relative: bool = True, clear: str = "ctrl-a",
               enter: bool = False, tab: bool = False,
               delay: float = 0.1, interval: float = 0.0,
               method: str = "unicode") -> None:
    """Chain: click the field -> clear it -> type ``value``.

    ``enter`` / ``tab``: press Enter / Tab after typing.
    ``delay``: pause (s) between steps, to let the application react.
    ``interval``: pause (s) between typed characters.
    ``method``: ``unicode``, ``keys`` or ``paste`` (see :func:`write`).
    """
    if method not in TYPE_METHODS:
        raise ValueError(f"Unknown typing method: {method!r} (choices: {TYPE_METHODS})")
    if clear not in CLEAR_MODES:
        raise ValueError(f"Unknown clear mode: {clear!r} (choices: {CLEAR_MODES})")
    click(window, x, y, relative=relative)
    time.sleep(delay)
    clear_field(clear)
    time.sleep(delay)
    write(value, interval=interval, method=method)
    if enter:
        time.sleep(delay)
        w.press_key(w.VK_RETURN)
    if tab:
        time.sleep(delay)
        w.press_key(w.VK_TAB)


def _resolve(window: str | int | None) -> int | None:
    if window is None:
        return None
    if isinstance(window, int):
        return window
    return w.find_window(window).hwnd
