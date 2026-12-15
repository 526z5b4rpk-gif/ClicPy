"""Diagnostic de la connexion Ethernet à un appareil SCPI.

Teste, du plus simple au plus complet :
1. les ports réseau de l'appareil (web, VXI-11, HiSLIP, socket SCPI) ;
2. une requête *IDN? en socket brut (port 5025), sans passer par VISA ;
3. *IDN?, SYST:ERR? et la lecture via VISA, en ::INSTR et en ::SOCKET ;
et donne la cause probable en cas d'échec.
"""

from __future__ import annotations

import re
import socket
import time

PORTS = {80: "page web", 111: "VXI-11 (::INSTR)", 4880: "HiSLIP (::hislip0::INSTR)",
         5025: "SCPI brut (::5025::SOCKET)"}


def host_of(target: str) -> str:
    """« TCPIP0::192.168.1.10::INSTR » ou « 192.168.1.10 » -> « 192.168.1.10 »."""
    m = re.match(r"^\s*TCPIP\d*::([^:]+)::", target, re.IGNORECASE)
    return m.group(1) if m else target.strip()


def port_open(host: str, port: int, timeout: float = 2.0) -> bool:
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def raw_query(host: str, command: str, port: int = 5025, timeout: float = 3.0) -> str:
    """Envoie une requête SCPI en socket brut et lit une ligne de réponse."""
    with socket.create_connection((host, port), timeout=timeout) as sock:
        sock.settimeout(timeout)
        sock.sendall(command.encode("ascii") + b"\n")
        data = b""
        while not data.endswith(b"\n"):
            chunk = sock.recv(4096)
            if not chunk:
                break
            data += chunk
        return data.decode("ascii", errors="replace").strip()


def _visa_steps(rm, resource: str, timeout_ms: int, read_query: str | None):
    """Teste une adresse VISA ; renvoie (lignes, idn ou None, lecture_ok, tsp)."""
    lines, idn, read_ok, tsp = [], None, False, False
    try:
        start = time.monotonic()
        res = rm.open_resource(resource)
        res.timeout = timeout_ms
        res.read_termination = res.write_termination = "\n"
    except Exception as exc:
        return [f"    ouverture : ÉCHEC ({exc})"], None, False, False
    try:
        try:
            idn = res.query("*IDN?").strip()
            lines.append(f"    *IDN?     : OK ({(time.monotonic() - start) * 1000:.0f} ms) {idn}")
        except Exception as exc:
            lines.append(f"    *IDN?     : ÉCHEC ({exc})")
            return lines, None, False, False
        keithley = "KEITHLEY" in idn.upper()
        try:
            err = res.query("SYST:ERR?").strip()
            lines.append(f"    SYST:ERR? : OK {err}")
        except Exception as exc:
            lines.append(f"    SYST:ERR? : ÉCHEC ({exc})")
            _clear(res)
            if keithley:
                tsp = True
                lines.append("    -> *IDN? répond mais pas SYST:ERR? : le DMM6500 est très "
                             "probablement en mode TSP (lecture non testée).")
                return lines, idn, False, True
        query = read_query or (":READ?" if keithley else "READ?")
        try:
            res.timeout = timeout_ms * 3  # une mesure peut être lente
            start = time.monotonic()
            value = res.query(query).strip()
            duration = (time.monotonic() - start) * 1000
            lines.append(f"    {query:<9} : OK ({duration:.0f} ms) {value}")
            read_ok = True
            if duration > timeout_ms * 0.8:
                lines.append(f"    -> la lecture prend {duration:.0f} ms : augmentez "
                             f"\"timeout_ms\" (actuellement {timeout_ms}).")
        except Exception as exc:
            lines.append(f"    {query:<9} : ÉCHEC ({exc})")
            _clear(res)
            try:
                err = res.query("SYST:ERR?").strip()
                lines.append(f"    erreur signalée par l'appareil : {err}")
            except Exception:
                pass
    finally:
        try:
            res.close()
        except Exception:
            pass
    return lines, idn, read_ok, tsp


def _clear(res) -> None:
    try:
        res.clear()
    except Exception:
        pass


