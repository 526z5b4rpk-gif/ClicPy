"""Preset buttons: a tiny window built from a JSON file, with one button per
predefined value. Clicking a button types its value into the target field
(click -> clear -> type), like ``clicpy write``.

Example ``presets.json``::

    {
      "title": "Presets",
      "buttons": ["1,234", "2,456", "89,456"],
      "target": {"window": "My application", "x": 120, "y": 80, "enter": true}
    }

Several series can be listed instead of "buttons"; a drop-down list then
selects the series shown::

    "series": {
      "Series A": ["1,234", "2,456", "89,456"],
      "Series B": ["0,5", "1,5"]
    }

The target field is captured from the window itself (tap ⌖ Field, then tap
the field, or hover over it and press Ctrl); it is then saved into the JSON
file.

Launch: ``python -m clicpy presets presets.json``
"""

from __future__ import annotations

import json
import os
import queue
import re
import sys
import threading
import time
import tkinter as tk
from dataclasses import dataclass, field
from tkinter import ttk

from .constants import CLEAR_MODES, TYPE_METHODS

TARGET_KEYS = {"window", "x", "y", "relative", "clear", "enter", "tab", "delay",
               "interval", "method"}
BUTTON_OPTIONS = TARGET_KEYS - {"window", "x", "y", "relative"}
KNOWN_KEYS = {"title", "buttons", "series", "selected", "target", "columns", "width", "font_size",
              "topmost", "position"}


class PresetsError(ValueError):
    """Invalid presets file."""


@dataclass
class Preset:
    label: str
    value: str
    options: dict = field(default_factory=dict)   # per-button enter, tab, clear...


@dataclass
class PresetsConfig:
    series: dict[str, list[Preset]]   # series name -> buttons (one "" series if single)
    selected: str = ""
    title: str = "Presets"
    target: dict = field(default_factory=dict)
    columns: int = 1
    width: int = 10           # button width, in characters
    font_size: int = 14
    topmost: bool = True
    position: str | None = None

    @property
    def buttons(self) -> list[Preset]:
        return self.series[self.selected]

    @property
    def has_series_choice(self) -> bool:
        return len(self.series) > 1 or "" not in self.series

    @property
    def has_target(self) -> bool:
        return "x" in self.target and "y" in self.target


def _check_options(where: str, opts: dict, allowed: set) -> None:
    unknown = set(opts) - allowed
    if unknown:
        raise PresetsError(f"{where}: unknown option(s) {sorted(unknown)}")
    if opts.get("clear", "ctrl-a") not in CLEAR_MODES:
        raise PresetsError(f"{where}: clear must be one of {CLEAR_MODES}")
    if opts.get("method", "unicode") not in TYPE_METHODS:
        raise PresetsError(f"{where}: method must be one of {TYPE_METHODS}")


def parse_presets(data: dict) -> PresetsConfig:
    if not isinstance(data, dict):
        raise PresetsError("The file must contain a JSON object { ... }")
    unknown = set(data) - KNOWN_KEYS
    if unknown:
        raise PresetsError(f"Unknown option(s): {sorted(unknown)}")
    if ("buttons" in data) == ("series" in data):
        raise PresetsError('Give either "buttons": [...] or "series": {"name": [...], ...}')
    if "buttons" in data:
        series = {"": _parse_buttons(data["buttons"], "")}
    else:
        raw_series = data["series"]
        if not isinstance(raw_series, dict) or not raw_series:
            raise PresetsError('"series" must be an object, e.g. '
                               '{"Series A": ["1,234"], "Series B": ["5,6"]}')
        series = {}
        for name, raw in raw_series.items():
            if not str(name).strip():
                raise PresetsError("Series names must not be empty")
            series[str(name)] = _parse_buttons(raw, f"Series {name!r}, ")
    selected = str(data.get("selected", ""))
    if selected not in series:
        selected = next(iter(series))   # first series by default

    target = data.get("target") or {}
    if not isinstance(target, dict):
        raise PresetsError('"target" must be an object {"window": ..., "x": ..., "y": ...}')
    _check_options("target", target, TARGET_KEYS)
    if ("x" in target) != ("y" in target):
        raise PresetsError('target: give both "x" and "y" (or neither, then capture the field)')

    try:
        columns = max(1, int(data.get("columns", 1)))
        width = max(1, int(data.get("width", 10)))
        font_size = max(6, int(data.get("font_size", 14)))
    except (TypeError, ValueError):
        raise PresetsError("columns, width and font_size must be numbers") from None
    return PresetsConfig(series=series, selected=selected, title=str(data.get("title", "Presets")),
                         target=dict(target), columns=columns, width=width,
                         font_size=font_size, topmost=bool(data.get("topmost", True)),
                         position=data.get("position"))


