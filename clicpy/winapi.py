"""Accès bas niveau à l'API Win32 via ctypes (aucune dépendance externe).

Fournit la recherche de fenêtres, la mise au premier plan, et la simulation
souris / clavier avec ``SendInput`` (y compris la saisie Unicode, pour les
caractères accentués).
"""

from __future__ import annotations

import ctypes
import os
import sys
import time
from ctypes import wintypes
from dataclasses import dataclass

if sys.platform != "win32":  # pragma: no cover - dépend de l'OS
    raise ImportError("ClicPy ne fonctionne que sous Windows.")

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)
shell32 = ctypes.WinDLL("shell32", use_last_error=True)
try:
    dwmapi = ctypes.WinDLL("dwmapi")
except OSError:  # très anciens Windows
    dwmapi = None

# --------------------------------------------------------------------------
# DPI : travailler en pixels physiques, sinon les coordonnées sont fausses
# sur les écrans avec une mise à l'échelle (125 %, 150 %...).
# --------------------------------------------------------------------------
def _enable_dpi_awareness() -> None:
    # Windows 10 (1703+) / 11 : Per-Monitor v2
    try:
        user32.SetProcessDpiAwarenessContext.argtypes = (ctypes.c_void_p,)
        if user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4)):
            return
    except AttributeError:
        pass
    # Windows 8.1 : Per-Monitor
    try:
        if ctypes.WinDLL("shcore").SetProcessDpiAwareness(2) == 0:
            return
    except (OSError, AttributeError):
        pass
    # Windows Vista / 7
    try:
        user32.SetProcessDPIAware()
    except AttributeError:
        pass


_enable_dpi_awareness()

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

VK_INSERT = 0x2D
VK_LEFT, VK_UP, VK_RIGHT, VK_DOWN = 0x25, 0x26, 0x27, 0x28
VK_PRIOR, VK_NEXT = 0x21, 0x22  # Page préc. / Page suiv.

# Touches qui nécessitent le drapeau "extended"
_EXTENDED_KEYS = {VK_DELETE, VK_INSERT, VK_HOME, VK_END, VK_PRIOR, VK_NEXT,
                  VK_LEFT, VK_UP, VK_RIGHT, VK_DOWN}

MAPVK_VK_TO_VSC = 0

CF_UNICODETEXT = 13
GMEM_MOVEABLE = 0x0002

PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
TOKEN_QUERY = 0x0008
TOKEN_ELEVATION_CLASS = 20  # TokenElevation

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

user32.MapVirtualKeyW.argtypes = (wintypes.UINT, wintypes.UINT)
user32.MapVirtualKeyW.restype = wintypes.UINT
user32.VkKeyScanExW.argtypes = (wintypes.WCHAR, wintypes.HKL)
user32.VkKeyScanExW.restype = ctypes.c_short
user32.GetKeyboardLayout.argtypes = (wintypes.DWORD,)
user32.GetKeyboardLayout.restype = wintypes.HKL
user32.GetWindowThreadProcessId.argtypes = (wintypes.HWND, ctypes.POINTER(wintypes.DWORD))
user32.GetWindowThreadProcessId.restype = wintypes.DWORD
user32.AttachThreadInput.argtypes = (wintypes.DWORD, wintypes.DWORD, wintypes.BOOL)
user32.OpenClipboard.argtypes = (wintypes.HWND,)
user32.GetClipboardData.argtypes = (wintypes.UINT,)
user32.GetClipboardData.restype = wintypes.HANDLE
user32.SetClipboardData.argtypes = (wintypes.UINT, wintypes.HANDLE)
user32.SetClipboardData.restype = wintypes.HANDLE
user32.IsClipboardFormatAvailable.argtypes = (wintypes.UINT,)
kernel32.GetCurrentThreadId.restype = wintypes.DWORD
kernel32.GlobalAlloc.argtypes = (wintypes.UINT, ctypes.c_size_t)
kernel32.GlobalAlloc.restype = wintypes.HGLOBAL
kernel32.GlobalLock.argtypes = (wintypes.HGLOBAL,)
kernel32.GlobalLock.restype = ctypes.c_void_p
kernel32.GlobalUnlock.argtypes = (wintypes.HGLOBAL,)
kernel32.GlobalFree.argtypes = (wintypes.HGLOBAL,)
kernel32.GlobalFree.restype = wintypes.HGLOBAL
kernel32.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
kernel32.OpenProcess.restype = wintypes.HANDLE
kernel32.CloseHandle.argtypes = (wintypes.HANDLE,)
advapi32.OpenProcessToken.argtypes = (wintypes.HANDLE, wintypes.DWORD,
                                      ctypes.POINTER(wintypes.HANDLE))
