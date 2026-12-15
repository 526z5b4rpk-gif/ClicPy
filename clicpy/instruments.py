"""Lecture de multimètres en VISA / SCPI et envoi du résultat avec ClicPy.

Appareils pris en charge (détectés avec ``*IDN?``) :

- Keysight / Agilent 34460A, 34461A, 34465A, 34470A, 34410A, 34411A
- Keithley DMM6500, DAQ6510, DMM7510, 2000, 2001, 2010, 2100
  (en jeu de commandes SCPI, pas TSP)
- tout autre appareil SCPI qui répond à ``READ?`` (requête modifiable)

Les appareils sont lus en parallèle (un fil d'exécution chacun), le résultat
est calculé avec une formule (``a / b`` par défaut), mis en forme, puis écrit
dans la fenêtre cible avec :func:`clicpy.fill_field`.

Nécessite ``pyvisa`` et une bibliothèque VISA : ``pyvisa-py`` (pur Python),
Keysight IO Libraries ou NI-VISA.
"""

from __future__ import annotations

import ast
import csv
import json
import operator
import os
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime

from .constants import CLEAR_MODES, TYPE_METHODS

FUNCTIONS = ("VOLT:DC", "VOLT:AC", "CURR:DC", "CURR:AC", "RES", "FRES",
             "FREQ", "PER", "TEMP", "CAP", "DIOD", "CONT")

# Valeur renvoyée par les multimètres en cas de dépassement de calibre (OVLD)
OVERLOAD = 9.9e37


class InstrumentError(RuntimeError):
    """Problème de connexion, de configuration ou de lecture d'un appareil."""


class ConfigError(ValueError):
    """Fichier de configuration invalide."""


# --------------------------------------------------------------------------
# Configuration
# --------------------------------------------------------------------------
@dataclass
class InstrumentConfig:
    name: str
    resource: str                      # ex. TCPIP::192.168.1.10::INSTR
    function: str | None = None        # None : garder le réglage de la face avant
    range: str | float | None = None   # "AUTO" ou une valeur (ex. 10)
    nplc: float | None = None          # temps d'intégration (cycles secteur)
    setup: list[str] = field(default_factory=list)  # commandes SCPI en plus
    query: str | None = None           # requête de lecture (défaut selon modèle)
    timeout_ms: int = 5000


@dataclass
class FormatConfig:
    decimals: int = 6
    decimal_separator: str = "."
    scientific: bool = False
    prefix: str = ""
    suffix: str = ""


@dataclass
class MeasureConfig:
    instruments: list[InstrumentConfig]
    formula: str = "a / b"
    format: FormatConfig = field(default_factory=FormatConfig)
    target: dict | None = None         # options de fill_field (window, x, y...)
    interval: float = 0.0              # secondes entre deux mesures
    count: int = 1                     # nombre de mesures (0 = sans fin)
    csv: str = ""                      # fichier CSV de journalisation
    backend: str = ""                  # "" = automatique, "@py" = pyvisa-py...


_TARGET_KEYS = {"window", "x", "y", "relative", "clear", "enter", "tab",
                "delay", "interval", "method"}


def load_config(path: str) -> MeasureConfig:
    """Lit et vérifie un fichier de configuration JSON."""
    with open(path, encoding="utf-8-sig") as fh:
        try:
            data = json.load(fh)
        except json.JSONDecodeError as exc:
            raise ConfigError(f"{path} : JSON invalide ({exc})") from None
    return parse_config(data)


