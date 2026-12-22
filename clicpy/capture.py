"""Field coordinate capture: tap (or click) the field, or hover over it and
press Ctrl."""

from __future__ import annotations

import json
import time
from dataclasses import asdict, dataclass

from . import winapi as w

VK_LBUTTON, VK_RBUTTON = 0x01, 0x02
VK_LCONTROL, VK_RCONTROL = 0xA2, 0xA3
_IGNORED = {w.VK_CONTROL, VK_LCONTROL, VK_RCONTROL}


@dataclass
class Point:
    """A captured field: coordinates relative to its window, and on screen."""
    window: str
    process: str
    x: int
    y: int
    screen_x: int
    screen_y: int


def point_under_cursor() -> Point | None:
    """Cursor coordinates, relative to the window UNDER the cursor
    (not the active window, which is often the command prompt)."""
    sx, sy = w.get_cursor_pos()
    hwnd = w.window_at(sx, sy)
    if not hwnd:
        return None
    win = w.window_info(hwnd)
    x, y = w.screen_to_client(hwnd, sx, sy)
    return Point(win.title, win.process, x, y, sx, sy)


def _other_key_down() -> bool:
    return any(w.is_key_down(vk) for vk in range(0x08, 0xFF) if vk not in _IGNORED)


def capture_points(count: int | None = None, on_capture=None,
                   poll: float = 0.02) -> list[Point]:
    """Capture points: each press of Ctrl (alone) records the cursor
    position. Ends with Esc, or after ``count`` points.

    A shortcut (Ctrl+C, Ctrl+V...) does not trigger a capture.
    """
    points: list[Point] = []
    ctrl_was_down = False
    combo = False

    def record():
        point = point_under_cursor()
        if point is not None:
            points.append(point)
            if on_capture:
                on_capture(len(points), point)

    # Wait until keys are released (e.g. the Enter of the command)
    while w.is_key_down(w.VK_CONTROL) or w.is_key_down(w.VK_RETURN):
        time.sleep(poll)
    w.key_state(w.VK_ESCAPE)   # reset the "pressed since" flags
    w.key_state(w.VK_CONTROL)
    while count is None or len(points) < count:
        esc_down, esc_tapped = w.key_state(w.VK_ESCAPE)
        if esc_down or esc_tapped:
            break
        ctrl, ctrl_tapped = w.key_state(w.VK_CONTROL)
        if ctrl:
            if _other_key_down():
                combo = True
        elif ctrl_was_down:
            if not combo:
                record()
            combo = False
        elif ctrl_tapped:
            record()  # pressed and released between two reads
        ctrl_was_down = ctrl
        time.sleep(poll)
    return points


def point_at(sx: int, sy: int) -> Point | None:
    hwnd = w.window_at(sx, sy)
    if not hwnd:
        return None
    win = w.window_info(hwnd)
    x, y = w.screen_to_client(hwnd, sx, sy)
    return Point(win.title, win.process, x, y, sx, sy)


def capture_point(ignore: tuple[int, ...] = (), timeout: float = 30.0,
                  poll: float = 0.01) -> Point | None:
    """Capture ONE field, for touch screens as well as mouse and keyboard:

    - tap (or click) the field: its position is recorded (the tap also
      reaches the application, which simply focuses the field);
    - or hover over it with the mouse and press Ctrl alone.

    Returns None if cancelled: a tap on one of the ``ignore`` windows (the
    window that started the capture), Esc, or ``timeout`` seconds.
    """
    buttons = (VK_LBUTTON, VK_RBUTTON)   # both: left-handed mouse settings
    # Wait until the tap that started the capture is over
    deadline = time.monotonic() + 3
    while any(w.is_key_down(vk) for vk in buttons) and time.monotonic() < deadline:
        time.sleep(poll)
    for vk in (*buttons, w.VK_ESCAPE, w.VK_CONTROL):
        w.key_state(vk)                  # reset the "pressed since" flags
    ignore_roots = {w.root_window(h) for h in ignore if h}
    ctrl_was_down = combo = False
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        esc_down, esc_tapped = w.key_state(w.VK_ESCAPE)
        if esc_down or esc_tapped:
            return None
        for vk in buttons:
            down, tapped = w.key_state(vk)
            if down or tapped:
                sx, sy = w.get_cursor_pos()  # a touch moves the cursor to the tap
                if w.window_at(sx, sy) in ignore_roots:
                    return None
                return point_at(sx, sy)
        ctrl, ctrl_tapped = w.key_state(w.VK_CONTROL)
        hover = False
        if ctrl:
            combo = combo or _other_key_down()
        elif ctrl_was_down:
            hover, combo = not combo, False   # Ctrl released: alone, or a shortcut
        elif ctrl_tapped:
            hover = True                      # pressed and released between two reads
        ctrl_was_down = ctrl
        if hover:
            point = point_under_cursor()
            if point is not None and w.window_at(point.screen_x, point.screen_y) \
                    not in ignore_roots:
                return point
        time.sleep(poll)
    return None


def to_scenario(points: list[Point]) -> dict:
    """Build a JSON scenario (fill in the values afterwards)."""
    titles = {p.window for p in points}
    common = titles.pop() if len(titles) == 1 else None
    fields = []
    for i, p in enumerate(points, 1):
        field = {"name": f"Field {i}", "x": p.x, "y": p.y, "value": ""}
        if common is None:
            field["window"] = p.window
        fields.append(field)
    scenario = {"window": common} if common else {}
    scenario["defaults"] = {"clear": "ctrl-a", "delay": 0.15}
    scenario["fields"] = fields
    return scenario


def save_scenario(points: list[Point], path: str) -> None:
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(to_scenario(points), fh, ensure_ascii=False, indent=2)
        fh.write("\n")


__all__ = ["Point", "point_under_cursor", "point_at", "capture_point", "capture_points", "to_scenario",
           "save_scenario", "asdict"]