def _parse_buttons(raw, where: str) -> list[Preset]:
    if not isinstance(raw, list) or not raw:
        if not where:
            raise PresetsError('"buttons" must be a non-empty list, e.g. ["1,234", "2,456"]')
        raise PresetsError(f'{where}expected a non-empty list, e.g. ["1,234", "2,456"]')
    buttons = []
    for i, item in enumerate(raw, 1):
        if isinstance(item, bool):
            raise PresetsError(f"{where}button {i}: invalid value {item!r}")
        if isinstance(item, (str, int, float)):
            # Strings are kept as written ("1,234" stays "1,234")
            buttons.append(Preset(str(item), str(item)))
            continue
        if not isinstance(item, dict) or "value" not in item:
            raise PresetsError(f'{where}button {i}: expected a value or {{"value": ...}}')
        opts = {k: v for k, v in item.items() if k not in ("label", "value")}
        _check_options(f"{where}button {i}", opts, BUTTON_OPTIONS)
        value = str(item["value"])
        buttons.append(Preset(str(item.get("label", value)), value, opts))
    return buttons


def load_presets(path: str) -> tuple[dict, PresetsConfig]:
    """Return (raw JSON data, checked configuration)."""
    with open(path, encoding="utf-8-sig") as fh:
        try:
            data = json.load(fh)
        except json.JSONDecodeError as exc:
            raise PresetsError(f"{path}: invalid JSON ({exc})") from None
    return data, parse_presets(data)


def update_file(path: str, **changes) -> None:
    """Change some keys of the JSON file, keeping everything else as is."""
    with open(path, encoding="utf-8-sig") as fh:
        data = json.load(fh)
    for key, value in changes.items():
        if isinstance(value, dict) and isinstance(data.get(key), dict):
            data[key].update(value)
        else:
            data[key] = value
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False, indent=2)
        fh.write("\n")
    os.replace(tmp, path)


