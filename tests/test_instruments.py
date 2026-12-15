"""Tests de la lecture des multimètres, avec des appareils simulés (pyvisa-sim).

Fonctionnent sur tous les systèmes. Le test complet (mesure + envoi dans une
fenêtre) ne tourne que sous Windows.
"""
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from clicpy import instruments as ins  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
SIM = os.path.join(HERE, "sim_instruments.yaml") + "@sim"

try:
    import pyvisa_sim  # noqa: F401
    HAS_SIM = True
except ImportError:
    HAS_SIM = False


def config(**overrides):
    data = {
        "backend": SIM,
        "instruments": {
            # SIM:VAL remet la valeur simulée (l'état du simulateur est
            # partagé entre les tests)
            "a": {"resource": "TCPIP::192.168.1.10::INSTR", "function": "VOLT:DC",
                  "setup": ["SIM:VAL 1.000000e+01"]},
            "b": {"resource": "TCPIP::192.168.1.11::INSTR",
                  "setup": ["SIM:VAL 4.000000e+00"]},
        },
        "formula": "a / b",
        "format": {"decimals": 4, "decimal_separator": ","},
    }
    data.update(overrides)
    return ins.parse_config(data)


class TestFormule(unittest.TestCase):
    def test_division(self):
        self.assertEqual(ins.evaluate("a / b", {"a": 10.0, "b": 4.0}), 2.5)

    def test_expression(self):
        self.assertAlmostEqual(ins.evaluate("abs(a - b) / b * 100", {"a": 9, "b": 10}), 10.0)

    def test_division_par_zero(self):
        with self.assertRaises(ZeroDivisionError):
            ins.evaluate("a / b", {"a": 1.0, "b": 0.0})

    def test_code_interdit(self):
        for f in ("__import__('os')", "a.real", "open('x')", "a ** b", "c / a"):
            with self.subTest(f=f), self.assertRaises(ins.ConfigError):
                ins.evaluate(f, {"a": 1.0, "b": 2.0})

    def test_format(self):
        fmt = ins.FormatConfig(decimals=3, decimal_separator=",", suffix=" V")
        self.assertEqual(ins.format_value(2.5, fmt), "2,500 V")
        self.assertEqual(ins.format_value(-0.00012, ins.FormatConfig(decimals=2, scientific=True)),
                         "-1.20e-04")


class TestConfig(unittest.TestCase):
    def test_exemple_valide(self):
        cfg = ins.load_config(os.path.join(HERE, "..", "exemples", "mesure.json"))
        self.assertEqual([i.name for i in cfg.instruments], ["a", "b"])

    def test_erreurs(self):
        with self.assertRaises(ins.ConfigError):
            ins.parse_config({"instruments": {}})
        with self.assertRaises(ins.ConfigError):
            ins.parse_config({"instruments": {"a": {"resource": "x", "fonction": "RES"}}})
        with self.assertRaises(ins.ConfigError):
            ins.parse_config({"instruments": {"a": "x"}, "formula": "a / b"})

    def test_commandes(self):
        cfg = ins.InstrumentConfig("a", "x", function="VOLT:DC", range="AUTO", nplc=1)
        self.assertEqual(ins.setup_commands(cfg, "keysight"),
                         ["CONF:VOLT:DC", "SENS:VOLT:DC:RANG:AUTO ON", "SENS:VOLT:DC:NPLC 1"])
        self.assertEqual(ins.setup_commands(cfg, "keithley"),
                         [':SENS:FUNC "VOLT:DC"', ":SENS:VOLT:DC:RANG:AUTO ON",
                          ":SENS:VOLT:DC:NPLC 1"])

    def test_detection(self):
        self.assertEqual(ins.detect_family("Keysight Technologies,34465A,MY1,A.03"), "keysight")
        self.assertEqual(ins.detect_family("KEITHLEY INSTRUMENTS,MODEL DMM6500,1,1.7"), "keithley")
        self.assertEqual(ins.detect_family("ACME,X1,0,1"), "generic")