def parse_config(data: dict) -> MeasureConfig:
    instruments_data = data.get("instruments")
    if not isinstance(instruments_data, dict) or not instruments_data:
        raise ConfigError('Section "instruments" manquante, ex. {"a": {...}, "b": {...}}')

    instruments = []
    for name, opts in instruments_data.items():
        if not name.isidentifier():
            raise ConfigError(f"Nom d'appareil invalide : {name!r} (lettres, chiffres, _)")
        if isinstance(opts, str):
            opts = {"resource": opts}
        unknown = set(opts) - set(InstrumentConfig.__dataclass_fields__) - {"name"}
        if unknown:
            raise ConfigError(f"Appareil {name!r} : option(s) inconnue(s) {sorted(unknown)}")
        if "resource" not in opts:
            raise ConfigError(f'Appareil {name!r} : "resource" manquant '
                              '(ex. "TCPIP::192.168.1.10::INSTR")')
        cfg = InstrumentConfig(name=name, **{k: v for k, v in opts.items() if k != "name"})
        if cfg.function is not None:
            cfg.function = cfg.function.upper()
        instruments.append(cfg)

    fmt_data = data.get("format", {})
    unknown = set(fmt_data) - set(FormatConfig.__dataclass_fields__)
    if unknown:
        raise ConfigError(f"format : option(s) inconnue(s) {sorted(unknown)}")
    fmt = FormatConfig(**fmt_data)

    target = data.get("target")
    if target is not None:
        unknown = set(target) - _TARGET_KEYS
        if unknown:
            raise ConfigError(f"target : option(s) inconnue(s) {sorted(unknown)}")
        for key in ("x", "y"):
            if key not in target:
                raise ConfigError(f'target : "{key}" manquant')
        if target.get("clear", "ctrl-a") not in CLEAR_MODES:
            raise ConfigError(f"target : clear doit être parmi {CLEAR_MODES}")
        if target.get("method", "unicode") not in TYPE_METHODS:
            raise ConfigError(f"target : method doit être parmi {TYPE_METHODS}")

    known = {"instruments", "formula", "format", "target", "interval", "count",
             "csv", "backend",
             "interface"}  # réglages de l'interface graphique, ignorés ici
    unknown = set(data) - known
    if unknown:
        raise ConfigError(f"Option(s) inconnue(s) : {sorted(unknown)}")

    config = MeasureConfig(
        instruments=instruments,
        formula=data.get("formula", "a / b"),
        format=fmt,
        target=target,
        interval=float(data.get("interval", 0)),
        count=int(data.get("count", 1)),
        csv=data.get("csv", ""),
        backend=data.get("backend", ""),
    )
    # Vérifie la formule tout de suite (variables connues, syntaxe autorisée)
    evaluate(config.formula, {i.name: 1.0 for i in instruments})
    return config


# --------------------------------------------------------------------------
# Formule : uniquement + - * / ( ) abs() et les noms des appareils
# --------------------------------------------------------------------------
_BINOPS = {ast.Add: operator.add, ast.Sub: operator.sub,
           ast.Mult: operator.mul, ast.Div: operator.truediv}


def evaluate(formula: str, values: dict[str, float]) -> float:
    """Calcule ``formula`` (ex. ``"a / b"``) sans exécuter de code arbitraire."""
    try:
        tree = ast.parse(formula, mode="eval")
    except SyntaxError:
        raise ConfigError(f"Formule invalide : {formula!r}") from None

    def ev(node):
        if isinstance(node, ast.Expression):
            return ev(node.body)
        if isinstance(node, ast.BinOp) and type(node.op) in _BINOPS:
            left, right = ev(node.left), ev(node.right)
            if isinstance(node.op, ast.Div) and right == 0:
                raise ZeroDivisionError(f"Division par zéro dans {formula!r} ({values})")
            return _BINOPS[type(node.op)](left, right)
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.USub, ast.UAdd)):
            v = ev(node.operand)
            return -v if isinstance(node.op, ast.USub) else v
        if (isinstance(node, ast.Constant) and isinstance(node.value, (int, float))
                and not isinstance(node.value, bool)):
            return float(node.value)
        if isinstance(node, ast.Name):
            if node.id in values:
                return values[node.id]
            raise ConfigError(f"Formule {formula!r} : {node.id!r} inconnu "
                              f"(appareils : {', '.join(values)})")
        if (isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
                and node.func.id == "abs" and len(node.args) == 1 and not node.keywords):
            return abs(ev(node.args[0]))
        raise ConfigError(f"Formule {formula!r} : seuls + - * / ( ) et abs() sont autorisés")

    return ev(tree)


def format_value(value: float, fmt: FormatConfig) -> str:
    text = f"{value:.{fmt.decimals}e}" if fmt.scientific else f"{value:.{fmt.decimals}f}"
    if fmt.decimal_separator != ".":
        text = text.replace(".", fmt.decimal_separator)
    return f"{fmt.prefix}{text}{fmt.suffix}"


# --------------------------------------------------------------------------
# Appareils
# --------------------------------------------------------------------------
def detect_family(idn: str) -> str:
    s = idn.upper()
    if "KEITHLEY" in s or ("TEKTRONIX" in s and "DMM" in s):
        return "keithley"
    if any(m in s for m in ("34460", "34461", "34465", "34470", "34410", "34411")):
        return "keysight"
    return "generic"


