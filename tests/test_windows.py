"""Tests to run on Windows (a desktop session is required).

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


@unittest.skipUnless(WINDOWS, "Windows only")
class TestStructures(unittest.TestCase):
    def test_input_size(self):
        # Size expected by SendInput: 40 bytes in 64-bit, 28 in 32-bit
        expected = 40 if ctypes.sizeof(ctypes.c_void_p) == 8 else 28
        self.assertEqual(ctypes.sizeof(w.INPUT), expected)

    def test_list_windows(self):
        wins = clicpy.list_windows()
        self.assertIsInstance(wins, list)

    def test_window_not_found(self):
        with self.assertRaises(LookupError):
            clicpy.find_window("window that does not exist 8f3a1c")

    def test_clipboard(self):
        before = w.get_clipboard_text()
        try:
            w.set_clipboard_text("Été à Besançon €")
            self.assertEqual(w.get_clipboard_text(), "Été à Besançon €")
        finally:
            if before is not None:
                w.set_clipboard_text(before)

    def test_invalid_method(self):
        with self.assertRaises(ValueError):
            clicpy.fill_field(None, 0, 0, "x", relative=False, method="bogus")


def _start_target(title, out, *extra):
    proc = subprocess.Popen([sys.executable, os.path.join(HERE, "target_tk.py"),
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
                raise AssertionError("The test window did not appear")
            time.sleep(0.2)


@unittest.skipUnless(WINDOWS, "Windows only")
class TestWindowsHandling(unittest.TestCase):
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

    def test_ignores_clicpy_console(self):
        # Decoy: title of a console running the ClicPy command
        tag = f"Target{os.getpid()}"
        decoy = self._target(f"python -m clicpy write -w {tag} -x 1 -y 1")
        real = self._target(f"{tag} - Application")
        self.assertNotEqual(decoy.hwnd, real.hwnd)
        self.assertEqual(clicpy.find_window(tag).hwnd, real.hwnd)

    def test_exact_title_wins(self):
        tag = f"Exact{os.getpid()}"
        self._target(f"{tag} (copy)")
        exact = self._target(tag)
        self.assertEqual(clicpy.find_window(tag).hwnd, exact.hwnd)

    def test_activation_with_modal_dialog(self):
        title = f"Modal {os.getpid()}"
        win = self._target(title, "dialog")
        time.sleep(1.0)  # let the dialog open
        # Another window comes to the foreground...
        other = self._target(f"Other {os.getpid()}")
        w.activate_window(other.hwnd)
        # ...then the app is activated again: its dialog takes the
        # foreground, which must be accepted.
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
        def hold(*vks):  # "human" press of about 100 ms
            for vk in vks:
                w._send_key_event(vk, up=False)
                time.sleep(0.1)
            for vk in reversed(vks):
                w._send_key_event(vk, up=True)
            time.sleep(0.2)
        hold(w.VK_CONTROL, ord("C"))       # shortcut: no capture
        hold(w.VK_CONTROL)                 # Ctrl alone: capture
        w.press_key(w.VK_CONTROL)          # very brief press: capture too
        time.sleep(0.2)
        w.press_key(w.VK_ESCAPE)           # end (very brief press)
        t.join(timeout=5)
        self.assertFalse(t.is_alive())
        self.assertEqual(len(result), 2)
        self.assertEqual(result[0].window, title)
        self.assertEqual((result[0].x, result[0].y), (60, 35))

    def _capture_point_with(self, action, ignore=()):
        import threading
        from clicpy.capture import capture_point
        title = f"Tap {os.getpid()} {len(self.procs)}"
        win = self._target(title)
        result = []
        t = threading.Thread(target=lambda: result.append(
            capture_point(ignore=tuple(h or win.hwnd for h in ignore), timeout=10)),
            daemon=True)
        t.start()
        time.sleep(0.3)
        action(win)
        t.join(timeout=12)
        self.assertFalse(t.is_alive())
        return title, result[0]

    def test_capture_point_by_tap(self):
        def tap(win):
            w.mouse_click(*w.client_to_screen(win.hwnd, 60, 35))
        title, point = self._capture_point_with(tap)
        self.assertIsNotNone(point)
        self.assertEqual(point.window, title)
        self.assertEqual((point.x, point.y), (60, 35))

    def test_capture_point_tap_on_own_window_cancels(self):
        def tap(win):
            w.mouse_click(*w.client_to_screen(win.hwnd, 60, 35))
        _title, point = self._capture_point_with(tap, ignore=(0,))  # 0 = the target
        self.assertIsNone(point)

    def test_capture_point_by_ctrl(self):
        def hover_ctrl(win):
            w.move_mouse(*w.client_to_screen(win.hwnd, 50, 30))
            time.sleep(0.1)
            w._send_key_event(w.VK_CONTROL, up=False)
            time.sleep(0.1)
            w._send_key_event(w.VK_CONTROL, up=True)
        title, point = self._capture_point_with(hover_ctrl)
        self.assertEqual((point.window, point.x, point.y), (title, 50, 30))

    def test_generated_scenario(self):
        from clicpy.capture import Point, to_scenario
        pts = [Point("App", "app.exe", 1, 2, 0, 0), Point("App", "app.exe", 3, 4, 0, 0)]
        sc = to_scenario(pts)
        self.assertEqual(sc["window"], "App")
        self.assertEqual([(f["x"], f["y"]) for f in sc["fields"]], [(1, 2), (3, 4)])

    def test_hidden_windows(self):
        visible = {x.hwnd for x in w.list_windows()}
        every = {x.hwnd for x in w.list_windows(include_hidden=True)}
        self.assertTrue(visible <= every)


@unittest.skipUnless(WINDOWS, "Windows only")
class TestRealTyping(unittest.TestCase):
    """Fill a real Tkinter field and check its content."""

    def _fill(self, value, **kwargs):
        title = f"ClicPy Test {os.getpid()} {time.monotonic_ns()}"
        fd, out = tempfile.mkstemp(suffix=".txt")
        os.close(fd)
        os.remove(out)
        proc = subprocess.Popen([sys.executable, os.path.join(HERE, "target_tk.py"), title, out])
        try:
            deadline = time.monotonic() + 15
            while True:
                try:
                    clicpy.find_window(title, exact=True)
                    break
                except LookupError:
                    if time.monotonic() > deadline:
                        self.fail("The test window did not appear")
                    time.sleep(0.2)
            time.sleep(0.5)
            # (60, 35) = vertical middle of the field placed at (20, 20), height 30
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
        text = "Hello World 123 @#!? é"
        self.assertEqual(self._fill(text, method="keys"), text)

    def test_paste(self):
        self.assertEqual(self._fill("Pasted: it works ✓", method="paste"), "Pasted: it works ✓")

    def test_clear_home_end(self):
        self.assertEqual(self._fill("abc", clear="home-end"), "abc")

    def test_clear_backspace(self):
        self.assertEqual(self._fill("xyz", clear="backspace"), "xyz")


if __name__ == "__main__":
    unittest.main()
