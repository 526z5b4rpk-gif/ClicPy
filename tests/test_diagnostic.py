"""Network diagnostics, with a fake SCPI multimeter on 127.0.0.1:5025
(real TCP socket, real pyvisa-py library)."""
import os
import socketserver
import sys
import threading
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from clicpy import diagnostic as d  # noqa: E402

try:
    import pyvisa_py  # noqa: F401
    HAS_PYVISA_PY = True
except ImportError:
    HAS_PYVISA_PY = False


class FakeInstrument(socketserver.StreamRequestHandler):
    """mode "scpi": answers normally; "tsp": only *IDN?
    (like a DMM6500 with the TSP command set)."""

    def handle(self):
        for raw in self.rfile:
            cmd = raw.decode().strip().upper()
            if cmd == "*IDN?":
                reply = "KEITHLEY INSTRUMENTS,MODEL DMM6500,0451,1.7.12b"
            elif self.server.mode == "scpi" and cmd == "SYST:ERR?":
                reply = '0,"No error;0;0 0"'
            elif self.server.mode == "scpi" and cmd == ":READ?":
                reply = "+1.234567E+00"
            else:
                continue  # no answer: causes a timeout
            self.wfile.write(reply.encode() + b"\n")


class Server(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True


def start_server(mode):
    try:
        srv = Server(("127.0.0.1", 5025), FakeInstrument)
    except OSError:
        raise unittest.SkipTest("port 5025 unavailable")
    srv.mode = mode
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


class TestTools(unittest.TestCase):
    def test_host(self):
        self.assertEqual(d.host_of("TCPIP0::192.168.1.10::inst0::INSTR"), "192.168.1.10")
        self.assertEqual(d.host_of("TCPIP::10.0.0.5::5025::SOCKET"), "10.0.0.5")
        self.assertEqual(d.host_of(" 192.168.1.10 "), "192.168.1.10")


@unittest.skipUnless(HAS_PYVISA_PY, "pyvisa-py not installed")
class TestDiagnostic(unittest.TestCase):
    def run_diag(self, mode):
        srv = start_server(mode)
        try:
            return "\n".join(d.diagnose("127.0.0.1", backend="@py", timeout_ms=800,
                                        port_timeout=0.5))
        finally:
            srv.shutdown()
            srv.server_close()

    def test_scpi_instrument(self):
        report = self.run_diag("scpi")
        self.assertRegex(report, r"5025 raw SCPI \(::5025::SOCKET\) +: open")
        self.assertIn("*IDN? : OK KEITHLEY", report)
        self.assertIn(":READ?    : OK", report)
        self.assertIn("Works with: TCPIP0::127.0.0.1::5025::SOCKET", report)

    def test_dmm6500_in_tsp(self):
        report = self.run_diag("tsp")
        self.assertIn("TSP mode", report)
        self.assertIn("Command Set = SCPI", report)

    def test_no_port(self):
        # 192.0.2.1: address reserved for documentation, never answers
        report = "\n".join(d.diagnose("192.0.2.1", backend="@py", port_timeout=0.3))
        self.assertIn("no port answers", report)

    def test_scpi_command(self):
        import subprocess
        srv = start_server("scpi")
        try:
            out = subprocess.run(
                [sys.executable, "-m", "clicpy", "scpi", "TCPIP0::127.0.0.1::5025::SOCKET",
                 "*IDN?", "*CLS", ":READ?", "--backend", "@py"],
                cwd=os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                capture_output=True, text=True, encoding="utf-8",
                env={**os.environ, "PYTHONIOENCODING": "utf-8"}, timeout=30)
        finally:
            srv.shutdown()
            srv.server_close()
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertIn("*IDN?  ->  KEITHLEY", out.stdout)
        self.assertIn("*CLS  (sent)", out.stdout)
        self.assertIn(":READ?  ->  +1.234567E+00", out.stdout)


if __name__ == "__main__":
    unittest.main()
