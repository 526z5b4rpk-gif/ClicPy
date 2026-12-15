"""Tests à exécuter sur Windows (une session de bureau est nécessaire).

    python -m unittest discover -s tests -v
"""
import ctypes
import os
import subprocess
import sys
import tempfile
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

WINDOWS = sys.platform == "win32"
if WINDOWS:
    import clicpy
    from clicpy import winapi as w

HERE = os.path.dirname(os.path.abspath(__file__))


@unittest.skipUnless(WINDOWS, "Windows uniquement")
class TestStructures(unittest.TestCase):
    def test_taille_input(self):
        # Taille attendue par SendInput : 40 octets en 64 bits, 28 en 32 bits
        expected = 40 if ctypes.sizeof(ctypes.c_void_p) == 8 else 28
        self.assertEqual(ctypes.sizeof(w.INPUT), expected)

    def test_liste_fenetres(self):
        wins = clicpy.list_windows()
        self.assertIsInstance(wins, list)

    def test_fenetre_introuvable(self):
        with self.assertRaises(LookupError):
            clicpy.find_window("fenêtre qui n'existe pas 8f3a1c")

    def test_presse_papiers(self):
        before = w.get_clipboard_text()
        try:
            w.set_clipboard_text("Été à Besançon €")
            self.assertEqual(w.get_clipboard_text(), "Été à Besançon €")
        finally:
            if before is not None:
                w.set_clipboard_text(before)

    def test_methode_invalide(self):
        with self.assertRaises(ValueError):
            clicpy.fill_field(None, 0, 0, "x", relative=False, method="bidon")


def _start_target(title, out, *extra):
    proc = subprocess.Popen([sys.executable, os.path.join(HERE, "cible_tk.py"),
                             title, out, *extra])
    deadline = time.monotonic() + 15
    while True:
        try:
            win = clicpy.find_window(title, exact=True)
            time.sleep(0.5)
            return proc, win
        except LookupError:
            if time.monotonic() > deadline:
                proc.kill()
                raise AssertionError("La fenêtre de test n'est pas apparue")
            time.sleep(0.2)