def setup_commands(cfg: InstrumentConfig, family: str) -> list[str]:
    """Commandes SCPI de configuration selon le modèle."""
    cmds = []
    func = cfg.function
    if func:
        sens = ":SENS" if family == "keithley" else "SENS"
        if family == "keithley":
            cmds.append(f':SENS:FUNC "{func}"')
        else:
            cmds.append(f"CONF:{func}")
        if cfg.range is not None:
            if str(cfg.range).upper() == "AUTO":
                cmds.append(f"{sens}:{func}:RANG:AUTO ON")
            else:
                cmds.append(f"{sens}:{func}:RANG {cfg.range}")
        if cfg.nplc is not None:
            cmds.append(f"{sens}:{func}:NPLC {cfg.nplc}")
    elif cfg.range is not None or cfg.nplc is not None:
        raise ConfigError(f"Appareil {cfg.name!r} : range et nplc nécessitent \"function\"")
    cmds.extend(cfg.setup)
    return cmds


def default_query(family: str) -> str:
    return ":READ?" if family == "keithley" else "READ?"


def open_resource_manager(backend: str = ""):
    """Ouvre la bibliothèque VISA : celle du système (Keysight IO Libraries,
    NI-VISA) si elle existe, sinon pyvisa-py."""
    try:
        import pyvisa
    except ImportError:
        raise InstrumentError(
            "pyvisa n'est pas installé : pip install pyvisa pyvisa-py") from None
    if backend:
        try:
            return pyvisa.ResourceManager(backend)
        except (OSError, ValueError) as exc:
            raise InstrumentError(f"Bibliothèque VISA {backend!r} introuvable ({exc})") from None
    try:
        return pyvisa.ResourceManager()
    except (OSError, ValueError):
        pass
    try:
        return pyvisa.ResourceManager("@py")
    except (OSError, ValueError):
        raise InstrumentError(
            "Aucune bibliothèque VISA trouvée : installez pyvisa-py "
            "(pip install pyvisa-py) ou Keysight IO Libraries / NI-VISA") from None


class Instrument:
    """Un multimètre connecté (Ethernet, USB, GPIB...)."""

    def __init__(self, cfg: InstrumentConfig, rm):
        self.cfg = cfg
        try:
            self.res = rm.open_resource(cfg.resource)
        except Exception as exc:  # erreurs VISA très variées selon la bibliothèque
            raise InstrumentError(
                f"{cfg.name} : connexion impossible à {cfg.resource} ({exc}). "
                "Vérifiez l'adresse IP, le câble et que l'appareil est allumé.") from None
        self.res.timeout = cfg.timeout_ms
        self.res.read_termination = "\n"
        self.res.write_termination = "\n"
        try:
            # « Device clear » : vide les réponses restées en attente (ex. après
            # une session précédente interrompue au milieu d'une lecture).
            self.res.clear()
        except Exception:
            pass  # non pris en charge par certaines interfaces (SOCKET...)
        self.idn = self.query("*IDN?").strip()
        if not self.idn:
            raise InstrumentError(f"{cfg.name} : aucune réponse à *IDN? sur {cfg.resource}")
        self.family = detect_family(self.idn)
        self.read_query = cfg.query or default_query(self.family)
        self.configure()

    def __str__(self) -> str:
        return f"{self.cfg.name} = {self.idn} ({self.cfg.resource})"

    def write(self, cmd: str) -> None:
        try:
            self.res.write(cmd)
        except Exception as exc:
            raise InstrumentError(f"{self.cfg.name} : échec de l'envoi de {cmd!r} ({exc})") from None

    def query(self, cmd: str) -> str:
        try:
            return self.res.query(cmd)
        except Exception as exc:
            hint = ""
            if "TMO" in str(exc).upper() or "TIMEOUT" in str(exc).upper():
                try:
                    self.res.clear()  # abandonne la requête en attente
                except Exception:
                    pass
                hint = (f" Délai dépassé : lancez « python -m clicpy diag "
                        f"{self.cfg.resource} » pour trouver la cause.")
            raise InstrumentError(
                f"{self.cfg.name} ({self.cfg.resource}) : pas de réponse à {cmd!r} ({exc}).{hint}"
            ) from None

    def configure(self) -> None:
        cmds = setup_commands(self.cfg, self.family)
        if not cmds:
            return
        self.write("*CLS")
        for cmd in cmds:
            self.write(cmd)
        err = self.query("SYST:ERR?").strip()
        if not (err.startswith("0") or err.startswith("+0")):
            hint = ""
            if self.family == "keithley":
                hint = (" Vérifiez que l'appareil est en jeu de commandes SCPI "
                        "(Menu > Système > Paramètres > Jeu de commandes).")
            raise InstrumentError(f"{self.cfg.name} : erreur de configuration : {err}.{hint}")

    def read(self) -> float:
        raw = self.query(self.read_query).strip()
        # Certains formats renvoient « valeur,unité,... » : on garde la valeur
        first = raw.split(",")[0].strip()
        try:
            value = float(first)
        except ValueError:
            raise InstrumentError(f"{self.cfg.name} : réponse inattendue {raw!r}") from None
        if abs(value) >= OVERLOAD:
            raise InstrumentError(f"{self.cfg.name} : dépassement de calibre (OVLD)")
        return value

    def close(self) -> None:
        try:
            self.res.close()
        except Exception:
            pass


