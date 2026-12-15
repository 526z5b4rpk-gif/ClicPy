"""Accès bas niveau à l'API Win32 via ctypes (aucune dépendance externe).

Fournit la recherche de fenêtres, la mise au premier plan, et la simulation
souris / clavier avec ``SendInput`` (y compris la saisie Unicode, pour les
caractères accentués).
"""

from __future__ import annotations

import ctypes
import sys
import time
from ctypes import wintypes
from dataclasses import dataclass

if sys.platform != "win32":  # pragma: no cover - dépend de l'OS
    raise ImportError("ClicPy ne fonctionne que sous Windows.")

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

# --------------------------------------------------------------------------
# DPI : travailler en pixels physiques, sinon les coordonnées sont fausses
# sur les écrans avec une mise à l'échelle (125 %, 150 %...).
# --------------------------------------------------------------------------
try:
    ctypes.WinDLL("shcore").SetProcessDpiAwareness(2)  # PER_MONITOR_DPI_AWARE
except (OSError, AttributeError):
    try:
        user32.SetProcessDPIAware()
    except AttributeError:
        pass

# --------------------------------------------------------------------------
# Constantes
# --------------------------------------------------------------------------
INPUT_MOUSE = 0
INPUT_KEYBOARD = 1

MOUSEEVENTF_LEFTDOWN = 0x0002
MOUSEEVENTF_LEFTUP = 0x0004
MOUSEEVENTF_RIGHTDOWN = 0x0008
MOUSEEVENTF_RIGHTUP = 0x0010

KEYEVENTF_EXTENDEDKEY = 0x0001
KEYEVENTF_KEYUP = 0x0002
KEYEVENTF_UNICODE = 0x0004

VK_BACK = 0x08
VK_TAB = 0x09
VK_RETURN = 0x0D
VK_SHIFT = 0x10
VK_CONTROL = 0x11
VK_MENU = 0x12  # Alt
VK_ESCAPE = 0x1B
VK_END = 0x23
VK_HOME = 0x24
VK_DELETE = 0x2E

# Touches qui nécessitent le drapeau "extended"
_EXTENDED_KEYS = {VK_DELETE, VK_HOME, VK_END}

SW_RESTORE = 9

ULONG_PTR = ctypes.c_size_t


# --------------------------------------------------------------------------
# Structures SendInput
# --------------------------------------------------------------------------
class MOUSEINPUT(ctypes.Structure):
    _fields_ = [
        ("dx", wintypes.LONG),
        ("dy", wintypes.LONG),
        ("mouseData", wintypes.DWORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ULONG_PTR),
    ]


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [
        ("wVk", wintypes.WORD),
        ("wScan", wintypes.WORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ULONG_PTR),
    ]


class HARDWAREINPUT(ctypes.Structure):
    _fields_ = [
        ("uMsg", wintypes.DWORD),
        ("wParamL", wintypes.WORD),
        ("wParamH", wintypes.WORD),
    ]


class _INPUTUNION(ctypes.Union):
    _fields_ = [("mi", MOUSEINPUT), ("ki", KEYBDINPUT), ("hi", HARDWAREINPUT)]


class INPUT(ctypes.Structure):
    _anonymous_ = ("u",)
    _fields_ = [("type", wintypes.DWORD), ("u", _INPUTUNION)]


# Signatures
user32.SendInput.argtypes = (wintypes.UINT, ctypes.POINTER(INPUT), ctypes.c_int)
user32.SendInput.restype = wintypes.UINT
user32.SetCursorPos.argtypes = (ctypes.c_int, ctypes.c_int)
user32.GetCursorPos.argtypes = (ctypes.POINTER(wintypes.POINT),)
user32.ClientToScreen.argtypes = (wintypes.HWND, ctypes.POINTER(wintypes.POINT))
user32.ScreenToClient.argtypes = (wintypes.HWND, ctypes.POINTER(wintypes.POINT))
user32.GetWindowTextLengthW.argtypes = (wintypes.HWND,)
user32.GetWindowTextW.argtypes = (wintypes.HWND, wintypes.LPWSTR, ctypes.c_int)
user32.IsWindowVisible.argtypes = (wintypes.HWND,)
user32.IsIconic.argtypes = (wintypes.HWND,)
user32.ShowWindow.argtypes = (wintypes.HWND, ctypes.c_int)
user32.SetForegroundWindow.argtypes = (wintypes.HWND,)
user32.GetForegroundWindow.restype = wintypes.HWND
user32.BringWindowToTop.argtypes = (wintypes.HWND,)
user32.GetWindowRect.argtypes = (wintypes.HWND, ctypes.POINTER(wintypes.RECT))

_WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
user32.EnumWindows.argtypes = (_WNDENUMPROC, wintypes.LPARAM)


# --------------------------------------------------------------------------
# Fenêtres
# --------------------------------------------------------------------------
@dataclass
class Window:
    hwnd: int
    title: str

    def __str__(self) -> str:
        return f"[{self.hwnd:#010x}] {self.title}"


def get_window_title(hwnd: int) -> str:
    length = user32.GetWindowTextLengthW(hwnd)
    buf = ctypes.create_unicode_buffer(length + 1)
    user32.GetWindowTextW(hwnd, buf, length + 1)
    return buf.value


def list_windows() -> list[Window]:
    """Liste les fenêtres visibles ayant un titre."""
    windows: list[Window] = []

    def _callback(hwnd, _lparam):
        if user32.IsWindowVisible(hwnd):
            title = get_window_title(hwnd)
            if title:
                windows.append(Window(int(hwnd), title))
        return True

    user32.EnumWindows(_WNDENUMPROC(_callback), 0)
    return windows


