"""Test de l'interface : mesures simulées, puis envoi de A et du résultat
dans un vrai champ Tkinter (Windows uniquement)."""
import os
import subprocess
import sys
import tempfile
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

HERE = os.path.dirname(os.path.abspath(__file__))
SIM = os.path.join(HERE, "sim_instruments.yaml") + "@sim"

try:
    import tkinter  # noqa: F401
    import pyvisa_sim  # noqa: F401
    OK = True
except ImportError:
    OK = False


class TestModele(unittest.TestCase):
    @unittest.skipUnless(OK, "tkinter + pyvisa-sim")
    def test_nom_court(self):
        from clicpy.gui import short_model
        self.assertEqual(short_model("KEITHLEY INSTRUMENTS,MODEL DMM6500,0451,1.7"),
                         "Keithley DMM6500")
        self.assertEqual(short_model("Keysight Technologies,34465A,MY1,A.03"),
                         "Keysight 34465A")


@unittest.skipUnless(OK and sys.platform == "win32", "Windows + tkinter + pyvisa-sim")
class TestInterface(unittest.TestCase):
    def setUp(self):
        import tkinter as tk
        from clicpy.gui import App
        self.tmp = tempfile.mkdtemp()
        self.root = tk.Tk()
        self.app = App(self.root, {
            "backend": SIM,
            "instruments": {
                "a": {"resource": "TCPIP::192.168.1.10::INSTR", "function": "VOLT:DC",
                      "setup": ["SIM:VAL 1.000000e+01"]},
                "b": {"resource": "TCPIP::192.168.1.11::INSTR",
                      "setup": ["SIM:VAL 4.000000e+00"]},
            },
            "format": {"decimals": 3, "decimal_separator": ","},
            "interval": 0.2,
        }, settings_file=os.path.join(self.tmp, "reglages.json"))

    def tearDown(self):
        try:
            self.app.close()
        except Exception:
            pass

    def pump(self, condition, timeout=10.0):
        deadline = time.monotonic() + timeout
        while not condition():
            self.assertLess(time.monotonic(), deadline, self.app.status.cget("text"))
            self.root.update()
            time.sleep(0.02)

    def send_to_target(self, key):
        import clicpy
        title = f"Cible GUI {key} {os.getpid()}"
        out = os.path.join(self.tmp, f"{key}.txt")
        proc = subprocess.Popen([sys.executable, os.path.join(HERE, "cible_tk.py"), title, out])
        try:
            def found():
                try:
                    clicpy.find_window(title, exact=True)
                    return True
                except LookupError:
                    return False
            self.pump(found, 15)
            time.sleep(0.5)
            self.app.window_var.set(title)
            self.app.x_var.set("60")
            self.app.y_var.set("35")
            self.app.enter_var.set(True)
            self.app.send(key)
            self.pump(lambda: not self.app.sending)
            proc.wait(timeout=10)
            with open(out, encoding="utf-8") as fh:
                return fh.read()
        finally:
            if proc.poll() is None:
                proc.kill()

    def test_affichage_et_envoi(self):
        self.app.start()
        self.pump(lambda: self.app.latest["result"] is not None)
        self.assertEqual(self.app.value_labels["a"].cget("text"), "10,000 V")
        self.assertEqual(self.app.value_labels["b"].cget("text"), "4,000")
        self.assertEqual(self.app.value_labels["result"].cget("text"), "2,500")
        self.assertEqual(str(self.app.idn_labels["b"].cget("text")), "Keithley DMM6500")

        self.assertEqual(self.send_to_target("result"), "2,500")
        self.assertIn("envoyé", self.app.status.cget("text"))
        self.assertEqual(self.send_to_target("a"), "10,000")

        self.app.stop()
        self.pump(lambda: self.app.worker is None)
        self.assertEqual(str(self.app.send_buttons["a"].cget("state")), "disabled")

    def test_un_appareil_absent(self):
        # B renseigné mais absent : A s'affiche quand même et peut être envoyé
        self.app.resource_vars["b"].set("TCPIP::192.168.1.99::INSTR")
        self.app.start()
        self.pump(lambda: self.app.latest["a"] is not None)
        self.assertEqual(self.app.value_labels["a"].cget("text"), "10,000 V")
        self.assertEqual(self.app.value_labels["b"].cget("text"), "—")
        self.assertEqual(self.app.value_labels["result"].cget("text"), "—")
        self.assertEqual(str(self.app.idn_labels["b"].cget("text")), "non connecté")
        self.assertNotEqual(self.app.error_labels["b"].cget("text"), "")
        self.assertIn("B absent", self.app.status.cget("text"))
        self.assertEqual(self.send_to_target("a"), "10,000")

    def test_une_seule_adresse(self):
        self.app.resource_vars["b"].set("")
        self.app.start()
        self.pump(lambda: self.app.latest["a"] is not None)
        self.assertEqual(self.app.value_labels["a"].cget("text"), "10,000 V")
        self.assertEqual(str(self.app.send_buttons["b"].cget("state")), "disabled")

    def test_erreur_connexion(self):
        # Aucun appareil ne répond : message d'erreur et arrêt
        self.app.resource_vars["a"].set("TCPIP::192.168.1.99::INSTR")
        self.app.resource_vars["b"].set("TCPIP::192.168.1.98::INSTR")
        self.app.start()
        self.pump(lambda: self.app.worker is None)
        self.assertIn("Erreur", self.app.status.cget("text"))


if __name__ == "__main__":
    unittest.main()
