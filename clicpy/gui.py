"""Interface graphique : affichage continu de deux multimètres et envoi d'une
mesure (ou du résultat calculé) dans une autre fenêtre avec ClicPy.

Lancement : ``python -m clicpy gui [config.json]``
"""

from __future__ import annotations

import json
import os
import queue
import sys
import threading
import time
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from . import instruments as ins
from .constants import CLEAR_MODES, TYPE_METHODS

FRONT_PANEL = "Face avant"
FUNCTION_CHOICES = (FRONT_PANEL,) + ins.FUNCTIONS
UNITS = {"VOLT:DC": "V", "VOLT:AC": "V", "CURR:DC": "A", "CURR:AC": "A",
         "RES": "Ω", "FRES": "Ω", "FREQ": "Hz", "PER": "s", "TEMP": "°C",
         "CAP": "F", "DIOD": "V", "CONT": "Ω"}
NAMES = ("a", "b")
KEYS = NAMES + ("result",)

DEFAULT_SETTINGS = {
    "instruments": {
        "a": {"resource": "TCPIP::192.168.1.10::INSTR"},
        "b": {"resource": "TCPIP::192.168.1.11::INSTR"},
    },
    "formula": "a / b",
    "format": {"decimals": 6, "decimal_separator": ","},
    "target": {"window": "", "x": 0, "y": 0, "clear": "ctrl-a",
               "method": "unicode", "enter": False, "tab": False},
    "interval": 0.5,
    "backend": "",
}


def settings_path() -> str:
    """Fichier où l'interface mémorise ses réglages entre deux lancements."""
    base = os.environ.get("APPDATA") or os.path.expanduser("~")
    return os.path.join(base, "ClicPy", "interface.json")


# --------------------------------------------------------------------------
# Lecture en continu (fil d'exécution séparé de l'interface)
# --------------------------------------------------------------------------
class MeasureWorker(threading.Thread):
    """Connecte les appareils puis les lit en boucle ; envoie les résultats
    à l'interface par une file (Tkinter n'est pas utilisable hors du fil
    principal)."""

    def __init__(self, configs, backend: str, interval: float, out: queue.Queue):
        super().__init__(daemon=True, name="mesure")
        self.configs = configs
        self.backend = backend
        self.interval = interval
        self.out = out
        self.stop_event = threading.Event()

    def stop(self) -> None:
        self.stop_event.set()

    RETRY_SECONDS = 5  # nouvelle tentative pour un appareil absent

    def run(self) -> None:
        try:
            # partial : un appareil absent n'empêche pas d'afficher l'autre
            bench = ins.Bench(self.configs, self.backend, partial=True).__enter__()
        except (ins.InstrumentError, ins.ConfigError) as exc:
            self.out.put(("connect_error", str(exc)))
            self.out.put(("stopped",))
            return
        try:
            self.out.put(("connected", {n: i.idn for n, i in bench.instruments.items()},
                          dict(bench.failed)))
            last_retry = time.monotonic()
            known = set(bench.instruments)
            retry = None
            while not self.stop_event.is_set():
                start = time.monotonic()
                # Nouvel essai en arrière-plan : un appareil éteint peut mettre
                # plusieurs secondes à échouer, sans figer la mesure des autres.
                if (bench.failed and start - last_retry >= self.RETRY_SECONDS
                        and (retry is None or not retry.is_alive())):
                    last_retry = start
                    retry = threading.Thread(target=bench.reconnect_failed, daemon=True,
                                             name="reconnexion")
                    retry.start()
                back = set(bench.instruments) - known
                if back:
                    known |= back
                    self.out.put(("connected", {n: bench.instruments[n].idn for n in back},
                                  dict(bench.failed)))
                values, errors = bench.read_each()
                errors.update(dict(bench.failed))
                self.out.put(("values", values, errors))
                remaining = self.interval - (time.monotonic() - start)
                if remaining > 0:
                    self.stop_event.wait(remaining)
            if retry is not None:
                retry.join(timeout=max(c.timeout_ms for c in self.configs) / 1000 + 2)
        except Exception as exc:  # ne jamais laisser le fil mourir en silence
            self.out.put(("connect_error", f"Erreur inattendue : {exc}"))
        finally:
            bench.__exit__(None, None, None)
            self.out.put(("stopped",))