advapi32.GetTokenInformation.argtypes = (wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p,
                                         wintypes.DWORD, ctypes.POINTER(wintypes.DWORD))

user32.GetAsyncKeyState.argtypes = (ctypes.c_int,)
user32.GetAsyncKeyState.restype = ctypes.c_short
user32.WindowFromPoint.argtypes = (wintypes.POINT,)
user32.WindowFromPoint.restype = wintypes.HWND
user32.GetAncestor.argtypes = (wintypes.HWND, wintypes.UINT)
user32.GetAncestor.restype = wintypes.HWND
user32.SwitchToThisWindow.argtypes = (wintypes.HWND, wintypes.BOOL)
user32.SwitchToThisWindow.restype = None
user32.IsWindow.argtypes = (wintypes.HWND,)
kernel32.GetConsoleWindow.restype = wintypes.HWND
kernel32.QueryFullProcessImageNameW.argtypes = (wintypes.HANDLE, wintypes.DWORD,
                                                wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD))
if dwmapi is not None:
    dwmapi.DwmGetWindowAttribute.argtypes = (wintypes.HWND, wintypes.DWORD,
                                             ctypes.c_void_p, wintypes.DWORD)
    dwmapi.DwmGetWindowAttribute.restype = ctypes.c_long

GA_ROOT = 2
GA_ROOTOWNER = 3
DWMWA_CLOAKED = 14

_WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
user32.EnumWindows.argtypes = (_WNDENUMPROC, wintypes.LPARAM)


# --------------------------------------------------------------------------
# Fenêtres
# --------------------------------------------------------------------------
class ForegroundError(RuntimeError):
    """La fenêtre n'a pas pu être mise au premier plan."""


@dataclass
class Window:
    hwnd: int
    title: str
    pid: int = 0

    @property
    def process(self) -> str:
        return process_name(self.pid)

    def __str__(self) -> str:
        return f"[{self.hwnd:#010x}] ({self.process}) {self.title}"


def get_window_title(hwnd: int) -> str:
    length = user32.GetWindowTextLengthW(hwnd)
    buf = ctypes.create_unicode_buffer(length + 1)
    user32.GetWindowTextW(hwnd, buf, length + 1)
    return buf.value


def window_pid(hwnd: int) -> int:
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return pid.value


def process_name(pid: int) -> str:
    hproc = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not hproc:
        return "?"
    try:
        buf = ctypes.create_unicode_buffer(1024)
        size = wintypes.DWORD(len(buf))
        if kernel32.QueryFullProcessImageNameW(hproc, 0, buf, ctypes.byref(size)):
            return buf.value.rsplit("\\", 1)[-1]
        return "?"
    finally:
        kernel32.CloseHandle(hproc)


def is_cloaked(hwnd: int) -> bool:
    """Fenêtre « visible » mais masquée par Windows 10/11 (appli suspendue,
    autre bureau virtuel...) : impossible de la mettre au premier plan."""
    if dwmapi is None:
        return False
    val = wintypes.DWORD()
    try:
        hr = dwmapi.DwmGetWindowAttribute(hwnd, DWMWA_CLOAKED, ctypes.byref(val),
                                          ctypes.sizeof(val))
    except AttributeError:
        return False
    return hr == 0 and val.value != 0


def list_windows(include_hidden: bool = False) -> list[Window]:
    """Liste les fenêtres visibles ayant un titre (dans l'ordre d'empilement)."""
    windows: list[Window] = []

    def _callback(hwnd, _lparam):
        if user32.IsWindowVisible(hwnd) and (include_hidden or not is_cloaked(hwnd)):
            title = get_window_title(hwnd)
            if title:
                windows.append(Window(int(hwnd), title, window_pid(hwnd)))
        return True

    user32.EnumWindows(_WNDENUMPROC(_callback), 0)
    return windows