@unittest.skipUnless(HAS_SIM, "pyvisa-sim non installé")
class TestAppareilsSimules(unittest.TestCase):
    def test_lecture_parallele(self):
        cfg = config()
        with ins.Bench(cfg.instruments, cfg.backend) as bench:
            self.assertEqual(bench.instruments["a"].family, "keysight")
            self.assertEqual(bench.instruments["b"].family, "keithley")
            self.assertEqual(bench.read(), {"a": 10.0, "b": 4.0})

    def test_run_sans_envoi(self):
        results = ins.run(config(count=3), send=False)
        self.assertEqual(len(results), 3)
        self.assertEqual(results[0].text, "2,5000")
        self.assertFalse(results[0].sent)

    def test_csv(self):
        path = os.path.join(tempfile.mkdtemp(), "mesures.csv")
        ins.run(config(count=2, csv=path), send=False)
        with open(path, encoding="utf-8-sig") as fh:
            lines = fh.read().splitlines()
        self.assertEqual(lines[0], "horodatage;a;b;resultat;envoye;erreur")
        self.assertEqual(len(lines), 3)
        self.assertIn(";10,0;4,0;2,5;non;", lines[1])

    def test_division_par_zero(self):
        cfg = config()
        cfg.instruments[1].setup = ["SIM:VAL 0.000000e+00"]
        with self.assertRaises(ZeroDivisionError):
            ins.run(cfg, send=False)

    def test_depassement_calibre(self):
        cfg = config()
        cfg.instruments[0].setup = ["SIM:VAL 9.900000e+37"]
        with self.assertRaises(ins.InstrumentError) as ctx:
            ins.run(cfg, send=False)
        self.assertIn("OVLD", str(ctx.exception))

    def test_fonction_refusee(self):
        cfg = config()
        cfg.instruments[1].function = "TEMP"   # non prévu dans le simulateur
        with self.assertRaises(ins.InstrumentError) as ctx:
            ins.run(cfg, send=False)
        self.assertIn("SCPI", str(ctx.exception))

    def test_adresse_inconnue(self):
        cfg = config()
        cfg.instruments[0].resource = "TCPIP::192.168.1.99::INSTR"
        with self.assertRaises(ins.InstrumentError):
            ins.run(cfg, send=False)

    def test_un_seul_appareil(self):
        # Configuration à un seul appareil : formule sur « a » uniquement
        cfg = ins.parse_config({"backend": SIM, "formula": "a * 2",
                                "instruments": {"a": {"resource": "TCPIP::192.168.1.10::INSTR",
                                                      "setup": ["SIM:VAL 1.000000e+01"]}}})
        self.assertEqual(ins.run(cfg, send=False)[0].result, 20.0)

    def test_appareil_absent_mode_partiel(self):
        cfg = config()
        cfg.instruments[1].resource = "TCPIP::192.168.1.99::INSTR"
        with self.assertRaises(ins.InstrumentError):      # mode strict
            with ins.Bench(cfg.instruments, cfg.backend):
                pass
        with ins.Bench(cfg.instruments, cfg.backend, partial=True) as bench:
            self.assertEqual(list(bench.instruments), ["a"])
            self.assertIn("b", bench.failed)
            values, errors = bench.read_each()
            self.assertEqual(values, {"a": 10.0})
            self.assertEqual(bench.reconnect_failed(), [])  # toujours absent

    def test_aucun_appareil_mode_partiel(self):
        cfg = config()
        for inst in cfg.instruments:
            inst.resource = "TCPIP::192.168.1.99::INSTR"
        with self.assertRaises(ins.InstrumentError):
            with ins.Bench(cfg.instruments, cfg.backend, partial=True):
                pass

    def test_idn(self):
        lines = ins.identify(["TCPIP::192.168.1.10::INSTR", "TCPIP::192.168.1.11::INSTR"],
                             backend=SIM)
        self.assertIn("34465A", lines[0])
        self.assertIn("DMM6500", lines[1])

    def test_ligne_de_commande(self):
        path = os.path.join(tempfile.mkdtemp(), "cfg.json")
        with open(path, "w", encoding="utf-8") as fh:
            json.dump({"backend": SIM,
                       "instruments": {"a": "TCPIP::192.168.1.10::INSTR",
                                       "b": "TCPIP::192.168.1.11::INSTR"},
                       "format": {"decimals": 2}}, fh)
        out = subprocess.run([sys.executable, "-m", "clicpy", "mesure", path, "--test"],
                             cwd=os.path.dirname(HERE), capture_output=True, text=True,
                             encoding="utf-8", env={**os.environ, "PYTHONIOENCODING": "utf-8"})
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertIn("a / b = 2.50", out.stdout)


@unittest.skipUnless(HAS_SIM and sys.platform == "win32", "Windows + pyvisa-sim")
class TestChaineComplete(unittest.TestCase):
    """Mesure simulée -> calcul -> saisie dans un vrai champ Tkinter."""

    def test_mesure_et_envoi(self):
        import clicpy
        title = f"Mesure {os.getpid()}"
        out = os.path.join(tempfile.mkdtemp(), "champ.txt")
        proc = subprocess.Popen([sys.executable, os.path.join(HERE, "cible_tk.py"), title, out])
        try:
            deadline = time.monotonic() + 15
            while True:
                try:
                    clicpy.find_window(title, exact=True)
                    break
                except LookupError:
                    self.assertLess(time.monotonic(), deadline, "fenêtre absente")
                    time.sleep(0.2)
            time.sleep(0.5)
            cfg = config(target={"window": title, "x": 60, "y": 35, "enter": True,
                                 "delay": 0.2})
            results = ins.run(cfg, send=True)
            self.assertTrue(results[0].sent)
            proc.wait(timeout=10)
            with open(out, encoding="utf-8") as fh:
                self.assertEqual(fh.read(), "2,5000")
        finally:
            if proc.poll() is None:
                proc.kill()


if __name__ == "__main__":
    unittest.main()