def diagnose(target: str, backend: str = "", timeout_ms: int = 5000,
             read_query: str | None = None, port_timeout: float = 2.0):
    """Génère les lignes du rapport de diagnostic pour ``target``."""
    host = host_of(target)
    yield f"Appareil : {host}"
    yield ""
    yield "1. Ports réseau"
    opened = {}
    for port, label in PORTS.items():
        opened[port] = port_open(host, port, port_timeout)
        yield f"  {port:>5} {label:<28} : {'ouvert' if opened[port] else 'fermé / inaccessible'}"
    if not any(opened.values()):
        yield "  -> aucun port ne répond : vérifiez l'adresse IP, le câble, et que le PC"
        yield "     et l'appareil sont sur le même réseau (ping " + host + ")."
        return

    yield ""
    yield "2. SCPI en socket brut (port 5025, sans VISA)"
    raw_ok = False
    if opened[5025]:
        try:
            idn = raw_query(host, "*IDN?", timeout=timeout_ms / 1000)
            raw_ok = bool(idn)
            yield f"  *IDN? : {'OK ' + idn if idn else 'réponse vide'}"
        except OSError as exc:
            yield f"  *IDN? : ÉCHEC ({exc})"
    else:
        yield "  port 5025 fermé : le socket SCPI est désactivé dans les réglages LAN de l'appareil."

    yield ""
    yield "3. VISA"
    try:
        from .instruments import open_resource_manager
        rm = open_resource_manager(backend)
    except Exception as exc:
        yield f"  bibliothèque VISA : ÉCHEC ({exc})"
        return
    try:
        yield f"  bibliothèque : {rm.visalib}"
        results, idn_ok, tsp_seen = {}, [], False
        candidates = []
        if target.upper().startswith("TCPIP"):
            candidates.append(target.strip())
        for res in (f"TCPIP0::{host}::inst0::INSTR", f"TCPIP0::{host}::5025::SOCKET"):
            if res.upper() not in (c.upper() for c in candidates):
                candidates.append(res)
        for resource in candidates:
            yield f"  {resource}"
            lines, idn, read_ok, tsp = _visa_steps(rm, resource, timeout_ms, read_query)
            yield from lines
            results[resource] = read_ok
            if idn:
                idn_ok.append(resource)
            tsp_seen = tsp_seen or tsp
    finally:
        try:
            rm.close()
        except Exception:
            pass

    yield ""
    yield "Conclusion"
    working = [r for r, ok in results.items() if ok]
    if working:
        yield f"  Fonctionne avec : {working[0]}"
        yield "  -> utilisez cette adresse dans \"resource\" (ou dans l'interface)."
    elif tsp_seen:
        yield "  Le DMM6500 est en mode TSP : il répond à *IDN? mais pas aux autres"
        yield "  commandes SCPI (d'où VI_ERROR_TMO). Sur la face avant :"
        yield "  Menu > Système > Paramètres > Jeu de commandes = SCPI, puis redémarrez"
        yield "  l'appareil."
    elif idn_ok:
        yield f"  La connexion fonctionne ({idn_ok[0]}) mais la lecture échoue :"
        yield "  - mesure trop lente (NPLC élevé, filtre) : augmentez \"timeout_ms\" ;"
        yield "  - déclenchement manuel/externe (34465A) : TRIG:SOUR IMM dans \"setup\" ;"
        yield "  - requête de lecture inconnue : vérifiez \"query\" ;"
        yield "  - voir l'erreur signalée par l'appareil ci-dessus."
    elif raw_ok:
        yield "  L'appareil répond en socket brut mais pas via VISA :"
        yield f"  -> essayez \"TCPIP0::{host}::5025::SOCKET\", ou installez Keysight IO"
        yield "     Libraries / NI-VISA si VISA lui-même pose problème."
    else:
        yield "  L'appareil ne répond pas aux commandes SCPI. Pistes :"
        yield "  - Keithley DMM6500 : Menu > Système > Paramètres > Jeu de commandes = SCPI"
        yield "    (redémarrage nécessaire) ;"
        yield "  - fermez la page web si elle a pris le contrôle de l'appareil"
        yield "    (« Virtual Front Panel » / « Control Instrument ») ;"
        yield "  - vérifiez dans les réglages LAN que VXI-11 et le socket 5025 sont activés."
