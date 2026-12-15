"""Diagnose the Ethernet connection to a SCPI instrument.

Tests, from the simplest to the most complete:
1. the instrument's network ports (web, VXI-11, HiSLIP, SCPI socket);
2. an *IDN? query over a raw socket (port 5025), without VISA;
3. *IDN?, SYST:ERR? and a reading through VISA, with ::INSTR and ::SOCKET;
and gives the likely cause on failure.
"""

from __future__ import annotations

import re
import socket
import time

PORTS = {80: "web page", 111: "VXI-11 (::INSTR)", 4880: "HiSLIP (::hislip0::INSTR)",
         5025: "raw SCPI (::5025::SOCKET)"}


def host_of(target: str) -> str:
    """'TCPIP0::192.168.1.10::INSTR' or '192.168.1.10' -> '192.168.1.10'."""
    m = re.match(r"^\s*TCPIP\d*::([^:]+)::", target, re.IGNORECASE)
    return m.group(1) if m else target.strip()


def port_open(host: str, port: int, timeout: float = 2.0) -> bool:
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def raw_query(host: str, command: str, port: int = 5025, timeout: float = 3.0) -> str:
    """Send a SCPI query over a raw socket and read one line of answer."""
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
    """Test a VISA address; return (lines, idn or None, read_ok, tsp)."""
    lines, idn, read_ok, tsp = [], None, False, False
    try:
        start = time.monotonic()
        res = rm.open_resource(resource)
        res.timeout = timeout_ms
        res.read_termination = res.write_termination = "\n"
    except Exception as exc:
        return [f"    open      : FAILED ({exc})"], None, False, False
    try:
        try:
            idn = res.query("*IDN?").strip()
            lines.append(f"    *IDN?     : OK ({(time.monotonic() - start) * 1000:.0f} ms) {idn}")
        except Exception as exc:
            lines.append(f"    *IDN?     : FAILED ({exc})")
            return lines, None, False, False
        keithley = "KEITHLEY" in idn.upper()
        try:
            err = res.query("SYST:ERR?").strip()
            lines.append(f"    SYST:ERR? : OK {err}")
        except Exception as exc:
            lines.append(f"    SYST:ERR? : FAILED ({exc})")
            _clear(res)
            if keithley:
                tsp = True
                lines.append("    -> *IDN? answers but not SYST:ERR?: the DMM6500 is very "
                             "likely in TSP mode (reading not tested).")
                return lines, idn, False, True
        query = read_query or (":READ?" if keithley else "READ?")
        try:
            res.timeout = timeout_ms * 3  # a measurement may be slow
            start = time.monotonic()
            value = res.query(query).strip()
            duration = (time.monotonic() - start) * 1000
            lines.append(f"    {query:<9} : OK ({duration:.0f} ms) {value}")
            read_ok = True
            if duration > timeout_ms * 0.8:
                lines.append(f"    -> the reading takes {duration:.0f} ms: increase "
                             f"\"timeout_ms\" (currently {timeout_ms}).")
        except Exception as exc:
            lines.append(f"    {query:<9} : FAILED ({exc})")
            _clear(res)
            try:
                err = res.query("SYST:ERR?").strip()
                lines.append(f"    error reported by the instrument: {err}")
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
    """Generate the lines of the diagnostic report for ``target``."""
    host = host_of(target)
    yield f"Instrument: {host}"
    yield ""
    yield "1. Network ports"
    opened = {}
    for port, label in PORTS.items():
        opened[port] = port_open(host, port, port_timeout)
        yield f"  {port:>5} {label:<28} : {'open' if opened[port] else 'closed / unreachable'}"
    if not any(opened.values()):
        yield "  -> no port answers: check the IP address, the cable, and that the PC"
        yield "     and the instrument are on the same network (ping " + host + ")."
        return

    yield ""
    yield "2. SCPI over a raw socket (port 5025, without VISA)"
    raw_ok = False
    if opened[5025]:
        try:
            idn = raw_query(host, "*IDN?", timeout=timeout_ms / 1000)
            raw_ok = bool(idn)
            yield f"  *IDN? : {'OK ' + idn if idn else 'empty answer'}"
        except OSError as exc:
            yield f"  *IDN? : FAILED ({exc})"
    else:
        yield "  port 5025 closed: the SCPI socket is disabled in the instrument's LAN settings."

    yield ""
    yield "3. VISA"
    try:
        from .instruments import open_resource_manager
        rm = open_resource_manager(backend)
    except Exception as exc:
        yield f"  VISA library: FAILED ({exc})"
        return
    try:
        yield f"  library: {rm.visalib}"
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
        yield f"  Works with: {working[0]}"
        yield "  -> use this address in \"resource\" (or in the GUI)."
    elif tsp_seen:
        yield "  The DMM6500 is in TSP mode: it answers *IDN? but not the other"
        yield "  SCPI commands (hence VI_ERROR_TMO). On the front panel:"
        yield "  Menu > System > Settings > Command Set = SCPI, then restart"
        yield "  the instrument."
    elif idn_ok:
        yield f"  The connection works ({idn_ok[0]}) but the reading fails:"
        yield "  - measurement too slow (high NPLC, filter): increase \"timeout_ms\";"
        yield "  - manual/external trigger (34465A): TRIG:SOUR IMM in \"setup\";"
        yield "  - unknown read query: check \"query\";"
        yield "  - see the error reported by the instrument above."
    elif raw_ok:
        yield "  The instrument answers over a raw socket but not through VISA:"
        yield f"  -> try \"TCPIP0::{host}::5025::SOCKET\", or install Keysight IO"
        yield "     Libraries / NI-VISA if VISA itself is the problem."
    else:
        yield "  The instrument does not answer SCPI commands. Things to check:"
        yield "  - Keithley DMM6500: Menu > System > Settings > Command Set = SCPI"
        yield "    (restart required);"
        yield "  - close the web page if it took control of the instrument"
        yield "    (\"Virtual Front Panel\" / \"Control Instrument\");"
        yield "  - check in the LAN settings that VXI-11 and socket 5025 are enabled."
