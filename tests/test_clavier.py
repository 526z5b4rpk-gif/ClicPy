"""Clavier virtuel : de vrais clics de souris sur les touches doivent écrire
dans le champ d'une autre application, sans lui prendre le focus."""
import os
import subprocess
import sys
import tempfile
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

HERE = os.path.dirname(os.path.abspath(__file__))

try:
    import tkinter  # noqa: F401
    HAS_TK = True
except ImportError:
    HAS_TK = False


@unittest.skipUnless(HAS_TK and sys.platform == "win32", "Windows + tkinter")
class TestClavier(unittest.TestCase):
    def setUp(self):
        import tkinter as tk
        import clicpy
        from clicpy.clavier import Keypad
        self.tmp = tempfile.mkdtemp()
        self.out = os.path.join(self.tmp, "champ.txt")
        self.title = f"Cible clavier {os.getpid()}"
        # Fenêtre cible en (200, 200) ; clavier à droite, sans chevauchement
        self.proc = subprocess.Popen([sys.executable, os.path.join(HERE, "cible_tk.py"),
                                      self.title, self.out])
        deadline = time.monotonic() + 15
        while True:
            try:
                clicpy.find_window(self.title, exact=True)
                break
            except LookupError:
                self.assertLess(time.monotonic(), deadline, "fenêtre cible absente")
                time.sleep(0.2)
        self.root = tk.Tk()
        self.pad = Keypad(self.root, {"position": "+700+200", "separator": ","},
                          settings_file=os.path.join(self.tmp, "clavier.json"))
        self.pump(0.5)

    def tearDown(self):
        try:
            self.pad.close()
        except Exception:
            pass
        if self.proc.poll() is None:
            self.proc.kill()

    def pump(self, seconds):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            self.root.update()
            time.sleep(0.02)

    def tap(self, action):
        """Vrai clic de souris au centre de la touche."""
        from clicpy import winapi as w
        btn = self.pad.buttons[action]
        x = btn.winfo_rootx() + btn.winfo_width() // 2
        y = btn.winfo_rooty() + btn.winfo_height() // 2
        w.mouse_click(x, y)
        self.pump(0.15)

    def test_saisie_dans_une_autre_appli(self):
        import clicpy
        from clicpy import winapi as w
        target = clicpy.find_window(self.title, exact=True).hwnd
        self.assertTrue(w.is_no_activate(self.pad.hwnd))

        clicpy.click(self.title, 60, 35)      # l'utilisateur touche le champ
        self.pump(0.3)
        for action in ("clear", "1", "sep", "5", "back", "7", "-"):
            self.tap(action)
        # Le clavier n'a jamais pris le focus
        self.assertTrue(w.is_target_foreground(target),
                        "le clavier a pris le focus à l'application cible")
        self.tap("back")                      # retire le « - »
        self.tap("enter")                     # la cible écrit son champ et se ferme
        self.proc.wait(timeout=10)
        with open(self.out, encoding="utf-8") as fh:
            self.assertEqual(fh.read(), "1,7")

    def test_point_decimal_et_methode_touches(self):
        import clicpy
        self.pad.sep_var.set(".")
        self.pad.method_var.set("keys")
        self.pad._options_changed()
        self.assertEqual(self.pad.buttons["sep"].cget("text"), ".")
        clicpy.click(self.title, 60, 35)
        self.pump(0.3)
        for action in ("clear", "4", "2", "sep", "0", "enter"):
            self.tap(action)
        self.proc.wait(timeout=10)
        with open(self.out, encoding="utf-8") as fh:
            self.assertEqual(fh.read(), "42.0")


if __name__ == "__main__":
    unittest.main()
