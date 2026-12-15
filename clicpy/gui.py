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

    def run(self) -> None:
        try:
            bench = ins.Bench(self.configs, self.backend).__enter__()
        except (ins.InstrumentError, ins.ConfigError) as exc:
            self.out.put(("connect_error", str(exc)))
            self.out.put(("stopped",))
            return
        try:
            self.out.put(("connected", {n: i.idn for n, i in bench.instruments.items()}))
            while not self.stop_event.is_set():
                start = time.monotonic()
                values, errors = bench.read_each()
                self.out.put(("values", values, errors))
                remaining = self.interval - (time.monotonic() - start)
                if remaining > 0:
                    self.stop_event.wait(remaining)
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

        root.title("ClicPy – Mesures")
        root.minsize(620, 0)
        self._build()
        self.load_settings(settings or DEFAULT_SETTINGS)
        root.protocol("WM_DELETE_WINDOW", self.close)
        self._poll_id = root.after(100, self._poll)

    # ------------------------------------------------------------------ UI
    def _build(self) -> None:
        root = self.root
        style = ttk.Style(root)
        style.configure("Value.TLabel", font=("Segoe UI", 22, "bold"))
        style.configure("Result.TLabel", font=("Segoe UI", 22, "bold"), foreground="#0b5394")
        style.configure("Error.TLabel", foreground="#b00020")
        style.configure("Small.TLabel", foreground="#555555")
        pad = {"padx": 6, "pady": 3}

        main = ttk.Frame(root, padding=8)
        main.grid(sticky="nsew")
        root.columnconfigure(0, weight=1)
        main.columnconfigure(0, weight=1)

        # --- Appareils
        box = ttk.LabelFrame(main, text="Appareils", padding=6)
        box.grid(row=0, column=0, sticky="ew", pady=(0, 6))
        box.columnconfigure(1, weight=1)
        for col, text in enumerate(("", "Adresse VISA", "Fonction", "Modèle")):
            ttk.Label(box, text=text, style="Small.TLabel").grid(row=0, column=col, sticky="w", **pad)
        self.resource_vars, self.function_vars, self.idn_labels = {}, {}, {}
        for row, name in enumerate(NAMES, 1):
            ttk.Label(box, text=name.upper(), font=("Segoe UI", 10, "bold")).grid(
                row=row, column=0, **pad)
            var = tk.StringVar()
            ttk.Entry(box, textvariable=var, width=34).grid(row=row, column=1, sticky="ew", **pad)
            fvar = tk.StringVar(value=FRONT_PANEL)
            ttk.Combobox(box, textvariable=fvar, values=FUNCTION_CHOICES, width=10,
                         state="readonly").grid(row=row, column=2, **pad)
            idn = ttk.Label(box, text="—", style="Small.TLabel", width=22)
            idn.grid(row=row, column=3, sticky="w", **pad)
            self.resource_vars[name], self.function_vars[name] = var, fvar
            self.idn_labels[name] = idn

        line = ttk.Frame(box)
        line.grid(row=3, column=0, columnspan=4, sticky="ew", pady=(4, 0))
        ttk.Label(line, text="Intervalle (s)").pack(side="left", padx=6)
        self.interval_var = tk.StringVar()
        ttk.Spinbox(line, textvariable=self.interval_var, from_=0.1, to=3600,
                    increment=0.5, width=6).pack(side="left")
        self.stop_button = ttk.Button(line, text="■ Arrêter", command=self.stop,
                                      state="disabled")
        self.stop_button.pack(side="right", padx=6)
        self.start_button = ttk.Button(line, text="▶ Démarrer", command=self.start)
        self.start_button.pack(side="right")

        # --- Mesures
        box = ttk.LabelFrame(main, text="Mesures", padding=6)
        box.grid(row=1, column=0, sticky="ew", pady=(0, 6))
        box.columnconfigure(1, weight=1)
        self.value_labels, self.error_labels, self.send_buttons = {}, {}, {}
        titles = {"a": "Mesure A", "b": "Mesure B", "result": "Résultat"}
        for row, key in enumerate(KEYS):
            r = row * 2
            ttk.Label(box, text=titles[key], width=10).grid(row=r, column=0, sticky="w", **pad)
            val = ttk.Label(box, text="—", anchor="e", width=16,
                            style="Result.TLabel" if key == "result" else "Value.TLabel")
            val.grid(row=r, column=1, sticky="ew", **pad)
            btn = ttk.Button(box, text=f"Envoyer {titles[key].split()[-1]}",
                             command=lambda k=key: self.send(k), state="disabled", width=16)
            btn.grid(row=r, column=2, sticky="e", **pad)
            err = ttk.Label(box, text="", style="Error.TLabel", wraplength=560)
            err.grid(row=r + 1, column=0, columnspan=3, sticky="w", padx=6)
            self.value_labels[key], self.error_labels[key] = val, err
            self.send_buttons[key] = btn

        calc = ttk.Frame(box)
        calc.grid(row=6, column=0, columnspan=3, sticky="ew", pady=(6, 0))
        ttk.Label(calc, text="Formule").pack(side="left", padx=6)
        self.formula_var = tk.StringVar()
        ttk.Entry(calc, textvariable=self.formula_var, width=16).pack(side="left")
        ttk.Label(calc, text="Décimales").pack(side="left", padx=(12, 6))
        self.decimals_var = tk.StringVar()
        ttk.Spinbox(calc, textvariable=self.decimals_var, from_=0, to=12,
                    width=4).pack(side="left")
        ttk.Label(calc, text="Séparateur").pack(side="left", padx=(12, 6))
        self.separator_var = tk.StringVar()
        ttk.Combobox(calc, textvariable=self.separator_var, values=(",", "."),
                     width=3, state="readonly").pack(side="left")
        for var in (self.formula_var, self.decimals_var, self.separator_var):
            var.trace_add("write", lambda *_: self._refresh_values())

        # --- Champ cible
        box = ttk.LabelFrame(main, text="Champ où envoyer la valeur", padding=6)
        box.grid(row=2, column=0, sticky="ew", pady=(0, 6))
        box.columnconfigure(1, weight=1)
        ttk.Label(box, text="Fenêtre").grid(row=0, column=0, sticky="w", **pad)
        self.window_var = tk.StringVar()
        ttk.Entry(box, textvariable=self.window_var).grid(row=0, column=1, columnspan=4,
                                                          sticky="ew", **pad)
        self.capture_button = ttk.Button(box, text="Relever le champ…",
                                         command=self.capture)
        self.capture_button.grid(row=0, column=5, **pad)

        ttk.Label(box, text="X").grid(row=1, column=0, sticky="w", **pad)
        xy = ttk.Frame(box)
        xy.grid(row=1, column=1, sticky="w")
        self.x_var, self.y_var = tk.StringVar(), tk.StringVar()
        ttk.Entry(xy, textvariable=self.x_var, width=6).pack(side="left", padx=(6, 0))
        ttk.Label(xy, text="Y").pack(side="left", padx=(12, 6))
        ttk.Entry(xy, textvariable=self.y_var, width=6).pack(side="left")

        opts = ttk.Frame(box)
        opts.grid(row=2, column=0, columnspan=6, sticky="w", pady=(2, 0))
        ttk.Label(opts, text="Effacement").pack(side="left", padx=6)
        self.clear_var = tk.StringVar()
        ttk.Combobox(opts, textvariable=self.clear_var, values=CLEAR_MODES, width=9,
                     state="readonly").pack(side="left")
        ttk.Label(opts, text="Saisie").pack(side="left", padx=(12, 6))
        self.method_var = tk.StringVar()
        ttk.Combobox(opts, textvariable=self.method_var, values=TYPE_METHODS, width=8,
                     state="readonly").pack(side="left")
        self.enter_var, self.tab_var = tk.BooleanVar(), tk.BooleanVar()
        ttk.Checkbutton(opts, text="Entrée après", variable=self.enter_var).pack(
            side="left", padx=(12, 0))
        ttk.Checkbutton(opts, text="Tab après", variable=self.tab_var).pack(
            side="left", padx=(8, 0))

        # --- Barre du bas
        bottom = ttk.Frame(main)
        bottom.grid(row=3, column=0, sticky="ew")
        bottom.columnconfigure(0, weight=1)
        self.status = ttk.Label(bottom, text="Prêt.", style="Small.TLabel", wraplength=440)
        self.status.grid(row=0, column=0, sticky="w")
        ttk.Button(bottom, text="Ouvrir…", command=self.open_file).grid(row=0, column=1, padx=3)
        ttk.Button(bottom, text="Enregistrer…", command=self.save_file).grid(row=0, column=2)

    # ------------------------------------------------------------ réglages
    def load_settings(self, data: dict) -> None:
        merged = json.loads(json.dumps(DEFAULT_SETTINGS))
        for key, value in data.items():
            if isinstance(value, dict) and isinstance(merged.get(key), dict):
                merged[key].update(value)
            else:
                merged[key] = value
        self.backend = merged.get("backend", "")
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
            self.idn_labels[name].configure(text="connexion..." if name in active else "—")
        self.worker = MeasureWorker(config.instruments, config.backend,
                                    max(config.interval, 0.05), self.events)
        self.worker.start()
        self.start_button.configure(state="disabled")
        self.stop_button.configure(state="normal")
        self.set_status("Connexion aux appareils...")

    def stop(self) -> None:
        if self.worker:
            self.worker.stop()
            self.stop_button.configure(state="disabled")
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
            self.set_status("Mesure en cours.")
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
            self.start_button.configure(state="normal")
            self.stop_button.configure(state="disabled")
            for name in NAMES:
                self.idn_labels[name].configure(text="—")
            self.latest = {k: None for k in KEYS}
            self._refresh_values()
            if not self.status.cget("text").startswith("Erreur"):
                self.set_status("Mesure arrêtée.")
        elif kind == "sent":
            self.sending = False
            names = {"a": "Mesure A", "b": "Mesure B", "result": "Résultat"}
            self.set_status(f"{names[event[1]]} envoyé : {event[2]}  "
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
            # l'interface repasse devant après le relevé
            self.root.lift()

    def _refresh_values(self) -> None:
        """Recalcule le résultat et met à jour l'affichage."""
        fmt = self._format()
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
