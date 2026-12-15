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
    """Affiche en continu la position de la souris."""
    from .capture import point_under_cursor
    print("Survolez le champ voulu (Ctrl+C pour arrêter)...")
    try:
        while True:
            p = point_under_cursor()
            if p:
                line = (f"relatif=({p.x}, {p.y})  écran=({p.screen_x}, {p.screen_y})  "
                        f"fenêtre={p.window[:45]!r}")
                print("\r" + line.ljust(110), end="", flush=True)
            time.sleep(0.1)
    except KeyboardInterrupt:
        print()
    return 0


def _cmd_capture(args) -> int:
    """Relève les champs : survol + Ctrl ; Échap pour terminer."""
    import os
    import winsound
    from .capture import capture_points, save_scenario

    if args.output and os.path.exists(args.output) and not args.force:
        print(f"Erreur : {args.output} existe déjà (ajoutez --force pour l'écraser).",
              file=sys.stderr)
        return 1

    print("Survolez un champ puis appuyez sur Ctrl (seul) pour le relever.")
    print("Appuyez sur Échap pour terminer.\n")

    def show(n, p):
        winsound.MessageBeep()  # confirmation sonore
        print(f"[{n}] {p.window!r} ({p.process})  ->  x={p.x}, y={p.y}")
        print(f"    python -m clicpy write -w \"{p.window}\" -x {p.x} -y {p.y} -v \"...\"")
        print(f"    clicpy.fill_field({p.window!r}, {p.x}, {p.y}, \"...\")\n")

    try:
        points = capture_points(count=args.count, on_capture=show)
    except KeyboardInterrupt:
        points = []
        print("Interrompu.")
    if args.output and points:
        save_scenario(points, args.output)
        print(f"{len(points)} champ(s) enregistré(s) dans {args.output}")
        print("Complétez les valeurs (\"value\") puis lancez : "
              f"python -m clicpy run {args.output}")
    elif not points:
        print("Aucun champ relevé.")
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


def _cmd_mesure(args) -> int:
    """Lit les appareils en parallèle, calcule et envoie le résultat."""
    from . import instruments as ins

    config = ins.load_config(args.config)
    if args.count is not None:
        config.count = args.count
    if args.interval is not None:
        config.interval = args.interval
    if args.csv is not None:
        config.csv = args.csv
    send = not args.test
    if send and sys.platform != "win32":
        print("Erreur : l'envoi vers une fenêtre nécessite Windows "
              "(utilisez --test pour seulement mesurer).", file=sys.stderr)
        return 1

    names = [i.name for i in config.instruments]
    print("Connexion aux appareils...")
    for cfg in config.instruments:
        print(f"  {cfg.name} : {cfg.resource}")
    if config.count != 1:
        print("Ctrl+C pour arrêter.")

    def show(res):
        heure = res.time.strftime("%H:%M:%S")
        vals = "  ".join(f"{n}={res.values[n]:.9g}" for n in names if n in res.values)
        if res.error:
            print(f"{heure}  {vals}  ERREUR : {res.error}")
        else:
            etat = "envoyé" if res.sent else "non envoyé (--test)"
            print(f"{heure}  {vals}  ->  {config.formula} = {res.text}  [{etat}]")

    try:
        ins.run(config, send=send, on_result=show)
    except KeyboardInterrupt:
        print("\nArrêté.")
    return 0


def _cmd_idn(args) -> int:
    """Teste la connexion : *IDN? sur chaque adresse."""
    from . import instruments as ins
    for line in ins.identify(args.resources, backend=args.backend,
                             timeout_ms=args.timeout):
        print(line)
    return 0


def _cmd_clavier(args) -> int:
    from .clavier import main as clavier_main
    return clavier_main(reset=args.reset)


def _cmd_gui(args) -> int:
    from .gui import main as gui_main
    return gui_main(args.config)


def _cmd_diag(args) -> int:
    """Diagnostic de la connexion à un appareil."""
    from .diagnostic import diagnose
    for line in diagnose(args.target, backend=args.backend, timeout_ms=args.timeout,
                         read_query=args.query):
        print(line, flush=True)
    return 0


