"""Relevé des coordonnées des champs : survoler un champ, appuyer sur Ctrl."""

from __future__ import annotations

import json
import time
from dataclasses import asdict, dataclass

from . import winapi as w

VK_LCONTROL, VK_RCONTROL = 0xA2, 0xA3
_IGNORED = {w.VK_CONTROL, VK_LCONTROL, VK_RCONTROL}


@dataclass
class Point:
    """Un champ relevé : coordonnées relatives à sa fenêtre et écran."""
    window: str
    process: str
    x: int
    y: int
    screen_x: int
    screen_y: int


def point_under_cursor() -> Point | None:
    """Coordonnées du curseur, relatives à la fenêtre située SOUS le curseur
    (et non à la fenêtre active, qui est souvent l'invite de commandes)."""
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
    """Relève des points : à chaque appui sur Ctrl (seul), la position du
    curseur est enregistrée. Fin avec Échap, ou après ``count`` points.

    Un raccourci (Ctrl+C, Ctrl+V...) ne déclenche pas de relevé.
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

    # Attendre que les touches soient relâchées (ex. Entrée de la commande)
    while w.is_key_down(w.VK_CONTROL) or w.is_key_down(w.VK_RETURN):
        time.sleep(poll)
    w.key_state(w.VK_ESCAPE)   # remet à zéro les indicateurs « appuyée depuis »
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
            record()  # appui et relâchement entre deux lectures
        ctrl_was_down = ctrl
        time.sleep(poll)
    return points


def to_scenario(points: list[Point]) -> dict:
    """Construit un scénario JSON (à compléter avec les valeurs)."""
    titles = {p.window for p in points}
    common = titles.pop() if len(titles) == 1 else None
    fields = []
    for i, p in enumerate(points, 1):
        field = {"name": f"Champ {i}", "x": p.x, "y": p.y, "value": ""}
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


__all__ = ["Point", "point_under_cursor", "capture_points", "to_scenario",
           "save_scenario", "asdict"]