@unittest.skipUnless(WINDOWS, "Windows uniquement")
class TestFenetres(unittest.TestCase):
    def setUp(self):
        self.procs = []
        self.tmp = tempfile.mkdtemp()

    def tearDown(self):
        for proc in self.procs:
            if proc.poll() is None:
                proc.kill()

    def _target(self, title, *extra):
        proc, win = _start_target(title, os.path.join(self.tmp, f"{len(self.procs)}.txt"), *extra)
        self.procs.append(proc)
        return win

    def test_ignore_console_clicpy(self):
        # Leurre : titre d'une console qui exécute la commande ClicPy
        tag = f"Cible{os.getpid()}"
        leurre = self._target(f"python -m clicpy write -w {tag} -x 1 -y 1")
        vraie = self._target(f"{tag} - Application")
        self.assertNotEqual(leurre.hwnd, vraie.hwnd)
        self.assertEqual(clicpy.find_window(tag).hwnd, vraie.hwnd)

    def test_titre_exact_prioritaire(self):
        tag = f"Exact{os.getpid()}"
        self._target(f"{tag} (copie)")
        exacte = self._target(tag)
        self.assertEqual(clicpy.find_window(tag).hwnd, exacte.hwnd)

    def test_activation_avec_dialogue_modal(self):
        title = f"Modal {os.getpid()}"
        win = self._target(title, "dialogue")
        time.sleep(1.0)  # laisser la boîte de dialogue s'ouvrir
        # Une autre fenêtre passe au premier plan...
        autre = self._target(f"Autre {os.getpid()}")
        w.activate_window(autre.hwnd)
        # ...puis on réactive l'appli : c'est sa boîte de dialogue qui prend
        # le premier plan, ce qui doit être accepté.
        w.activate_window(win.hwnd)
        self.assertTrue(w.is_target_foreground(win.hwnd))

    def test_capture(self):
        import threading
        from clicpy.capture import capture_points
        title = f"Capture {os.getpid()}"
        win = self._target(title)
        w.activate_window(win.hwnd)
        sx, sy = w.client_to_screen(win.hwnd, 60, 35)
        w.move_mouse(sx, sy)
        result = []
        t = threading.Thread(target=lambda: result.extend(capture_points()), daemon=True)
        t.start()
        time.sleep(0.3)
        def hold(*vks):  # appui « humain » d'environ 100 ms
            for vk in vks:
                w._send_key_event(vk, up=False)
                time.sleep(0.1)
            for vk in reversed(vks):
                w._send_key_event(vk, up=True)
            time.sleep(0.2)
        hold(w.VK_CONTROL, ord("C"))       # raccourci : pas de relevé
        hold(w.VK_CONTROL)                 # Ctrl seul : relevé
        w.press_key(w.VK_CONTROL)          # appui très bref : relevé aussi
        time.sleep(0.2)
        w.press_key(w.VK_ESCAPE)           # fin (appui très bref)
        t.join(timeout=5)
        self.assertFalse(t.is_alive())
        self.assertEqual(len(result), 2)
        self.assertEqual(result[0].window, title)
        self.assertEqual((result[0].x, result[0].y), (60, 35))

    def test_scenario_genere(self):
        from clicpy.capture import Point, to_scenario
        pts = [Point("App", "app.exe", 1, 2, 0, 0), Point("App", "app.exe", 3, 4, 0, 0)]
        sc = to_scenario(pts)
        self.assertEqual(sc["window"], "App")
        self.assertEqual([(f["x"], f["y"]) for f in sc["fields"]], [(1, 2), (3, 4)])

    def test_fenetres_masquees(self):
        visibles = {x.hwnd for x in w.list_windows()}
        toutes = {x.hwnd for x in w.list_windows(include_hidden=True)}
        self.assertTrue(visibles <= toutes)


@unittest.skipUnless(WINDOWS, "Windows uniquement")
class TestSaisieReelle(unittest.TestCase):
    """Remplit un vrai champ Tkinter et vérifie son contenu."""

    def _fill(self, value, **kwargs):
        title = f"ClicPy Test {os.getpid()} {time.monotonic_ns()}"
        fd, out = tempfile.mkstemp(suffix=".txt")
        os.close(fd)
        os.remove(out)
        proc = subprocess.Popen([sys.executable, os.path.join(HERE, "cible_tk.py"), title, out])
        try:
            deadline = time.monotonic() + 15
            while True:
                try:
                    clicpy.find_window(title, exact=True)
                    break
                except LookupError:
                    if time.monotonic() > deadline:
                        self.fail("La fenêtre de test n'est pas apparue")
                    time.sleep(0.2)
            time.sleep(0.5)
            # (60, 35) = milieu vertical du champ placé en (20, 20), hauteur 30
            clicpy.fill_field(title, 60, 35, value, enter=True, delay=0.2, **kwargs)
            proc.wait(timeout=10)
            with open(out, encoding="utf-8") as fh:
                return fh.read()
        finally:
            if proc.poll() is None:
                proc.kill()
            if os.path.exists(out):
                os.remove(out)

    def test_unicode(self):
        self.assertEqual(self._fill("Jérôme à Besançon, 12 €"), "Jérôme à Besançon, 12 €")

    def test_keys(self):
        texte = "Hello World 123 @#!? é"
        self.assertEqual(self._fill(texte, method="keys"), texte)

    def test_paste(self):
        self.assertEqual(self._fill("Collé : ça marche", method="paste"), "Collé : ça marche")

    def test_effacement_home_end(self):
        self.assertEqual(self._fill("abc", clear="home-end"), "abc")

    def test_effacement_backspace(self):
        self.assertEqual(self._fill("xyz", clear="backspace"), "xyz")


if __name__ == "__main__":
    unittest.main()