def _own_console_windows() -> set[int]:
    """Fenêtre de l'invite de commandes qui lance ClicPy : son titre contient
    la ligne de commande, donc le titre recherché. Il ne faut pas la viser."""
    own = set()
    console = kernel32.GetConsoleWindow()
    if console:
        own.add(int(console))
    return own


def find_window(title: str, exact: bool = False) -> Window:
    """Trouve une fenêtre par son titre (insensible à la casse).

    Priorité au titre exact, puis au titre qui contient ``title``. La fenêtre
    de la console qui exécute ClicPy est ignorée.
    """
    wanted = title.casefold()
    own = _own_console_windows()
    candidates = [win for win in list_windows() if win.hwnd not in own]

    for win in candidates:
        if win.title.casefold() == wanted:
            return win
    if not exact:
        partial = [win for win in candidates if wanted in win.title.casefold()]
        # Écarte les consoles dont le titre est la commande ClicPy elle-même
        if "clicpy" not in wanted:
            partial = [win for win in partial if "clicpy" not in win.title.casefold()]
        if partial:
            return partial[0]

    hidden = [win for win in list_windows(include_hidden=True)
              if is_cloaked(win.hwnd) and wanted in win.title.casefold()]
    if hidden:
        raise LookupError(
            f"La fenêtre {hidden[0].title!r} existe mais Windows la masque "
            "(application en veille ou sur un autre bureau virtuel). "
            "Affichez-la à l'écran puis réessayez."
        )
    raise LookupError(f"Aucune fenêtre trouvée pour le titre {title!r} "
                      "(voir : python -m clicpy list)")


def same_window_family(a: int, b: int) -> bool:
    """Vrai si a et b sont la même fenêtre, ou si l'une appartient à l'autre
    (boîte de dialogue, fenêtre propriétaire cachée Java/Delphi...)."""
    if not a or not b:
        return False
    if a == b:
        return True
    return user32.GetAncestor(a, GA_ROOTOWNER) == user32.GetAncestor(b, GA_ROOTOWNER)


def is_target_foreground(hwnd: int) -> bool:
    """Vrai si la fenêtre active est la cible ou l'une de ses fenêtres liées."""
    return same_window_family(_foreground(), hwnd)


GWL_EXSTYLE = -20
WS_EX_NOACTIVATE = 0x08000000
# GetWindowLongPtrW n'existe qu'en 64 bits ; en 32 bits c'est GetWindowLongW
_get_window_long = getattr(user32, "GetWindowLongPtrW", None) or user32.GetWindowLongW
_set_window_long = getattr(user32, "SetWindowLongPtrW", None) or user32.SetWindowLongW
_get_window_long.argtypes = (wintypes.HWND, ctypes.c_int)
_get_window_long.restype = ctypes.c_ssize_t
_set_window_long.argtypes = (wintypes.HWND, ctypes.c_int, ctypes.c_ssize_t)
_set_window_long.restype = ctypes.c_ssize_t


def set_no_activate(hwnd: int, enable: bool = True) -> None:
    """Fenêtre « non activable » : cliquer dessus ne retire pas le focus à
    l'application active (comme le clavier visuel de Windows)."""
    style = _get_window_long(hwnd, GWL_EXSTYLE)
    style = (style | WS_EX_NOACTIVATE) if enable else (style & ~WS_EX_NOACTIVATE)
    _set_window_long(hwnd, GWL_EXSTYLE, style)


def is_no_activate(hwnd: int) -> bool:
    return bool(_get_window_long(hwnd, GWL_EXSTYLE) & WS_EX_NOACTIVATE)


MONITOR_DEFAULTTONULL = 0
SPI_GETWORKAREA = 0x0030
SWP_NOSIZE, SWP_NOZORDER, SWP_NOACTIVATE = 0x0001, 0x0004, 0x0010
user32.MonitorFromPoint.argtypes = (wintypes.POINT, wintypes.DWORD)
user32.MonitorFromPoint.restype = wintypes.HMONITOR
user32.SystemParametersInfoW.argtypes = (wintypes.UINT, wintypes.UINT, ctypes.c_void_p,
                                         wintypes.UINT)