def find_window(title: str, exact: bool = False) -> Window:
    """Trouve une fenêtre par son titre (sous-chaîne, insensible à la casse)."""
    wanted = title.casefold()
    for win in list_windows():
        current = win.title.casefold()
        if (current == wanted) if exact else (wanted in current):
            return win
    raise LookupError(f"Aucune fenêtre trouvée pour le titre {title!r}")


def activate_window(hwnd: int, timeout: float = 2.0) -> None:
    """Restaure la fenêtre si besoin et la met au premier plan."""
    if user32.IsIconic(hwnd):
        user32.ShowWindow(hwnd, SW_RESTORE)

    # Windows interdit souvent SetForegroundWindow à un processus qui n'a pas
    # le focus ; un appui simulé sur Alt lève cette restriction.
    _send_key_event(VK_MENU, up=False)
    _send_key_event(VK_MENU, up=True)
    user32.BringWindowToTop(hwnd)
    user32.SetForegroundWindow(hwnd)

    deadline = time.monotonic() + timeout
    while user32.GetForegroundWindow() != hwnd:
        if time.monotonic() > deadline:
            raise RuntimeError(
                "Impossible de mettre la fenêtre au premier plan "
                "(est-elle lancée en administrateur ?)"
            )
        time.sleep(0.05)


def get_foreground_window() -> Window | None:
    hwnd = user32.GetForegroundWindow()
    if not hwnd:
        return None
    return Window(int(hwnd), get_window_title(hwnd))


def client_to_screen(hwnd: int, x: int, y: int) -> tuple[int, int]:
    pt = wintypes.POINT(x, y)
    if not user32.ClientToScreen(hwnd, ctypes.byref(pt)):
        raise ctypes.WinError(ctypes.get_last_error())
    return pt.x, pt.y


def screen_to_client(hwnd: int, x: int, y: int) -> tuple[int, int]:
    pt = wintypes.POINT(x, y)
    if not user32.ScreenToClient(hwnd, ctypes.byref(pt)):
        raise ctypes.WinError(ctypes.get_last_error())
    return pt.x, pt.y


# --------------------------------------------------------------------------
# Envoi d'événements
# --------------------------------------------------------------------------
def _send(*inputs: INPUT) -> None:
    arr = (INPUT * len(inputs))(*inputs)
    sent = user32.SendInput(len(inputs), arr, ctypes.sizeof(INPUT))
    if sent != len(inputs):
        raise ctypes.WinError(ctypes.get_last_error())


def _send_key_event(vk: int, up: bool) -> None:
    flags = KEYEVENTF_KEYUP if up else 0
    if vk in _EXTENDED_KEYS:
        flags |= KEYEVENTF_EXTENDEDKEY
    _send(INPUT(type=INPUT_KEYBOARD, ki=KEYBDINPUT(wVk=vk, dwFlags=flags)))


# --------------------------------------------------------------------------
# Souris
# --------------------------------------------------------------------------
def get_cursor_pos() -> tuple[int, int]:
    pt = wintypes.POINT()
    user32.GetCursorPos(ctypes.byref(pt))
    return pt.x, pt.y


def move_mouse(x: int, y: int) -> None:
    if not user32.SetCursorPos(x, y):
        raise ctypes.WinError(ctypes.get_last_error())


def mouse_click(x: int, y: int, button: str = "left", clicks: int = 1,
                interval: float = 0.05) -> None:
    """Clique aux coordonnées écran (x, y)."""
    if button == "left":
        down, up = MOUSEEVENTF_LEFTDOWN, MOUSEEVENTF_LEFTUP
    elif button == "right":
        down, up = MOUSEEVENTF_RIGHTDOWN, MOUSEEVENTF_RIGHTUP
    else:
        raise ValueError("button doit valoir 'left' ou 'right'")

    move_mouse(x, y)
    time.sleep(0.02)
    for i in range(clicks):
        _send(
            INPUT(type=INPUT_MOUSE, mi=MOUSEINPUT(dwFlags=down)),
            INPUT(type=INPUT_MOUSE, mi=MOUSEINPUT(dwFlags=up)),
        )
        if i < clicks - 1:
            time.sleep(interval)


# --------------------------------------------------------------------------
# Clavier
# --------------------------------------------------------------------------
def press_key(vk: int, times: int = 1, interval: float = 0.0) -> None:
    for _ in range(times):
        _send_key_event(vk, up=False)
        _send_key_event(vk, up=True)
        if interval:
            time.sleep(interval)


def hotkey(*vks: int) -> None:
    """Appuie sur une combinaison de touches, ex. hotkey(VK_CONTROL, ord('A'))."""
    for vk in vks:
        _send_key_event(vk, up=False)
    for vk in reversed(vks):
        _send_key_event(vk, up=True)


def type_unicode(text: str, interval: float = 0.0) -> None:
    """Tape du texte caractère par caractère (Unicode, accents compris)."""
    for ch in text:
        if ch == "\n":
            press_key(VK_RETURN)
        elif ch == "\t":
            press_key(VK_TAB)
        else:
            # Un caractère hors BMP (emoji...) = 2 unités UTF-16
            data = ch.encode("utf-16-le")
            for i in range(0, len(data), 2):
                unit = int.from_bytes(data[i:i + 2], "little")
                _send(
                    INPUT(type=INPUT_KEYBOARD,
                          ki=KEYBDINPUT(wScan=unit, dwFlags=KEYEVENTF_UNICODE)),
                    INPUT(type=INPUT_KEYBOARD,
                          ki=KEYBDINPUT(wScan=unit,
                                        dwFlags=KEYEVENTF_UNICODE | KEYEVENTF_KEYUP)),
                )
        if interval:
            time.sleep(interval)