def _cmd_scpi(args) -> int:
    """Envoie des commandes SCPI à la main ; une requête (?) affiche la réponse."""
    from . import instruments as ins
    rm = ins.open_resource_manager(args.backend)
    try:
        try:
            res = rm.open_resource(args.resource)
        except Exception as exc:
            print(f"Erreur : connexion impossible à {args.resource} ({exc})", file=sys.stderr)
            return 1
        res.timeout = args.timeout
        res.read_termination = res.write_termination = "\n"
        status = 0
        for cmd in args.commands:
            try:
                if "?" in cmd:
                    print(f"{cmd}  ->  {res.query(cmd).strip()}")
                else:
                    res.write(cmd)
                    print(f"{cmd}  (envoyée)")
            except Exception as exc:
                print(f"{cmd}  ->  ERREUR : {exc}", file=sys.stderr)
                status = 1
                try:
                    res.clear()
                except Exception:
                    pass
        res.close()
        return status
    finally:
        rm.close()


def build_parser() -> argparse.ArgumentParser:
    from .constants import CLEAR_MODES, TYPE_METHODS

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

    s = sub.add_parser("position", help="afficher en continu la position de la souris")
    s.set_defaults(func=_cmd_position)

    s = sub.add_parser("capture",
                       help="relever les coordonnées des champs (survol + Ctrl)")
    s.add_argument("-o", "--output", help="créer un scénario JSON avec les champs relevés")
    s.add_argument("-n", "--count", type=int, help="s'arrêter après N champs")
    s.add_argument("--force", action="store_true", help="écraser le fichier de sortie")
    s.set_defaults(func=_cmd_capture)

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

    s = sub.add_parser("mesure", help="lire des multimètres (VISA), calculer et "
                                      "envoyer le résultat dans une fenêtre")
    s.add_argument("config", help="fichier JSON de configuration (voir exemples/mesure.json)")
    s.add_argument("--test", action="store_true",
                   help="mesurer et calculer sans rien envoyer dans la fenêtre")
    s.add_argument("--count", type=int, help="nombre de mesures (0 = sans fin)")
    s.add_argument("--interval", type=float, help="secondes entre deux mesures")
    s.add_argument("--csv", help="enregistrer les mesures dans ce fichier CSV")
    s.set_defaults(func=_cmd_mesure)

    s = sub.add_parser("clavier", help="clavier numérique virtuel (tactile)")
    s.add_argument("--reset", action="store_true",
                   help="replacer le clavier en bas à droite de l'écran")
    s.set_defaults(func=_cmd_clavier)

    s = sub.add_parser("gui", help="interface graphique : mesures en continu et envoi")
    s.add_argument("config", nargs="?", help="fichier de réglages JSON (optionnel)")
    s.set_defaults(func=_cmd_gui)

    s = sub.add_parser("diag", help="diagnostiquer la connexion à un appareil "
                                    "(ports, socket, VISA, mode TSP...)")
    s.add_argument("target", help="adresse IP ou adresse VISA, ex. 192.168.1.10")
    s.add_argument("--backend", default="", help="bibliothèque VISA (vide = automatique)")
    s.add_argument("--timeout", type=int, default=5000, help="délai en ms (défaut 5000)")
    s.add_argument("--query", help="requête de lecture à tester (défaut READ? / :READ?)")
    s.set_defaults(func=_cmd_diag)

    s = sub.add_parser("scpi", help="envoyer des commandes SCPI à la main")
    s.add_argument("resource", help="adresse VISA, ex. TCPIP::192.168.1.10::INSTR")
    s.add_argument("commands", nargs="+",
                   help="commandes ; celles avec « ? » affichent la réponse")
    s.add_argument("--backend", default="", help="bibliothèque VISA (vide = automatique)")
    s.add_argument("--timeout", type=int, default=5000, help="délai en ms (défaut 5000)")
    s.set_defaults(func=_cmd_scpi)

    s = sub.add_parser("idn", help="tester la connexion à des appareils (*IDN?)")
    s.add_argument("resources", nargs="+",
                   help="adresses VISA, ex. TCPIP::192.168.1.10::INSTR")
    s.add_argument("--backend", default="",
                   help="bibliothèque VISA : vide = automatique, @py = pyvisa-py")
    s.add_argument("--timeout", type=int, default=5000, help="délai en ms (défaut 5000)")
    s.set_defaults(func=_cmd_idn)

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
    args = build_parser().parse_args(argv)
    if sys.platform != "win32" and args.command not in ("mesure", "idn", "gui", "diag", "scpi", "clavier"):
        print("Erreur : cette commande ne fonctionne que sous Windows.", file=sys.stderr)
        return 1
    try:
        return args.func(args)
    except (LookupError, RuntimeError, ValueError, OSError, ArithmeticError) as exc:
        print(f"Erreur : {exc}", file=sys.stderr)
        return 1