user32.SetWindowPos.argtypes = (wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int,
                                ctypes.c_int, ctypes.c_int, wintypes.UINT)


def point_on_screen(x: int, y: int) -> bool:
    """Vrai si le point est sur l'un des écrans actuellement branchés."""
    return bool(user32.MonitorFromPoint(wintypes.POINT(x, y), MONITOR_DEFAULTTONULL))


def work_area() -> tuple[int, int, int, int]:
    """Zone utile de l'écran principal (sans la barre des tâches)."""
    rect = wintypes.RECT()
    if user32.SystemParametersInfoW(SPI_GETWORKAREA, 0, ctypes.byref(rect), 0):
        return rect.left, rect.top, rect.right, rect.bottom
    return 0, 0, user32.GetSystemMetrics(0), user32.GetSystemMetrics(1)


def move_window(hwnd: int, x: int, y: int) -> None:
    user32.SetWindowPos(hwnd, None, x, y, 0, 0, SWP_NOSIZE | SWP_NOZORDER | SWP_NOACTIVATE)


def root_window(hwnd: int) -> int:
    return user32.GetAncestor(hwnd, GA_ROOT) or hwnd


def is_key_down(vk: int) -> bool:
    """État physique (ou simulé) d'une touche, où que soit le focus."""
    return bool(user32.GetAsyncKeyState(vk) & 0x8000)


def key_state(vk: int) -> tuple[bool, bool]:
    """(enfoncée maintenant, appuyée depuis la dernière lecture).

    Le second indicateur rattrape les appuis très brefs survenus entre deux
    lectures (frappes simulées, appuis rapides).
    """
    state = user32.GetAsyncKeyState(vk)
    return bool(state & 0x8000), bool(state & 1)


def window_info(hwnd: int) -> Window:
    return Window(int(hwnd), get_window_title(hwnd), window_pid(hwnd))


def window_at(x: int, y: int) -> int:
    """Fenêtre principale située sous le point écran (x, y)."""
    child = user32.WindowFromPoint(wintypes.POINT(x, y))
    if not child:
        return 0
    return user32.GetAncestor(child, GA_ROOT) or 0


def activate_window(hwnd: int, timeout: float = 3.0) -> None:
    """Restaure la fenêtre si besoin et la met au premier plan."""
    if not user32.IsWindow(hwnd):
        raise LookupError("La fenêtre n'existe plus (fermée entre-temps ?)")
    check_not_elevated(hwnd)
    if user32.IsIconic(hwnd):
        user32.ShowWindow(hwnd, SW_RESTORE)
    if is_target_foreground(hwnd):
        return
    step = timeout / 3

    # 1er essai : Windows interdit souvent SetForegroundWindow à un processus
    # qui n'a pas le focus ; un appui simulé sur Alt lève cette restriction.
    _send_key_event(VK_MENU, up=False)
    _send_key_event(VK_MENU, up=True)
    user32.BringWindowToTop(hwnd)
    user32.SetForegroundWindow(hwnd)
    if _wait_foreground(hwnd, step):
        return

    # 2e essai : s'attacher à la file d'entrée de la fenêtre active.
    fg_thread = user32.GetWindowThreadProcessId(_foreground(), None)
    me = kernel32.GetCurrentThreadId()
    attached = fg_thread and fg_thread != me and user32.AttachThreadInput(me, fg_thread, True)
    try:
        user32.BringWindowToTop(hwnd)
        user32.SetForegroundWindow(hwnd)
    finally:
        if attached:
            user32.AttachThreadInput(me, fg_thread, False)
    if _wait_foreground(hwnd, step):
        return

    # 3e essai : la fonction utilisée par Alt+Tab.
    user32.SwitchToThisWindow(hwnd, True)
    if _wait_foreground(hwnd, step):
        return

    fg = _foreground()
    raise ForegroundError(
        "Impossible de mettre la fenêtre au premier plan.\n"
        f"  Fenêtre visée : {Window(hwnd, get_window_title(hwnd), window_pid(hwnd))}\n"
        f"  Fenêtre active : "
        f"{Window(fg, get_window_title(fg), window_pid(fg)) if fg else 'aucune'}"
    )


