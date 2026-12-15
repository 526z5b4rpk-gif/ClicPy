"""API haut niveau : cliquer dans un champ, l'effacer, écrire une valeur."""

from __future__ import annotations

import time

from . import winapi as w

CLEAR_MODES = ("ctrl-a", "home-end", "backspace", "none")
TYPE_METHODS = ("unicode", "keys", "paste")


def click(window: str | int | None, x: int, y: int, *, relative: bool = True,
          button: str = "left", clicks: int = 1) -> None:
    """Clique en (x, y).

    ``window`` : titre (ou partie du titre) de la fenêtre, son handle, ou None.
    ``relative`` : si True, (x, y) est relatif à la zone cliente de la fenêtre
    (ce qui reste valable si la fenêtre est déplacée) ; sinon coordonnées écran.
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
        raise ValueError("Des coordonnées relatives nécessitent une fenêtre")

    if activation_error is not None:
        # Dernier recours : Windows accepte toujours qu'un clic de souris
        # active une fenêtre. On ne clique que si le point visé est bien sur
        # la fenêtre cible (et pas sur une autre fenêtre posée par-dessus).
        under = w.window_at(x, y)
        if not w.same_window_family(under, hwnd):
            raise w.ForegroundError(
                f"{activation_error}\n  Le point ({x}, {y}) est recouvert par une "
                "autre fenêtre : affichez la fenêtre cible au premier plan "
                "puis réessayez."
            )
    w.mouse_click(x, y, button=button, clicks=clicks)
    if activation_error is not None and not w._wait_foreground(hwnd, 1.0):
        raise activation_error


def clear_field(mode: str = "ctrl-a", backspaces: int = 50) -> None:
    """Efface le champ qui a le focus.

    - ``ctrl-a``    : Ctrl+A puis Suppr (cas le plus courant)
    - ``home-end``  : Début, Maj+Fin, Suppr (champs où Ctrl+A sélectionne tout l'écran)
    - ``backspace`` : Fin puis ``backspaces`` appuis sur Retour arrière
    - ``none``      : ne rien effacer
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
        raise ValueError(f"Mode d'effacement inconnu : {mode!r} (choix : {CLEAR_MODES})")


def write(text: str, interval: float = 0.0, method: str = "unicode") -> None:
    """Écrit ``text`` dans le contrôle qui a le focus.

    - ``unicode`` : frappe Unicode, tous caractères, indépendante du clavier (défaut)
    - ``keys``    : vraies touches selon la disposition clavier (Java, Citrix, RDP...)
    - ``paste``   : collage via le presse-papiers (rapide, textes longs)
    """
    if method == "unicode":
        w.type_unicode(text, interval=interval)
    elif method == "keys":
        w.type_keys(text, interval=interval)
    elif method == "paste":
        w.paste_text(text)
    else:
        raise ValueError(f"Méthode de saisie inconnue : {method!r} (choix : {TYPE_METHODS})")


def fill_field(window: str | int | None, x: int, y: int, value: str, *,
               relative: bool = True, clear: str = "ctrl-a",
               enter: bool = False, tab: bool = False,
               delay: float = 0.1, interval: float = 0.0,
               method: str = "unicode") -> None:
    """Enchaîne : clic sur le champ -> effacement -> saisie de ``value``.

    ``enter`` / ``tab`` : appuie sur Entrée / Tab après la saisie.
    ``delay`` : pause (s) entre chaque étape, pour laisser l'application réagir.
    ``interval`` : pause (s) entre chaque caractère tapé.
    ``method`` : ``unicode``, ``keys`` ou ``paste`` (voir :func:`write`).
    """
    if method not in TYPE_METHODS:
        raise ValueError(f"Méthode de saisie inconnue : {method!r} (choix : {TYPE_METHODS})")
    if clear not in CLEAR_MODES:
        raise ValueError(f"Mode d'effacement inconnu : {clear!r} (choix : {CLEAR_MODES})")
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