class Bench:
    """Ensemble d'appareils ouverts et lus en parallèle.

    ::

        with Bench(config.instruments) as bench:
            values = bench.read()      # {"a": 1.23, "b": 0.5}
    """

    def __init__(self, instruments: list[InstrumentConfig], backend: str = "",
                 partial: bool = False):
        """``partial`` : continuer avec les appareils qui répondent quand
        d'autres sont absents (``failed`` donne la raison, ``reconnect_failed``
        réessaie). Sinon, un seul appareil absent fait tout échouer."""
        self.configs = instruments
        self.backend = backend
        self.partial = partial
        self.failed: dict[str, str] = {}
        self.instruments: dict[str, Instrument] = {}
        self.rm = None
        self.pool = None

    def __enter__(self) -> "Bench":
        self.rm = open_resource_manager(self.backend)
        self.pool = ThreadPoolExecutor(max_workers=len(self.configs),
                                       thread_name_prefix="visa")
        try:
            self._connect(self.configs)
            if self.failed and (not self.partial or not self.instruments):
                raise InstrumentError("\n".join(self.failed.values()))
        except BaseException:
            self.__exit__(None, None, None)
            raise
        return self

    def _connect(self, configs: list[InstrumentConfig]) -> list[str]:
        """Connecte les appareils en parallèle ; renvoie ceux qui ont réussi."""
        # Fil d'exécution dédié par appareil (et non le pool des lectures), pour
        # qu'une reconnexion lente ne retarde pas la lecture des autres.
        pool = ThreadPoolExecutor(max_workers=len(configs), thread_name_prefix="connexion")
        try:
            futures = {cfg.name: pool.submit(Instrument, cfg, self.rm) for cfg in configs}
            return self._collect(futures)
        finally:
            pool.shutdown(wait=False)

    def _collect(self, futures) -> list[str]:
        ok = []
        for name, fut in futures.items():
            try:
                self.instruments[name] = fut.result()
                self.failed.pop(name, None)
                ok.append(name)
            except InstrumentError as exc:
                self.failed[name] = str(exc)
        return ok

    def reconnect_failed(self) -> list[str]:
        """Réessaie les appareils absents ; renvoie ceux qui sont revenus."""
        if not self.failed:
            return []
        return self._connect([c for c in self.configs if c.name in self.failed])

    def read_each(self) -> tuple[dict[str, float], dict[str, str]]:
        """Lit tous les appareils en même temps.

        Renvoie (valeurs, erreurs) : un appareil en erreur n'empêche pas
        d'obtenir la valeur des autres.
        """
        # copie : un appareil peut être reconnecté pendant la lecture
        futures = {name: self.pool.submit(inst.read)
                   for name, inst in list(self.instruments.items())}
        values, errors = {}, {}
        for name, fut in futures.items():
            try:
                values[name] = fut.result()
            except InstrumentError as exc:
                errors[name] = str(exc)
        return values, errors

    def read(self) -> dict[str, float]:
        """Lit tous les appareils en même temps (erreur si l'un échoue)."""
        values, errors = self.read_each()
        if errors:
            raise InstrumentError("\n".join(errors.values()))
        return values

    def __exit__(self, *exc) -> None:
        for inst in self.instruments.values():
            inst.close()
        self.instruments.clear()
        if self.pool is not None:
            self.pool.shutdown(wait=True)
            self.pool = None
        if self.rm is not None:
            try:
                self.rm.close()
            except Exception:
                pass
            self.rm = None