def _foreground() -> int:
    return user32.GetForegroundWindow() or 0


def _wait_foreground(hwnd: int, timeout: float) -> bool:
    deadline = time.monotonic() + timeout
    while not is_target_foreground(hwnd):
        if time.monotonic() > deadline:
            return False
        time.sleep(0.05)
    return True


# --------------------------------------------------------------------------
# Droits administrateur (UIPI)
# --------------------------------------------------------------------------
def is_current_process_elevated() -> bool:
    try:
        return bool(shell32.IsUserAnAdmin())
    except AttributeError:
        return False


ERROR_ACCESS_DENIED = 5


def is_window_elevated(hwnd: int) -> bool | None:
    """True si le processus de la fenêtre tourne en administrateur.

    Un processus non-administrateur n'a pas le droit de lire le jeton d'un
    processus élevé : un « accès refusé » est donc lui aussi interprété comme
    « élevé ». Renvoie None si on ne peut pas conclure.
    """
    hproc = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, window_pid(hwnd))
    if not hproc:
        return True if ctypes.get_last_error() == ERROR_ACCESS_DENIED else None
    try:
        token = wintypes.HANDLE()
        if not advapi32.OpenProcessToken(hproc, TOKEN_QUERY, ctypes.byref(token)):
            return True if ctypes.get_last_error() == ERROR_ACCESS_DENIED else None
        try:
            elevated = wintypes.DWORD()
            size = wintypes.DWORD()
            if not advapi32.GetTokenInformation(token, TOKEN_ELEVATION_CLASS,
                                                ctypes.byref(elevated),
                                                ctypes.sizeof(elevated), ctypes.byref(size)):
                return None
            return bool(elevated.value)
        finally:
            kernel32.CloseHandle(token)
    finally:
        kernel32.CloseHandle(hproc)


def check_not_elevated(hwnd: int) -> None:
    """Lève PermissionError si la cible est en administrateur et pas nous.

    Dans ce cas Windows (UIPI) ignore silencieusement les clics et frappes
    simulés : mieux vaut une erreur claire qu'une saisie qui ne fait rien.
    Désactivable avec la variable d'environnement CLICPY_SKIP_ADMIN_CHECK=1.
    """
    if os.environ.get("CLICPY_SKIP_ADMIN_CHECK") == "1":
        return
    if is_current_process_elevated():
        return
    if is_window_elevated(hwnd):
        raise PermissionError(
            "La fenêtre cible est lancée en administrateur : Windows bloque "
            "les clics et frappes simulés. Relancez ClicPy en administrateur "
            "(clic droit sur l'invite de commandes > Exécuter en tant qu'administrateur)."
        )


def get_foreground_window() -> Window | None:
    hwnd = user32.GetForegroundWindow()
    if not hwnd:
        return None
    return Window(int(hwnd), get_window_title(hwnd), window_pid(hwnd))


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
    # Le code de scan est lu par certaines applis (jeux, RDP, Citrix...).
    scan = user32.MapVirtualKeyW(vk, MAPVK_VK_TO_VSC) & 0xFF
    _send(INPUT(type=INPUT_KEYBOARD, ki=KEYBDINPUT(wVk=vk, wScan=scan, dwFlags=flags)))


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


def _type_unicode_char(ch: str) -> None:
    # Un caractère hors BMP (emoji...) = 2 unités UTF-16
    data = ch.encode("utf-16-le")
    for i in range(0, len(data), 2):
        unit = int.from_bytes(data[i:i + 2], "little")
        _send(
            INPUT(type=INPUT_KEYBOARD,
                  ki=KEYBDINPUT(wScan=unit, dwFlags=KEYEVENTF_UNICODE)),
            INPUT(type=INPUT_KEYBOARD,
                  ki=KEYBDINPUT(wScan=unit, dwFlags=KEYEVENTF_UNICODE | KEYEVENTF_KEYUP)),
        )