# --------------------------------------------------------------------------
# Interface
# --------------------------------------------------------------------------
class App:
    def __init__(self, root: tk.Tk, settings: dict | None = None,
                 settings_file: str | None = None):
        self.root = root
        self.settings_file = settings_file
        self.events: queue.Queue = queue.Queue()
        self.worker: MeasureWorker | None = None
        self.latest: dict[str, float | None] = {k: None for k in KEYS}
        self.sending = False
        self.capturing = False
        self.backend = ""
        self._extra: dict[str, dict] = {}     # options avancées (range, nplc...)
        self._fmt_extra: dict = {}
        self._ui: dict = {}

        root.title("ClicPy")
        root.resizable(False, False)
        self._build()
        self.load_settings(settings or DEFAULT_SETTINGS)
        # Réglages repliés dès que les appareils sont configurés
        configured = settings is not None and any(
            v.get().strip() for v in self.resource_vars.values())
        self.toggle_settings(show=not configured or self._ui.get("settings_open", False))
        self._apply_topmost()
        root.protocol("WM_DELETE_WINDOW", self.close)
        self._poll_id = root.after(100, self._poll)

    # ------------------------------------------------------------------ UI
    def _build(self) -> None:
        """Une seule colonne étroite : les valeurs en haut (un clic = envoi),
        les réglages repliables en dessous."""
        root = self.root
        style = ttk.Style(root)
        style.configure("Value.TButton", font=("Segoe UI", 15, "bold"), padding=(4, 2))
        style.configure("Result.TButton", font=("Segoe UI", 15, "bold"), padding=(4, 2),
                        foreground="#0b5394")
        style.configure("Caption.TLabel", font=("Segoe UI", 9, "bold"))
        style.configure("Small.TLabel", foreground="#555555", font=("Segoe UI", 8))
        style.configure("Error.TLabel", foreground="#b00020", font=("Segoe UI", 8))
        style.configure("Tool.TButton", padding=(2, 1))
        width = 13  # largeur des valeurs, en caractères (police 15 pt)
        wrap = 210  # largeur des messages, en pixels

        main = ttk.Frame(root, padding=(6, 4, 6, 6))
        main.grid(sticky="nsew")
        root.columnconfigure(0, weight=1)
        main.columnconfigure(0, weight=1)

        # --- Barre d'outils : démarrer / arrêter, réglages
        bar = ttk.Frame(main)
        bar.grid(row=0, column=0, sticky="ew", pady=(0, 4))
        bar.columnconfigure(0, weight=1)
        self.run_button = ttk.Button(bar, text="▶ Démarrer", command=self.toggle_run)
        self.run_button.grid(row=0, column=0, sticky="ew")
        self.settings_button = ttk.Button(bar, text="⚙", width=3, style="Tool.TButton",
                                          command=self.toggle_settings)
        self.settings_button.grid(row=0, column=1, padx=(4, 0))

        # --- Valeurs : cliquer sur une valeur l'envoie
        self.value_labels, self.error_labels, self.idn_labels = {}, {}, {}
        titles = {"a": "A", "b": "B", "result": "A / B"}
        self._captions = {}
        for row, key in enumerate(KEYS):
            block = ttk.Frame(main)
            block.grid(row=1 + row, column=0, sticky="ew", pady=(2, 0))
            block.columnconfigure(1, weight=1)
            cap = ttk.Label(block, text=titles[key], style="Caption.TLabel")
            cap.grid(row=0, column=0, sticky="w")
            self._captions[key] = cap
            if key in NAMES:
                idn = ttk.Label(block, text="", style="Small.TLabel")
                idn.grid(row=0, column=1, sticky="e")
                self.idn_labels[key] = idn
            btn = ttk.Button(block, text="—", width=width, state="disabled",
                             style="Result.TButton" if key == "result" else "Value.TButton",
                             command=lambda k=key: self.send(k))
            btn.grid(row=1, column=0, columnspan=2, sticky="ew")
            err = ttk.Label(block, text="", style="Error.TLabel", wraplength=wrap)
            err.grid(row=2, column=0, columnspan=2, sticky="w")
            self.value_labels[key], self.error_labels[key] = btn, err
        # Les valeurs sont elles-mêmes les boutons d'envoi
        self.send_buttons = self.value_labels

        self.status = ttk.Label(main, text="Cliquez sur une valeur pour l'envoyer.",
                                style="Small.TLabel", wraplength=wrap)
        self.status.grid(row=4, column=0, sticky="w", pady=(4, 0))

        # --- Réglages (repliables) : libellé à gauche, champ à droite
        sf = self.settings_frame = ttk.Frame(main)
        sf.grid(row=5, column=0, sticky="ew", pady=(4, 0))
        sf.columnconfigure(1, weight=1)
        r = 0

        def section(text):
            nonlocal r
            ttk.Separator(sf).grid(row=r, column=0, columnspan=2, sticky="ew", pady=(5, 1))
            ttk.Label(sf, text=text, style="Caption.TLabel").grid(
                row=r + 1, column=0, columnspan=2, sticky="w")
            r += 2

        def row(text, factory):
            nonlocal r
            ttk.Label(sf, text=text, style="Small.TLabel").grid(
                row=r, column=0, sticky="w", padx=(0, 4))
            w = factory(sf)
            w.grid(row=r, column=1, sticky="ew", pady=1)
            r += 1
            return w

        def pair(left_text, left, right_text, right):
            """Deux petits champs sur la même ligne."""
            def factory(parent):
                f = ttk.Frame(parent)
                left(f).pack(side="left")
                ttk.Label(f, text=right_text, style="Small.TLabel").pack(side="left", padx=(8, 4))
                right(f).pack(side="left")
                return f
            return row(left_text, factory)

        def combo(var, values, width=None):
            return lambda p: ttk.Combobox(p, textvariable=var, values=values,
                                          state="readonly", width=width or 12)

        self.resource_vars, self.function_vars = {}, {}
        section("Appareils (adresse VISA, fonction)")
        for name in NAMES:
            var, fvar = tk.StringVar(), tk.StringVar(value=FRONT_PANEL)
            row(name.upper(), lambda p, v=var: ttk.Entry(p, textvariable=v, width=24))
            row("", combo(fvar, FUNCTION_CHOICES))
            fvar.trace_add("write", lambda *_: self._refresh_values())
            self.resource_vars[name], self.function_vars[name] = var, fvar

        section("Calcul")
        self.formula_var = tk.StringVar()
        row("Formule", lambda p: ttk.Entry(p, textvariable=self.formula_var, width=12))
        self.decimals_var, self.separator_var = tk.StringVar(), tk.StringVar()
        pair("Décimales", lambda p: ttk.Spinbox(p, textvariable=self.decimals_var,
                                                from_=0, to=12, width=3),
             "Sép.", combo(self.separator_var, (",", "."), width=2))
        self.interval_var = tk.StringVar()
        row("Intervalle (s)", lambda p: ttk.Spinbox(p, textvariable=self.interval_var,
                                                    from_=0.1, to=3600, increment=0.5,
                                                    width=5))
        for var in (self.formula_var, self.decimals_var, self.separator_var):
            var.trace_add("write", lambda *_: self._refresh_values())

        section("Champ où envoyer")
        self.window_var = tk.StringVar()
        row("Fenêtre", lambda p: ttk.Entry(p, textvariable=self.window_var, width=12))
        self.x_var, self.y_var = tk.StringVar(), tk.StringVar()
        pair("X", lambda p: ttk.Entry(p, textvariable=self.x_var, width=5),
             "Y", lambda p: ttk.Entry(p, textvariable=self.y_var, width=5))
        self.capture_button = ttk.Button(sf, text="Relever (survol + Ctrl)",
                                         command=self.capture)
        self.capture_button.grid(row=r, column=0, columnspan=2, sticky="ew", pady=(2, 1))
        r += 1
        self.clear_var, self.method_var = tk.StringVar(), tk.StringVar()
        row("Effacement", combo(self.clear_var, CLEAR_MODES))
        row("Saisie", combo(self.method_var, TYPE_METHODS))
        self.enter_var, self.tab_var = tk.BooleanVar(), tk.BooleanVar()

        def checks(parent):
            f = ttk.Frame(parent)
            ttk.Checkbutton(f, text="Entrée", variable=self.enter_var).pack(side="left")
            ttk.Checkbutton(f, text="Tab", variable=self.tab_var).pack(side="left", padx=(8, 0))
            return f
        row("Après", checks)

        ttk.Separator(sf).grid(row=r, column=0, columnspan=2, sticky="ew", pady=(5, 1))
        r += 1
        self.topmost_var = tk.BooleanVar(value=True)
        ttk.Checkbutton(sf, text="Toujours au premier plan", variable=self.topmost_var,
                        command=self._apply_topmost).grid(row=r, column=0, columnspan=2,
                                                          sticky="w")
        r += 1
        f = ttk.Frame(sf)
        f.grid(row=r, column=0, columnspan=2, sticky="ew", pady=(3, 0))
        f.columnconfigure((0, 1), weight=1)
        ttk.Button(f, text="Ouvrir…", command=self.open_file).grid(row=0, column=0, sticky="ew")
        ttk.Button(f, text="Enregistrer…", command=self.save_file).grid(
            row=0, column=1, sticky="ew", padx=(4, 0))
        self.settings_visible = True

    def toggle_settings(self, show: bool | None = None) -> None:
        """Affiche ou masque les réglages ; la fenêtre se réduit d'autant."""
        show = (not self.settings_visible) if show is None else show
        if show:
            self.settings_frame.grid()
        else:
            self.settings_frame.grid_remove()
        self.settings_visible = show
        self.root.geometry("")  # laisse la fenêtre reprendre sa taille minimale

    def toggle_run(self) -> None:
        if self.worker is None:
            self.start()
        else:
            self.stop()

    def _apply_topmost(self) -> None:
        self.root.attributes("-topmost", bool(self.topmost_var.get()))

    # ------------------------------------------------------------ réglages
    def load_settings(self, data: dict) -> None:
        merged = json.loads(json.dumps(DEFAULT_SETTINGS))
        for key, value in data.items():
            if isinstance(value, dict) and isinstance(merged.get(key), dict):
                merged[key].update(value)
            else:
                merged[key] = value
        self.backend = merged.get("backend", "")
        self._ui = dict(merged.get("interface", {}))
        if hasattr(self, "topmost_var"):
            self.topmost_var.set(bool(self._ui.get("topmost", True)))
        for name in NAMES:
            inst = merged["instruments"].get(name, {})
            if isinstance(inst, str):
                inst = {"resource": inst}
            self.resource_vars[name].set(inst.get("resource", ""))
            self.function_vars[name].set(inst.get("function") or FRONT_PANEL)
            # options avancées du fichier (range, nplc, setup...) conservées
            self._extra[name] = {k: v for k, v in inst.items()
                                 if k not in ("resource", "function")}
        self.formula_var.set(merged["formula"])
        fmt = merged["format"]
        self.decimals_var.set(str(fmt.get("decimals", 6)))
        self.separator_var.set(fmt.get("decimal_separator", ","))
        self._fmt_extra = {k: v for k, v in fmt.items()
                           if k not in ("decimals", "decimal_separator")}
        t = merged["target"]
        self.window_var.set(t.get("window") or "")
        self.x_var.set(str(t.get("x", 0)))
        self.y_var.set(str(t.get("y", 0)))
        self.clear_var.set(t.get("clear", "ctrl-a"))
        self.method_var.set(t.get("method", "unicode"))
        self.enter_var.set(bool(t.get("enter", False)))
        self.tab_var.set(bool(t.get("tab", False)))
        self.interval_var.set(str(merged.get("interval", 0.5)))

    def current_settings(self) -> dict:
        instruments = {}
        for name in NAMES:
            inst = {"resource": self.resource_vars[name].get().strip()}
            func = self.function_vars[name].get()
            if func != FRONT_PANEL:
                inst["function"] = func
            inst.update(self._extra.get(name, {}))
            instruments[name] = inst
        target = {"window": self.window_var.get().strip(),
                  "x": _to_int(self.x_var.get()), "y": _to_int(self.y_var.get()),
                  "clear": self.clear_var.get(), "method": self.method_var.get(),
                  "enter": self.enter_var.get(), "tab": self.tab_var.get()}
        data = {"instruments": instruments,
                "formula": self.formula_var.get().strip() or "a / b",
                "format": {"decimals": _to_int(self.decimals_var.get(), 6),
                           "decimal_separator": self.separator_var.get() or ",",
                           **self._fmt_extra},
                "target": target,
                "interval": _to_float(self.interval_var.get(), 0.5)}
        if self.backend:
            data["backend"] = self.backend
        data["interface"] = {"topmost": bool(self.topmost_var.get()),
                             "settings_open": bool(self.settings_visible)}
        return data

    def _format(self) -> ins.FormatConfig:
        s = self.current_settings()["format"]
        try:
            return ins.FormatConfig(**s)
        except TypeError:
            return ins.FormatConfig(decimals=s["decimals"],
                                    decimal_separator=s["decimal_separator"])

    def open_file(self) -> None:
        path = filedialog.askopenfilename(filetypes=[("Configuration", "*.json")])
        if not path:
            return
        try:
            with open(path, encoding="utf-8-sig") as fh:
                self.load_settings(json.load(fh))
            self.set_status(f"Réglages chargés : {path}")
        except (OSError, ValueError) as exc:
            messagebox.showerror("ClicPy", f"Impossible de lire {path} :\n{exc}")

    def save_file(self) -> None:
        path = filedialog.asksaveasfilename(defaultextension=".json",
                                            filetypes=[("Configuration", "*.json")])
        if path:
            self._write_settings(path)
            self.set_status(f"Réglages enregistrés : {path}")

    def _write_settings(self, path: str) -> None:
        os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(self.current_settings(), fh, ensure_ascii=False, indent=2)

    # -------------------------------------------------------------- mesure
    def start(self) -> None:
        settings = self.current_settings()
        active = {n: i for n, i in settings["instruments"].items() if i["resource"]}
        if not active:
            self.set_status("Indiquez au moins une adresse VISA.", error=True)
            return
        settings["instruments"] = active
        settings.pop("target")
        settings.pop("interface", None)
        try:
            config = ins.parse_config({**settings, "formula": "0"})
        except ins.ConfigError as exc:
            self.set_status(str(exc), error=True)
            return
        self.latest = {k: None for k in KEYS}
        for key in KEYS:
            self.error_labels[key].configure(text="")
        self._refresh_values()
        for name in NAMES:
            self.idn_labels[name].configure(text="connexion..." if name in active else "")
        self.worker = MeasureWorker(config.instruments, config.backend,
                                    max(config.interval, 0.05), self.events)
        self.worker.start()
        self.run_button.configure(text="■ Arrêter")
        self.set_status("Connexion aux appareils...")

    def stop(self) -> None:
        if self.worker:
            self.worker.stop()
            self.run_button.configure(state="disabled")
            self.set_status("Arrêt en cours...")

    # --------------------------------------------------------------- envoi
    def send(self, key: str) -> None:
        if self.sending:
            return
        value = self.latest.get(key)
        if value is None:
            self.set_status("Aucune valeur valide à envoyer.", error=True)
            return
        text = ins.format_value(value, self._format())
        target = self.current_settings()["target"]
        if sys.platform != "win32":
            self.set_status("L'envoi vers une fenêtre nécessite Windows.", error=True)
            return
        self.sending = True
        self._update_buttons()
        self.set_status(f"Envoi de {text}...")
        window = target.pop("window") or None
        x, y = target.pop("x"), target.pop("y")

        def job():
            try:
                from .core import fill_field
                fill_field(window, x, y, text, **target)
                self.events.put(("sent", key, text))
            except Exception as exc:  # message affiché dans l'interface
                self.events.put(("send_error", str(exc)))

        threading.Thread(target=job, daemon=True, name="envoi").start()

    def capture(self) -> None:
        if self.capturing or sys.platform != "win32":
            if sys.platform != "win32":
                self.set_status("Le relevé du champ nécessite Windows.", error=True)
            return
        self.capturing = True
        self.capture_button.configure(state="disabled")
        self.set_status("Survolez le champ cible avec la souris puis appuyez sur Ctrl "
                        "(Échap pour annuler).")

        def job():
            from .capture import capture_points
            points = capture_points(count=1)
            self.events.put(("captured", points[0] if points else None))

        threading.Thread(target=job, daemon=True, name="releve").start()

    # ----------------------------------------------------- boucle d'événements
    def _poll(self) -> None:
        try:
            while True:
                self._handle(self.events.get_nowait())
        except queue.Empty:
            pass
        if self.worker is not None:
            self.worker.interval = max(_to_float(self.interval_var.get(), 0.5), 0.05)
        self._poll_id = self.root.after(100, self._poll)

    def _handle(self, event) -> None:
        kind = event[0]
        if kind == "connected":
            for name, idn in event[1].items():
                self.idn_labels[name].configure(text=short_model(idn))
                self.error_labels[name].configure(text="")
            failed = event[2] if len(event) > 2 else {}
            for name, message in failed.items():
                self.idn_labels[name].configure(text="non connecté")
                self.error_labels[name].configure(text=message)
            if failed and len(failed) < len(self.resource_vars):
                missing = ", ".join(n.upper() for n in failed)
                self.set_status(f"{missing} absent : nouvel essai toutes les "
                                f"{MeasureWorker.RETRY_SECONDS} s. Cliquez sur une "
                                "valeur pour l'envoyer.")
            else:
                self.set_status("Cliquez sur une valeur pour l'envoyer.")
        elif kind == "connect_error":
            self.set_status(event[1], error=True)
        elif kind == "values":
            values, errors = event[1], event[2]
            for name in NAMES:
                if name in values:
                    self.latest[name] = values[name]
                    self.error_labels[name].configure(text="")
                elif name in errors:
                    self.latest[name] = None
                    self.error_labels[name].configure(text=errors[name])
            self._refresh_values()
        elif kind == "stopped":
            self.worker = None
            self.run_button.configure(text="▶ Démarrer", state="normal")
            for name in NAMES:
                self.idn_labels[name].configure(text="")
            self.latest = {k: None for k in KEYS}
            self._refresh_values()
            if not self.status.cget("text").startswith("Erreur"):
                self.set_status("Mesure arrêtée.")
        elif kind == "sent":
            self.sending = False
            names = {"a": "A", "b": "B", "result": "Résultat"}
            self.set_status(f"{names[event[1]]} envoyé : {event[2]} "
                            f"({time.strftime('%H:%M:%S')})")
            self._update_buttons()
        elif kind == "send_error":
            self.sending = False
            self.set_status(event[1], error=True)
            self._update_buttons()
        elif kind == "captured":
            self.capturing = False
            self.capture_button.configure(state="normal")
            point = event[1]
            if point is None:
                self.set_status("Relevé annulé.")
            else:
                self.window_var.set(point.window)
                self.x_var.set(str(point.x))
                self.y_var.set(str(point.y))
                self.set_status(f"Champ relevé : {point.window!r}, x={point.x}, y={point.y}")
            self._apply_topmost()
            self.root.lift()

    def _refresh_values(self) -> None:
        """Recalcule le résultat et met à jour l'affichage."""
        fmt = self._format()
        self._captions["result"].configure(text=self.formula_var.get().strip() or "a / b")
        values = {n: self.latest[n] for n in NAMES if self.latest[n] is not None}
        formula = self.formula_var.get().strip() or "a / b"
        result, error = None, ""
        if self.worker is not None and values:
            try:
                result = ins.evaluate(formula, values)
            except ZeroDivisionError:
                error = "Division par zéro"
            except ins.ConfigError as exc:
                # une variable manque (appareil en erreur) ou formule invalide
                missing = [n for n in NAMES if n not in values and n in formula]
                error = "" if missing else str(exc)
        self.latest["result"] = result
        self.error_labels["result"].configure(text=error)
        for key in KEYS:
            value = self.latest[key]
            if value is None:
                text = "—"
            else:
                text = ins.format_value(value, fmt)
                if key in NAMES:
                    unit = UNITS.get(self.function_vars[key].get(), "")
                    text = f"{text} {unit}".rstrip()
            self.value_labels[key].configure(text=text)
        self._update_buttons()

    def _update_buttons(self) -> None:
        for key, btn in self.send_buttons.items():
            ok = self.latest.get(key) is not None and not self.sending
            btn.configure(state="normal" if ok else "disabled")

    def set_status(self, text: str, error: bool = False) -> None:
        if error and not text.startswith("Erreur"):
            text = f"Erreur : {text}"
        self.status.configure(text=text, style="Error.TLabel" if error else "Small.TLabel")

    def close(self) -> None:
        if self.worker:
            self.worker.stop()
        try:
            self._write_settings(self.settings_file or settings_path())
        except OSError:
            pass
        try:
            self.root.after_cancel(self._poll_id)
        except (tk.TclError, AttributeError):
            pass
        self.root.destroy()


def short_model(idn: str) -> str:
    """« KEITHLEY INSTRUMENTS,MODEL DMM6500,... » -> « Keithley DMM6500 »."""
    parts = [p.strip() for p in idn.split(",")]
    if len(parts) < 2:
        return idn[:24]
    maker = parts[0].split()[0].capitalize() if parts[0] else ""
    model = parts[1].upper().replace("MODEL", "").strip()
    return f"{maker} {model}".strip()[:24]


def _to_int(text, default: int = 0) -> int:
    try:
        return int(float(str(text).replace(",", ".")))
    except ValueError:
        return default


def _to_float(text, default: float = 0.0) -> float:
    try:
        return float(str(text).replace(",", "."))
    except ValueError:
        return default


def main(config_path: str | None = None) -> int:
    settings = None
    path = config_path or settings_path()
    if os.path.exists(path):
        try:
            with open(path, encoding="utf-8-sig") as fh:
                settings = json.load(fh)
        except (OSError, ValueError) as exc:
            print(f"Réglages ignorés ({path}) : {exc}", file=sys.stderr)
    root = tk.Tk()
    App(root, settings, settings_file=None)
    root.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1] if len(sys.argv) > 1 else None))
