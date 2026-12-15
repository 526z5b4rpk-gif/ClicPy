"""Ligne de commande : python -m clicpy <commande> ..."""

from __future__ import annotations

import argparse
import json
import sys
import time


def _cmd_list(args) -> int:
    from . import winapi as w
    for win in w.list_windows(include_hidden=args.all):
        if not args.filter or args.filter.casefold() in win.title.casefold():
            hidden = "  [masquée]" if args.all and w.is_cloaked(win.hwnd) else ""
            print(f"{win}{hidden}")
    return 0


def _cmd_position(args) -> int:
    """Affiche la position de la souris, pour trouver les coordonnées d'un champ."""
    from . import winapi as w
    print("Placez la souris sur le champ voulu (Ctrl+C pour arrêter)...")
    try:
        while True:
            x, y = w.get_cursor_pos()
            fg = w.get_foreground_window()
            if fg:
                cx, cy = w.screen_to_client(fg.hwnd, x, y)
                line = (f"écran=({x}, {y})  relatif=({cx}, {cy})  "
                        f"fenêtre={fg.title[:50]!r}")
            else:
                line = f"écran=({x}, {y})"
            print("\r" + line.ljust(110), end="", flush=True)
            time.sleep(0.1)
    except KeyboardInterrupt:
        print()
    return 0


def _cmd_write(args) -> int:
    from .core import fill_field
    value = args.value
    if value == "-":
        value = sys.stdin.read().rstrip("\n")
    if args.wait:
        time.sleep(args.wait)
    fill_field(
        args.window, args.x, args.y, value,
        relative=not args.screen, clear=args.clear,
        enter=args.enter, tab=args.tab,
        delay=args.delay, interval=args.interval, method=args.method,
    )
    return 0


def _cmd_run(args) -> int:
    """Exécute un scénario JSON (plusieurs champs à remplir)."""
    from .core import fill_field
    # utf-8-sig : accepte les fichiers enregistrés avec BOM (Bloc-notes)
    with open(args.file, encoding="utf-8-sig") as fh:
        scenario = json.load(fh)
    default_window = scenario.get("window")
    defaults = scenario.get("defaults", {})
    for i, step in enumerate(scenario["fields"], 1):
        opts = {**defaults, **step}
        window = opts.pop("window", default_window)
        x, y, value = opts.pop("x"), opts.pop("y"), str(opts.pop("value"))
        name = opts.pop("name", f"champ {i}")
        print(f"[{i}] {name} <- {value!r}")
        fill_field(window, x, y, value, **opts)
    return 0


def _cmd_info(args) -> int:
    """Diagnostic de compatibilité."""
    import platform
    import struct
    from . import __version__
    from . import winapi as w
    print(f"ClicPy        : {__version__}")
    print(f"Windows       : {platform.platform()} ({platform.win32_ver()[1]})")
    print(f"Python        : {platform.python_version()} {struct.calcsize('P') * 8} bits")
    print(f"Administrateur: {'oui' if w.is_current_process_elevated() else 'non'}")
    try:
        dpi = w.user32.GetDpiForSystem()
        print(f"Échelle écran : {dpi * 100 // 96} % ({dpi} dpi)")
    except AttributeError:
        pass
    print(f"Écran         : {w.user32.GetSystemMetrics(0)} x {w.user32.GetSystemMetrics(1)}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    from .core import CLEAR_MODES, TYPE_METHODS

    p = argparse.ArgumentParser(
        prog="clicpy",
        description="Écrire dans une fenêtre Windows en simulant souris et clavier.",
    )
    sub = p.add_subparsers(dest="command", required=True)

    s = sub.add_parser("list", help="lister les fenêtres ouvertes")
    s.add_argument("filter", nargs="?", help="ne garder que les titres contenant ce texte")
    s.add_argument("--all", action="store_true",
                   help="inclure les fenêtres masquées par Windows (applis en veille...)")
    s.set_defaults(func=_cmd_list)

    s = sub.add_parser("info", help="diagnostic (version de Windows, Python, droits, DPI)")
    s.set_defaults(func=_cmd_info)

    s = sub.add_parser("position", help="afficher la position de la souris en continu")
    s.set_defaults(func=_cmd_position)

    s = sub.add_parser("write", help="cliquer dans un champ, l'effacer et écrire une valeur")
    s.add_argument("-w", "--window", help="titre (ou partie du titre) de la fenêtre")
    s.add_argument("-x", type=int, required=True, help="abscisse du champ")
    s.add_argument("-y", type=int, required=True, help="ordonnée du champ")
    s.add_argument("-v", "--value", required=True, help="texte à écrire ('-' = lire stdin)")
    s.add_argument("--screen", action="store_true",
                   help="x/y sont des coordonnées écran (sinon relatives à la fenêtre)")
    s.add_argument("--clear", choices=CLEAR_MODES, default="ctrl-a",
                   help="méthode d'effacement du champ (défaut : ctrl-a)")
    s.add_argument("--method", choices=TYPE_METHODS, default="unicode",
                   help="méthode de saisie : unicode (défaut), keys (vraies touches, "
                        "pour Java/Citrix/RDP), paste (presse-papiers)")
    s.add_argument("--enter", action="store_true", help="appuyer sur Entrée après la saisie")
    s.add_argument("--tab", action="store_true", help="appuyer sur Tab après la saisie")
    s.add_argument("--delay", type=float, default=0.1,
                   help="pause entre les étapes, en secondes (défaut : 0.1)")
    s.add_argument("--interval", type=float, default=0.0,
                   help="pause entre chaque caractère, en secondes (défaut : 0)")
    s.add_argument("--wait", type=float, default=0.0,
                   help="attendre N secondes avant de commencer")
    s.set_defaults(func=_cmd_write)

    s = sub.add_parser("run", help="exécuter un scénario JSON (plusieurs champs)")
    s.add_argument("file", help="fichier JSON du scénario")
    s.set_defaults(func=_cmd_run)
    return p


def _safe_console() -> None:
    # Évite un plantage si un titre de fenêtre contient un caractère que la
    # console (cp850/cp1252) ou un fichier de redirection ne sait pas afficher.
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(errors="replace")
        except AttributeError:
            pass


def main(argv: list[str] | None = None) -> int:
    _safe_console()
    if sys.platform != "win32":
        print("Erreur : ClicPy ne fonctionne que sous Windows.", file=sys.stderr)
        return 1
    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except (LookupError, RuntimeError, ValueError, OSError) as exc:
        print(f"Erreur : {exc}", file=sys.stderr)
        return 1