def type_unicode(text: str, interval: float = 0.0) -> None:
    """Tape du texte en Unicode (méthode par défaut).

    Indépendant de la disposition du clavier, accepte tous les caractères.
    """
    for ch in text:
        if ch == "\n":
            press_key(VK_RETURN)
        elif ch == "\t":
            press_key(VK_TAB)
        else:
            _type_unicode_char(ch)
        if interval:
            time.sleep(interval)


def _target_keyboard_layout() -> int:
    """Disposition clavier de la fenêtre active (AZERTY, QWERTY...)."""
    thread = user32.GetWindowThreadProcessId(_foreground(), None)
    return user32.GetKeyboardLayout(thread)


def type_keys(text: str, interval: float = 0.0) -> None:
    """Tape du texte en simulant les vraies touches du clavier.

    Pour les applis qui ignorent la saisie Unicode (Java, anciens logiciels,
    Citrix, bureau à distance...). Utilise la disposition clavier de la fenêtre
    active (Maj, Ctrl, AltGr gérés). Un caractère qui n'existe pas sur le
    clavier (ex. « ê » en AZERTY, qui demande une touche morte) est envoyé en
    Unicode.
    """
    hkl = _target_keyboard_layout()
    for ch in text:
        if ch == "\n":
            press_key(VK_RETURN)
        elif ch == "\t":
            press_key(VK_TAB)
        else:
            res = user32.VkKeyScanExW(ch, hkl) if len(ch.encode("utf-16-le")) == 2 else -1
            if res == -1 or (res & 0xFF) == 0xFF:
                _type_unicode_char(ch)
            else:
                vk, shift = res & 0xFF, (res >> 8) & 0xFF
                mods = []
                if shift & 1:
                    mods.append(VK_SHIFT)
                if shift & 2:
                    mods.append(VK_CONTROL)
                if shift & 4:
                    mods.append(VK_MENU)  # Ctrl+Alt = AltGr
                hotkey(*mods, vk)
        if interval:
            time.sleep(interval)


# --------------------------------------------------------------------------
# Presse-papiers
# --------------------------------------------------------------------------
class _Clipboard:
    def __init__(self, timeout: float = 2.0):
        self.timeout = timeout

    def __enter__(self):
        # Le presse-papiers peut être verrouillé un instant par une autre appli
        deadline = time.monotonic() + self.timeout
        while not user32.OpenClipboard(None):
            if time.monotonic() > deadline:
                raise ctypes.WinError(ctypes.get_last_error())
            time.sleep(0.02)
        return self

    def __exit__(self, *exc):
        user32.CloseClipboard()


def get_clipboard_text() -> str | None:
    with _Clipboard():
        if not user32.IsClipboardFormatAvailable(CF_UNICODETEXT):
            return None
        handle = user32.GetClipboardData(CF_UNICODETEXT)
        if not handle:
            return None
        ptr = kernel32.GlobalLock(handle)
        if not ptr:
            return None
        try:
            return ctypes.wstring_at(ptr)
        finally:
            kernel32.GlobalUnlock(handle)


def set_clipboard_text(text: str) -> None:
    data = (text + "\0").encode("utf-16-le")
    with _Clipboard():
        user32.EmptyClipboard()
        handle = kernel32.GlobalAlloc(GMEM_MOVEABLE, len(data))
        if not handle:
            raise ctypes.WinError(ctypes.get_last_error())
        ptr = kernel32.GlobalLock(handle)
        ctypes.memmove(ptr, data, len(data))
        kernel32.GlobalUnlock(handle)
        if not user32.SetClipboardData(CF_UNICODETEXT, handle):
            kernel32.GlobalFree(handle)
            raise ctypes.WinError(ctypes.get_last_error())


def paste_text(text: str, restore: bool = True, settle: float = 0.15) -> None:
    """Colle ``text`` via le presse-papiers (Ctrl+V).

    Le plus rapide pour les longs textes, et fonctionne dans les applis qui
    refusent la frappe simulée. Le contenu texte précédent du presse-papiers
    est restauré ensuite si ``restore`` est vrai.
    """
    previous = get_clipboard_text() if restore else None
    set_clipboard_text(text)
    hotkey(VK_CONTROL, ord("V"))
    time.sleep(settle)  # laisser l'appli lire le presse-papiers
    if restore and previous is not None:
        set_clipboard_text(previous)