# --------------------------------------------------------------------------
# Window
# --------------------------------------------------------------------------
class PresetsApp:
    def __init__(self, root: tk.Tk, config: PresetsConfig, path: str | None = None):
        self.root = root
        self.cfg = config
        self.path = path
        self.events: queue.Queue = queue.Queue()
        self.sending = False
        self.capturing = False
        self.buttons: list[tk.Button] = []

        root.title(config.title)
        root.resizable(False, False)
        root.withdraw()  # placed before being shown (Windows ignores it afterwards)
        if sys.platform == "win32":
            root.attributes("-toolwindow", True)
        root.attributes("-topmost", config.topmost)
        self._build()
        self._place(config.position)
        root.deiconify()
        root.protocol("WM_DELETE_WINDOW", self.close)
        self._poll_id = root.after(100, self._poll)

    def _build(self) -> None:
        outer = self.outer = tk.Frame(self.root, padx=3, pady=3)
        outer.pack(fill="both")
        self.series_var = tk.StringVar(value=self.cfg.selected)
        self.series_box = None
        if self.cfg.has_series_choice:
            self.series_box = ttk.Combobox(outer, textvariable=self.series_var,
                                           values=list(self.cfg.series), state="readonly",
                                           font=("Segoe UI", 10))
            self.series_box.pack(fill="x", pady=(0, 3))
            self.series_box.bind("<<ComboboxSelected>>", lambda e: self.select_series(
                self.series_var.get()))
        self.button_frame = tk.Frame(outer)
        self.button_frame.pack(fill="both")
        bottom = tk.Frame(outer)
        bottom.pack(fill="x", pady=(3, 0))
        bottom.grid_columnconfigure(1, weight=1)
        self.capture_button = tk.Button(bottom, text="⌖ Field", takefocus=0,
                                        font=("Segoe UI", 8), command=self.capture)
        self.capture_button.grid(row=0, column=0, sticky="w")
        self.status = tk.Label(bottom, text="", font=("Segoe UI", 8), fg="#555555",
                               anchor="w", justify="left")
        self.status.grid(row=0, column=1, sticky="ew", padx=(4, 0))
        self._build_buttons()
        self._show_target()

    def _build_buttons(self) -> None:
        frame = self.button_frame
        for child in frame.winfo_children():
            child.destroy()
        for c in range(frame.grid_size()[0]):
            frame.grid_columnconfigure(c, weight=0, uniform="")
        self.buttons = []
        font = ("Segoe UI", self.cfg.font_size, "bold")
        cols = self.cfg.columns
        state = "disabled" if self.sending or self.capturing else "normal"
        for i, preset in enumerate(self.cfg.buttons):
            btn = tk.Button(frame, text=preset.label, font=font, width=self.cfg.width,
                            bg="#f4f4f4", activebackground="#d0d0d0", relief="groove",
                            takefocus=0, state=state, command=lambda p=preset: self.send(p))
            btn.grid(row=i // cols, column=i % cols, sticky="nsew", padx=1, pady=1)
            self.buttons.append(btn)
        for c in range(min(cols, len(self.buttons))):
            frame.grid_columnconfigure(c, weight=1, uniform="b")
        self.root.update_idletasks()
        self.status.configure(wraplength=max(120, self.outer.winfo_reqwidth() - 70))
        self.root.geometry("")  # shrink or grow to the new buttons

    def select_series(self, name: str) -> None:
        """Show the buttons of another series."""
        if name not in self.cfg.series or name == self.cfg.selected:
            return
        self.cfg.selected = name
        self.series_var.set(name)
        self._build_buttons()

    def _place(self, position) -> None:
        m = re.match(r"^\+?(-?\d+)\+(-?\d+)$", str(position or "").strip())
        if not m:
            return
        x, y = int(m.group(1)), int(m.group(2))
        if sys.platform == "win32":
            from . import winapi as w
            if not w.point_on_screen(x + 20, y + 5):
                return  # saved on a screen that is no longer there
        self.root.geometry(f"+{x}+{y}")

    def _show_target(self) -> None:
        t = self.cfg.target
        if self.cfg.has_target:
            win = t.get("window") or "screen"
            self.set_status(f"→ {win[:28]} ({t['x']}, {t['y']})")
        else:
            self.set_status("No field yet: click ⌖ Field", error=True)

    def set_status(self, text: str, error: bool = False) -> None:
        self.status.configure(text=text, fg="#b00020" if error else "#555555")

    # ---------------------------------------------------------------- send
    def send(self, preset: Preset) -> None:
        if self.sending or self.capturing:
            return
        if not self.cfg.has_target:
            self.set_status("Capture the field first: ⌖ Field", error=True)
            return
        if sys.platform != "win32":
            self.set_status("Sending requires Windows.", error=True)
            return
        opts = {**self.cfg.target, **preset.options}
        window = opts.pop("window", None) or None
        x, y = opts.pop("x"), opts.pop("y")
        self.sending = True
        self._set_buttons("disabled")

        def job():
            try:
                from .core import fill_field
                fill_field(window, x, y, preset.value, **opts)
                self.events.put(("sent", preset.value))
            except Exception as exc:  # shown in the window
                self.events.put(("send_error", str(exc)))

        threading.Thread(target=job, daemon=True, name="send").start()

    def capture(self) -> None:
        if self.capturing or self.sending:
            return
        if sys.platform != "win32":
            self.set_status("Capturing requires Windows.", error=True)
            return
        self.capturing = True
        self._set_buttons("disabled")
        self.set_status("Tap the target field (tap here: cancel)")
        own = self.root.winfo_id()

        def job():
            from .capture import capture_point
            self.events.put(("captured", capture_point(ignore=(own,))))

        threading.Thread(target=job, daemon=True, name="capture").start()

    def set_target(self, window: str, x: int, y: int) -> None:
        self.cfg.target.update(window=window, x=x, y=y)
        self.cfg.target.pop("relative", None)
        if self.path:
            try:
                update_file(self.path, target={"window": window, "x": x, "y": y})
            except (OSError, ValueError) as exc:
                self.set_status(f"Not saved: {exc}", error=True)
                return
        self._show_target()

    def _set_buttons(self, state: str) -> None:
        for btn in self.buttons + [self.capture_button]:
            btn.configure(state=state)
        if self.series_box is not None:
            self.series_box.configure(state="readonly" if state == "normal" else "disabled")

    # ---------------------------------------------------------- event loop
    def _poll(self) -> None:
        try:
            while True:
                self._handle(self.events.get_nowait())
        except queue.Empty:
            pass
        self._poll_id = self.root.after(100, self._poll)

    def _handle(self, event) -> None:
        kind = event[0]
        if kind == "sent":
            self.sending = False
            self._set_buttons("normal")
            self.set_status(f"Sent {event[1]} ({time.strftime('%H:%M:%S')})")
        elif kind == "send_error":
            self.sending = False
            self._set_buttons("normal")
            self.set_status(event[1], error=True)
        elif kind == "captured":
            self.capturing = False
            self._set_buttons("normal")
            point = event[1]
            if point is None:
                self._show_target()
            else:
                self.set_target(point.window, point.x, point.y)
            self.root.attributes("-topmost", self.cfg.topmost)
            self.root.lift()

    def close(self) -> None:
        if self.path:
            try:
                changes = {}
                position = f"+{self.root.winfo_x()}+{self.root.winfo_y()}"
                if position != self.cfg.position:
                    changes["position"] = position
                if self.cfg.has_series_choice:
                    changes["selected"] = self.cfg.selected   # reopen on the same series
                if changes:
                    update_file(self.path, **changes)
            except (OSError, ValueError, tk.TclError):
                pass
        try:
            self.root.after_cancel(self._poll_id)
        except (tk.TclError, AttributeError):
            pass
        self.root.destroy()


def main(path: str) -> int:
    try:
        _data, config = load_presets(path)
    except (OSError, PresetsError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        try:
            from tkinter import messagebox
            r = tk.Tk()
            r.withdraw()
            messagebox.showerror("ClicPy – presets", str(exc))
            r.destroy()
        except Exception:
            pass
        return 1
    root = tk.Tk()
    PresetsApp(root, config, os.path.abspath(path))
    root.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1] if len(sys.argv) > 1 else "presets.json"))
