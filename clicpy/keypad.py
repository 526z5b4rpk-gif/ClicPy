"""Virtual numeric touch keypad, as small as possible.

Tap the field in the application, then the keys: the digits go straight into
that field. The keypad window never takes the focus (like the Windows
on-screen keyboard).

    7 8 9 ⌫
    4 5 6 C        ⌫ : delete one character (hold to repeat)
    1 2 3 ⏎        C : clear the whole field
    0 , −          ⏎ : Enter

    +0,001 +0,01 +0,1  ⟳    increment buttons: add or subtract a step to the
    −0,001 −0,01 −0,1       number in the field; the steps follow its decimals
                            (1,234 -> 0,001 0,01 0,1; 1234 -> 1 10 100);
                            ⟳ reads the field again to update them

Long press or right-click: decimal separator, size, typing method, always on
top, quit.

Launch: ``python -m clicpy keypad``
"""

from __future__ import annotations

import json
import os
import re
import sys
import time
import tkinter as tk
import traceback
from decimal import Decimal, InvalidOperation

WINDOWS = sys.platform == "win32"
if WINDOWS:
    from . import winapi as w
    from .core import clear_field, write

SIZES = {"small": 40, "medium": 52, "large": 68}  # side of a key, in pixels
DEFAULTS = {"separator": ",", "size": "medium", "method": "unicode", "topmost": True,
            "position": None, "increments": True, "decimals": 3}
STEPS = 3  # increment buttons per row: 10^-d, 10^-d+1, 10^-d+2

# (label, action, row, column, height in rows)
LAYOUT = [
    ("7", "7", 0, 0, 1), ("8", "8", 0, 1, 1), ("9", "9", 0, 2, 1), ("⌫", "back", 0, 3, 1),
    ("4", "4", 1, 0, 1), ("5", "5", 1, 1, 1), ("6", "6", 1, 2, 1), ("C", "clear", 1, 3, 1),
    ("1", "1", 2, 0, 1), ("2", "2", 2, 1, 1), ("3", "3", 2, 2, 1), ("⏎", "enter", 2, 3, 2),
    ("0", "0", 3, 0, 1), (",", "sep", 3, 1, 1), ("−", "-", 3, 2, 1),
]
COLORS = {  # background, pressed background, text
    "digit": ("#f4f4f4", "#d0d0d0", "#111111"),
    "func": ("#dcdcdc", "#b8b8b8", "#111111"),
    "clear": ("#f3d6d6", "#e0b0b0", "#8a1010"),
    "enter": ("#2f6fb3", "#1f4f86", "#ffffff"),
    "inc": ("#dcefdc", "#b5d9b5", "#14501a"),
    "dec": ("#f6e3cc", "#e5c49c", "#6b3a00"),
}

# --------------------------------------------------------------------------
# Increments (no Windows dependency)
# --------------------------------------------------------------------------
_NUMBER = re.compile(r"[-+\u2212]?(?:\d+(?:[.,]\d*)?|[.,]\d+)")


def decimals_of(text: str) -> int | None:
    """Number of digits after the decimal separator of the first number in
    ``text`` (None if there is no number)."""
    m = _NUMBER.search(text)
    if not m:
        return None
    num = m.group()
    for sep in ".,":
        if sep in num:
            return len(num) - num.index(sep) - 1
    return 0


def step_label(index: int, decimals: int, separator: str) -> str:
    """Step of button ``index`` (0 = finest) for a number with ``decimals``
    decimals, e.g. (0, 3) -> "0,001", (2, 0) -> "100"."""
    return f"{Decimal(1).scaleb(index - decimals):f}".replace(".", separator)