# --------------------------------------------------------------------------
# Boucle de mesure
# --------------------------------------------------------------------------
@dataclass
class Result:
    time: datetime
    values: dict[str, float]
    result: float | None = None
    text: str | None = None
    sent: bool = False
    error: str | None = None


def _send(text: str, target: dict) -> None:
    from .core import fill_field  # Windows uniquement
    opts = dict(target)
    fill_field(opts.pop("window", None), opts.pop("x"), opts.pop("y"), text, **opts)


def _log_csv(path: str, res: Result, names: list[str], fmt: FormatConfig) -> None:
    new = not os.path.exists(path) or os.path.getsize(path) == 0
    sep = fmt.decimal_separator

    def num(v):
        return "" if v is None else repr(float(v)).replace(".", sep)

    # utf-8-sig + ';' : s'ouvre directement dans Excel en français
    with open(path, "a", newline="", encoding="utf-8-sig" if new else "utf-8") as fh:
        writer = csv.writer(fh, delimiter=";")
        if new:
            writer.writerow(["horodatage", *names, "resultat", "envoye", "erreur"])
        writer.writerow([res.time.isoformat(sep=" ", timespec="milliseconds"),
                         *(num(res.values.get(n)) for n in names),
                         num(res.result), "oui" if res.sent else "non", res.error or ""])


def run(config: MeasureConfig, send: bool = True, on_result=None,
        should_stop=None) -> list[Result]:
    """Mesure, calcule et envoie, ``config.count`` fois (0 = sans fin).

    ``send`` : False pour un essai sans écrire dans la fenêtre cible.
    ``on_result(result)`` : appelé après chaque mesure.
    ``should_stop()`` : renvoie True pour arrêter la boucle.

    En mesure unique, une erreur est levée. En mesure répétée, elle est
    signalée (``Result.error``) et la boucle continue.
    """
    if send and not config.target:
        raise ConfigError('Section "target" manquante (fenêtre et coordonnées du champ)')
    names = [i.name for i in config.instruments]
    results = []
    with Bench(config.instruments, config.backend) as bench:
        n = 0
        while config.count == 0 or n < config.count:
            if should_stop and should_stop():
                break
            start = time.monotonic()
            res = Result(time=datetime.now(), values={})
            try:
                res.values = bench.read()
                res.result = evaluate(config.formula, res.values)
                res.text = format_value(res.result, config.format)
                if send:
                    _send(res.text, config.target)
                    res.sent = True
            except (InstrumentError, ZeroDivisionError, OSError, LookupError,
                    RuntimeError) as exc:
                res.error = str(exc)
                if config.count == 1:
                    if config.csv:
                        _log_csv(config.csv, res, names, config.format)
                    raise
            if config.csv:
                _log_csv(config.csv, res, names, config.format)
            results.append(res)
            if on_result:
                on_result(res)
            n += 1
            if config.count == 0 or n < config.count:
                remaining = config.interval - (time.monotonic() - start)
                while remaining > 0:
                    if should_stop and should_stop():
                        return results
                    time.sleep(min(remaining, 0.1))
                    remaining = config.interval - (time.monotonic() - start)
    return results


def identify(resources: list[str], backend: str = "", timeout_ms: int = 5000) -> list[str]:
    """Interroge ``*IDN?`` sur chaque adresse, en parallèle."""
    rm = open_resource_manager(backend)

    def one(resource):
        try:
            res = rm.open_resource(resource)
            res.timeout = timeout_ms
            res.read_termination = res.write_termination = "\n"
            try:
                idn = res.query("*IDN?").strip()
                return f"{resource}  ->  {idn or 'ERREUR : réponse vide'}"
            finally:
                res.close()
        except Exception as exc:
            return f"{resource}  ->  ERREUR : {exc}"

    try:
        with ThreadPoolExecutor(max_workers=max(1, len(resources))) as pool:
            return list(pool.map(one, resources))
    finally:
        rm.close()