def apply_step(text: str, index: int, direction: int, default_separator: str = ",",
               default_decimals: int = 3) -> tuple[str, int]:
    """Add (direction=1) or subtract (-1) the step ``index`` to the first number
    in ``text``. Keeps its number of decimals, its separator and the text
    around it ("1,234 V" -> "1,244 V"). An empty field counts as 0.

    Returns (new text, number of decimals)."""
    m = _NUMBER.search(text)
    if m is None:
        if text.strip():
            raise ValueError(f"No number in the field: {text!r}")
        prefix, num, suffix = "", "0" + (
            default_separator + "0" * default_decimals if default_decimals else ""), ""
    else:
        prefix, num, suffix = text[:m.start()], m.group(), text[m.end():]
    decimals = decimals_of(num)
    separator = "," if "," in num else "." if "." in num else default_separator
    try:
        value = Decimal(num.replace("\u2212", "-").replace(",", "."))
    except InvalidOperation:
        raise ValueError(f"Not a number: {num!r}") from None
    new = value + direction * Decimal(1).scaleb(index - decimals)
    if new == 0:
        new = abs(new)  # no "-0,000"
    result = f"{new:.{decimals}f}".replace(".", separator)
    if num.startswith("+") and new > 0:
        result = "+" + result
    return prefix + result + suffix, decimals


def settings_path() -> str:
    base = os.environ.get("APPDATA") or os.path.expanduser("~")
    return os.path.join(base, "ClicPy", "keypad.json")


class Keypad:
    def __init__(self, root: tk.Tk, settings: dict | None = None,
                 settings_file: str | None = None):
        self.root = root
        self.settings_file = settings_file
        self.cfg = {**DEFAULTS, **(settings or {})}
        self.hwnd = 0
        self.last_target = 0        # last active window other than the keypad
        self.buttons: dict[str, tk.Button] = {}
        self.sent: list[str] = []   # log of actions (diagnostics / tests)
        self._error = ""
        self.fallbacks = 0          # times the safety net was used

        root.title("Keypad")
        root.resizable(False, False)
        # Hidden while being built: on Windows, a window that is already
        # shown keeps its automatic ("cascade") position
        root.withdraw()
        if WINDOWS:
            # Thin title bar, no taskbar icon
            root.attributes("-toolwindow", True)
        self.frame = tk.Frame(root, bg="#9a9a9a", bd=1)
        self.frame.pack()
        self._build_keys()
        self._build_menu()
        root.protocol("WM_DELETE_WINDOW", self.close)
        self._place(self.cfg.get("position"))
        root.deiconify()
        self._apply_window_styles()
        # Reapplied when the window is actually shown
        root.bind("<Map>", lambda e: self._apply_no_activate() if e.widget is root else None)
        self._poll_id = root.after(150, self._track_target)

    # ---------------------------------------------------------------- keys
    def _build_keys(self) -> None:
        for child in self.frame.winfo_children():
            child.destroy()
        size = SIZES.get(self.cfg["size"], SIZES["medium"])
        font = ("Segoe UI", max(10, size * 2 // 5), "bold")
        for col in range(4):
            self.frame.grid_columnconfigure(col, minsize=size, uniform="k")
        for row in range(6):
            self.frame.grid_rowconfigure(row, minsize=size if row < 4 else 0,
                                         uniform="k" if row < 4 else "")
        self.buttons = {}
        for label, action, row, col, span in LAYOUT:
            kind = ("enter" if action == "enter" else "clear" if action == "clear"
                    else "func" if action in ("back", "sep", "-") else "digit")
            bg, active, fg = COLORS[kind]
            text = self.cfg["separator"] if action == "sep" else label
            btn = tk.Button(self.frame, text=text, font=font, bg=bg, fg=fg,
                            activebackground=active, activeforeground=fg,
                            relief="flat", bd=0, highlightthickness=0, takefocus=0,
                            width=1, height=1, padx=0, pady=0,  # size set by the grid
                            command=lambda a=action: self.press(a))
            if action == "back":  # holding ⌫ keeps deleting
                btn.configure(repeatdelay=450, repeatinterval=70)
            btn.grid(row=row, column=col, rowspan=span, sticky="nsew", padx=1, pady=1)
            btn.bind("<Button-3>", self._show_menu)
            self.buttons[action] = btn
        if self.cfg.get("increments", True):
            self._build_increments(size)
        self.frame.bind("<Button-3>", self._show_menu)

    def _build_increments(self, size: int) -> None:
        """Two rows under the keypad: +steps, -steps, and ⟳ to read the field."""
        font = ("Segoe UI", max(7, size * 2 // 11), "bold")
        height = max(24, size * 2 // 3)
        for row, kind, sign in ((4, "inc", "+"), (5, "dec", "−")):
            self.frame.grid_rowconfigure(row, minsize=height)
            bg, active, fg = COLORS[kind]
            for i in range(STEPS):
                btn = tk.Button(self.frame, font=font, bg=bg, fg=fg,
                                activebackground=active, activeforeground=fg,
                                relief="flat", bd=0, highlightthickness=0, takefocus=0,
                                width=1, height=1, padx=0, pady=0,
                                command=lambda a=f"{kind}{i}": self.press(a))
                btn.grid(row=row, column=i, sticky="nsew", padx=1, pady=1)
                btn.bind("<Button-3>", self._show_menu)
                self.buttons[f"{kind}{i}"] = btn
        bg, active, fg = COLORS["func"]
        btn = tk.Button(self.frame, text="⟳", font=("Segoe UI", max(10, size * 2 // 5), "bold"),
                        bg=bg, fg=fg, activebackground=active, activeforeground=fg,
                        relief="flat", bd=0, highlightthickness=0, takefocus=0,
                        width=1, height=1, padx=0, pady=0,
                        command=lambda: self.press("read"))
        btn.grid(row=4, column=3, rowspan=2, sticky="nsew", padx=1, pady=1)
        btn.bind("<Button-3>", self._show_menu)
        self.buttons["read"] = btn
        self._update_step_labels()

    def _update_step_labels(self, separator: str | None = None) -> None:
        sep = separator or self.cfg["separator"]
        d = int(self.cfg.get("decimals", 3))
        for i in range(STEPS):
            label = step_label(i, d, sep)
            if "inc0" in self.buttons:
                self.buttons[f"inc{i}"].configure(text="+" + label)
                self.buttons[f"dec{i}"].configure(text="−" + label)

    def _build_menu(self) -> None:
        m = self.menu = tk.Menu(self.root, tearoff=0)
        self.sep_var = tk.StringVar(value=self.cfg["separator"])
        self.size_var = tk.StringVar(value=self.cfg["size"])
        self.method_var = tk.StringVar(value=self.cfg["method"])
        self.topmost_var = tk.BooleanVar(value=bool(self.cfg["topmost"]))
        self.increments_var = tk.BooleanVar(value=bool(self.cfg.get("increments", True)))
        sep = tk.Menu(m, tearoff=0)
        for value, label in ((",", "Comma ( , )"), (".", "Dot ( . )")):
            sep.add_radiobutton(label=label, value=value, variable=self.sep_var,
                                command=self._options_changed)
        size = tk.Menu(m, tearoff=0)
        for value in SIZES:
            size.add_radiobutton(label=value.capitalize(), value=value,
                                 variable=self.size_var, command=self._options_changed)
        method = tk.Menu(m, tearoff=0)
        method.add_radiobutton(label="Unicode (recommended)", value="unicode",
                               variable=self.method_var, command=self._options_changed)
        method.add_radiobutton(label="Keyboard keys", value="keys",
                               variable=self.method_var, command=self._options_changed)
        m.add_cascade(label="Decimal separator", menu=sep)
        m.add_cascade(label="Key size", menu=size)
        m.add_cascade(label="Typing method", menu=method)
        m.add_checkbutton(label="Increment buttons (+ / −)", variable=self.increments_var,
                          command=self._options_changed)
        m.add_checkbutton(label="Always on top", variable=self.topmost_var,
                          command=self._options_changed)
        m.add_separator()
        m.add_command(label="Quit", command=self.close)

    def _show_menu(self, event) -> None:
        self.menu.tk_popup(event.x_root, event.y_root)

    def _options_changed(self) -> None:
        old = (self.cfg["size"], self.cfg.get("increments", True))
        self.cfg.update(separator=self.sep_var.get(), size=self.size_var.get(),
                        method=self.method_var.get(), topmost=self.topmost_var.get(),
                        increments=self.increments_var.get())
        if (self.cfg["size"], self.cfg["increments"]) != old:
            self._build_keys()
            self.root.geometry("")  # shrink or grow to the new keys
        else:
            self.buttons["sep"].configure(text=self.cfg["separator"])
            self._update_step_labels()
        self._apply_window_styles()
        self._save()

    # ---------------------------------------------------------------- send
    def press(self, action: str) -> None:
        """Send the key to the application that has the focus."""
        self.sent.append(action)
        if not WINDOWS:
            return
        try:
            self._ensure_target_active()
            if action == "back":
                w.press_key(w.VK_BACK)
            elif action == "clear":
                clear_field("ctrl-a")
            elif action == "enter":
                w.press_key(w.VK_RETURN)
            elif action == "read":
                self._read_steps()
            elif action[:3] in ("inc", "dec"):
                self._increment(int(action[3:]), 1 if action.startswith("inc") else -1)
            else:
                char = self.cfg["separator"] if action == "sep" else action
                write(char, method=self.cfg["method"])
            self.root.title("Keypad")
        except Exception as exc:  # shown in the title bar
            self.root.title("Keypad – error")
            self._error = str(exc)

    def _read_field(self) -> str:
        """Text of the field that has the focus: Ctrl+A, Ctrl+C, read the
        clipboard. The previous clipboard text is put back."""
        previous = w.get_clipboard_text()
        try:
            w.clear_clipboard()
            w.hotkey(w.VK_CONTROL, ord("A"))
            w.hotkey(w.VK_CONTROL, ord("C"))
            text = None
            deadline = time.monotonic() + 0.5
            while text is None and time.monotonic() < deadline:
                time.sleep(0.03)
                text = w.get_clipboard_text()
            return (text or "").strip()   # nothing copied: empty field
        finally:
            if previous is not None:
                w.set_clipboard_text(previous)
            else:
                w.clear_clipboard()

    def _remember_decimals(self, text: str) -> None:
        d = decimals_of(text)
        if d is not None:
            self.cfg["decimals"] = d
            m = _NUMBER.search(text)
            sep = "," if "," in m.group() else "." if "." in m.group() else None
            self._update_step_labels(sep)

    def _read_steps(self) -> None:
        """⟳: adapt the step buttons to the number in the field."""
        text = self._read_field()
        w.press_key(w.VK_END)  # deselect, caret at the end
        self._remember_decimals(text)

    def _increment(self, index: int, direction: int) -> None:
        text = self._read_field()
        new, _decimals = apply_step(text, index, direction, self.cfg["separator"],
                                    int(self.cfg.get("decimals", 3)))
        clear_field("ctrl-a")
        write(new, method=self.cfg["method"])
        self._remember_decimals(new)

    def _ensure_target_active(self) -> None:
        """Safety net: if the keypad took the focus anyway, give it back to
        the last application used.

        Without simulating Alt (as activate_window does): in the target
        application, an Alt press would open the system menu, which would
        swallow the next key. It is not needed here: the active window (the
        keypad) is allowed to hand the foreground to another one."""
        fg = w.user32.GetForegroundWindow() or 0
        if fg and w.root_window(fg) == self.hwnd and self.last_target:
            self.fallbacks += 1
            w.user32.SetForegroundWindow(self.last_target)
            w._wait_foreground(self.last_target, 0.5)

    def _track_target(self) -> None:
        if WINDOWS:
            fg = w.user32.GetForegroundWindow() or 0
            if fg and w.root_window(fg) != self.hwnd:
                self.last_target = fg
            # Tk may rewrite the extended style (showing, attribute change)
            if self.hwnd and not w.is_no_activate(self.hwnd):
                w.set_no_activate(self.hwnd, True)
        self._poll_id = self.root.after(150, self._track_target)

    # -------------------------------------------------------------- window
    def _place(self, position: str | None) -> None:
        """Place the keypad at the saved position, if it is visible on the
        current screens; otherwise at the bottom right of the primary screen.

        (A position saved during a remote-control session, or with a screen
        that has since been unplugged, may be off-screen.)"""
        self.root.update_idletasks()
        width, height = self.root.winfo_reqwidth(), self.root.winfo_reqheight()
        m = re.match(r"^\+?(-?\d+)\+(-?\d+)$", str(position or "").strip())
        if m:
            x, y = int(m.group(1)), int(m.group(2))
            if self._visible(x, y, width, height):
                self.root.geometry(f"+{x}+{y}")
                return
        self.root.geometry("+{}+{}".format(*default_position(width, height)))

    @staticmethod
    def _visible(x: int, y: int, width: int, height: int) -> bool:
        if not WINDOWS:
            return True
        # the title bar (to be able to move it) and the centre must be visible
        return (w.point_on_screen(x + 20, y + 5)
                and w.point_on_screen(x + width // 2, y + height // 2))

    def _apply_window_styles(self) -> None:
        self.root.attributes("-topmost", bool(self.cfg["topmost"]))
        self._apply_no_activate()

    def _apply_no_activate(self) -> None:
        if WINDOWS:
            self.root.update_idletasks()
            self.hwnd = w.root_window(self.root.winfo_id())
            # Last: Tk may rewrite the extended style when attributes change
            w.set_no_activate(self.hwnd, True)

    def _save(self) -> None:
        try:
            path = self.settings_file or settings_path()
            os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
            data = dict(self.cfg)
            data["position"] = f"+{self.root.winfo_x()}+{self.root.winfo_y()}"
            with open(path, "w", encoding="utf-8") as fh:
                json.dump(data, fh, ensure_ascii=False, indent=2)
        except (OSError, tk.TclError):
            pass

    def close(self) -> None:
        self._save()
        try:
            self.root.after_cancel(self._poll_id)
        except (tk.TclError, AttributeError):
            pass
        self.root.destroy()


def default_position(width: int, height: int) -> tuple[int, int]:
    """Bottom right of the primary screen, above the taskbar."""
    if WINDOWS:
        left, top, right, bottom = w.work_area()
    else:
        left, top, right, bottom = 0, 0, 800, 600
    return max(left, right - width - 20), max(top, bottom - height - 20)


TITLES = ("Keypad", "Keypad – error")
_mutex = None  # kept open while the keypad runs


def _already_running() -> bool:
    """Single instance: a named Windows mutex signals an open keypad."""
    global _mutex
    if not WINDOWS:
        return False
    import ctypes
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateMutexW.restype = ctypes.c_void_p
    _mutex = kernel32.CreateMutexW(None, False, "Local\\ClicPy-keypad")
    return ctypes.get_last_error() == 183  # ERROR_ALREADY_EXISTS


def _bring_back_existing() -> bool:
    """Bring the already open keypad back on screen (even if it was off-screen)."""
    me = os.getpid()
    found = False
    for _ in range(20):  # it may still be starting
        for win in w.list_windows():
            if win.title in TITLES and win.pid != me:
                rect = w.wintypes.RECT()
                w.user32.GetWindowRect(win.hwnd, w.ctypes.byref(rect))
                width, height = rect.right - rect.left, rect.bottom - rect.top
                if not Keypad._visible(rect.left, rect.top, width, height):
                    w.move_window(win.hwnd, *default_position(width, height))
                w.user32.ShowWindow(win.hwnd, 5)  # SW_SHOW
                found = True
        if found:
            return True
        time.sleep(0.1)
    return False


def _log_error(exc: BaseException) -> str:
    """pythonw has no console: errors go to a file."""
    path = os.path.join(os.path.dirname(settings_path()), "keypad.log")
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "a", encoding="utf-8") as fh:
            fh.write(time.strftime("%Y-%m-%d %H:%M:%S ") + "".join(
                traceback.format_exception(type(exc), exc, exc.__traceback__)) + "\n")
    except OSError:
        pass
    return path


def main(reset: bool = False) -> int:
    try:
        if _already_running() and _bring_back_existing():
            return 0
        settings = None
        path = settings_path()
        if os.path.exists(path):
            try:
                with open(path, encoding="utf-8") as fh:
                    settings = json.load(fh)
            except (OSError, ValueError):
                settings = None
        if reset and settings:
            settings["position"] = None
        root = tk.Tk()
        Keypad(root, settings)
        root.mainloop()
        return 0
    except Exception as exc:  # show the error even without a console
        log = _log_error(exc)
        try:
            from tkinter import messagebox
            r = tk.Tk()
            r.withdraw()
            messagebox.showerror("ClicPy – keypad",
                                 f"The keypad could not start:\n{exc}\n\nDetails: {log}")
            r.destroy()
        except Exception:
            pass
        print(f"Error: {exc} (details: {log})", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
