"""Virtual keypad: real mouse clicks on the keys must type into the field of
another application, without taking its focus."""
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


@unittest.skipUnless(HAS_TK, "tkinter")
class TestIncrementMath(unittest.TestCase):
    def test_steps_follow_decimals(self):
        from clicpy.keypad import step_label
        self.assertEqual([step_label(i, 3, ",") for i in range(3)], ["0,001", "0,01", "0,1"])
        self.assertEqual([step_label(i, 0, ",") for i in range(3)], ["1", "10", "100"])
        self.assertEqual([step_label(i, 1, ".") for i in range(3)], ["0.1", "1", "10"])

    def test_apply_step(self):
        from clicpy.keypad import apply_step
        cases = [("1.234", 0, 1, "1.235"), ("1.234", 2, -1, "1.134"),
                 ("1234", 1, 1, "1244"), ("1234", 2, -1, "1134"),
                 ("1,234 V", 1, 1, "1,244 V"), ("0,001", 0, -1, "0,000"),
                 ("-0,05", 1, 1, "0,05"), ("5", 0, -1, "4"), ("", 0, 1, "0,001")]
        for text, index, direction, expected in cases:
            with self.subTest(text=text, index=index, direction=direction):
                self.assertEqual(apply_step(text, index, direction)[0], expected)
        with self.assertRaises(ValueError):
            apply_step("abc", 0, 1)


@unittest.skipUnless(HAS_TK and sys.platform == "win32", "Windows + tkinter")
class TestKeypad(unittest.TestCase):
    def setUp(self):
        import tkinter as tk
        import clicpy
        from clicpy.keypad import Keypad
        self.tmp = tempfile.mkdtemp()
        self.out = os.path.join(self.tmp, "field.txt")
        self.title = f"Keypad target {os.getpid()}"
        # Target window at (200, 200); keypad on the right, no overlap
        self.proc = subprocess.Popen([sys.executable, os.path.join(HERE, "target_tk.py"),
                                      self.title, self.out])
        deadline = time.monotonic() + 15
        while True:
            try:
                clicpy.find_window(self.title, exact=True)
                break
            except LookupError:
                self.assertLess(time.monotonic(), deadline, "target window missing")
                time.sleep(0.2)
        self.root = tk.Tk()
        self.pad = Keypad(self.root, {"position": "+700+200", "separator": ","},
                          settings_file=os.path.join(self.tmp, "keypad.json"))
        self.pump(0.5)
        from clicpy import winapi as w
        from clicpy.keypad import default_position
        # The keypad must be at the requested position, next to the target
        self.assertEqual((self.root.winfo_x(), self.root.winfo_y()), (700, 200),
                         f"work area={w.work_area()} default={default_position(210, 210)}")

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
        """Real mouse click in the centre of the key."""
        from clicpy import winapi as w
        btn = self.pad.buttons[action]
        x = btn.winfo_rootx() + btn.winfo_width() // 2
        y = btn.winfo_rooty() + btn.winfo_height() // 2
        before = w.get_foreground_window()
        w.mouse_click(x, y)
        self.pump(0.15)
        after = w.get_foreground_window()
        print(f"  key {action!r} at ({x}, {y}), keypad at "
              f"({self.root.winfo_rootx()}, {self.root.winfo_rooty()}): foreground {before.title if before else None!r} -> "
              f"{after.title if after else None!r}, no_activate="
              f"{w.is_no_activate(self.pad.hwnd)}, fallbacks={self.pad.fallbacks}", flush=True)

    def test_typing_into_another_app(self):
        import clicpy
        from clicpy import winapi as w
        target = clicpy.find_window(self.title, exact=True).hwnd
        self.assertTrue(w.is_no_activate(self.pad.hwnd))

        clicpy.click(self.title, 60, 35)      # the user taps the field
        self.pump(0.3)
        for action in ("clear", "1", "sep", "5", "back", "7", "-"):
            self.tap(action)
        # The keypad never took the focus
        self.assertTrue(w.is_target_foreground(target),
                        "the keypad took the focus from the target application")
        self.tap("back")                      # removes the "-"
        self.tap("enter")                     # the target writes its field and closes
        self.proc.wait(timeout=10)
        with open(self.out, encoding="utf-8") as fh:
            self.assertEqual(fh.read(), "1,7")

    def test_increment_buttons(self):
        import clicpy
        from clicpy import winapi as w
        w.set_clipboard_text("clipboard kept")
        clicpy.click(self.title, 60, 35)
        self.pump(0.3)
        for action in ("clear", "1", "sep", "2", "3", "4", "read"):
            self.tap(action)
        self.assertEqual(self.pad.buttons["inc0"].cget("text"), "+0,001")
        self.assertEqual(self.pad.buttons["dec2"].cget("text"), "−0,1")
        self.tap("inc1")                      # 1,234 + 0,01  = 1,244
        self.tap("dec2")                      # 1,244 - 0,1   = 1,144
        self.tap("inc0")                      # 1,144 + 0,001 = 1,145
        self.assertEqual(w.get_clipboard_text(), "clipboard kept")
        self.tap("enter")
        self.proc.wait(timeout=10)
        with open(self.out, encoding="utf-8") as fh:
            self.assertEqual(fh.read(), "1,145")

    def test_increment_integer(self):
        import clicpy
        clicpy.click(self.title, 60, 35)
        self.pump(0.3)
        for action in ("clear", "1", "2", "3", "4", "read"):
            self.tap(action)
        self.assertEqual(self.pad.buttons["inc2"].cget("text"), "+100")
        self.tap("inc2")                      # 1234 + 100 = 1334
        self.tap("dec0")                      # 1334 - 1   = 1333
        self.tap("enter")
        self.proc.wait(timeout=10)
        with open(self.out, encoding="utf-8") as fh:
            self.assertEqual(fh.read(), "1333")

    def test_decimal_point_and_keys_method(self):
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
        with open(self.out + ".log", encoding="utf-8") as fh:
            print(fh.read())
        with open(self.out, encoding="utf-8") as fh:
            self.assertEqual(fh.read(), "42.0")


@unittest.skipUnless(HAS_TK and sys.platform == "win32", "Windows + tkinter")
class TestPositionAndSingleInstance(unittest.TestCase):
    def test_off_screen_position_fixed(self):
        # Position saved during a remote-control session (large screen)
        import tkinter as tk
        from clicpy import winapi as w
        from clicpy.keypad import Keypad
        root = tk.Tk()
        pad = Keypad(root, {"position": "+5000+3000"},
                     settings_file=os.path.join(tempfile.mkdtemp(), "c.json"))
        try:
            root.update()
            x, y = root.winfo_x(), root.winfo_y()
            self.assertTrue(w.point_on_screen(x + 20, y + 5), (x, y))
            left, top, right, bottom = w.work_area()
            self.assertTrue(left <= x < right and top <= y < bottom, (x, y))
        finally:
            pad.close()

    def test_relaunch_brings_keypad_back(self):
        from clicpy import winapi as w
        env = {**os.environ, "APPDATA": tempfile.mkdtemp()}
        root_dir = os.path.dirname(HERE)
        first = subprocess.Popen([sys.executable, "-m", "clicpy", "keypad"],
                                 cwd=root_dir, env=env)
        try:
            deadline = time.monotonic() + 15
            win = None
            while win is None:
                self.assertLess(time.monotonic(), deadline, "keypad missing")
                time.sleep(0.2)
                win = next((x for x in w.list_windows()
                            if x.title == "Keypad" and x.pid == first.pid), None)
            # The keypad "disappears" off-screen
            w.move_window(win.hwnd, 5000, 3000)
            rect = w.wintypes.RECT()
            w.user32.GetWindowRect(win.hwnd, w.ctypes.byref(rect))
            self.assertFalse(w.point_on_screen(rect.left + 20, rect.top + 5))
            # Relaunch: the 2nd instance brings back the 1st and exits
            second = subprocess.run([sys.executable, "-m", "clicpy", "keypad"],
                                    cwd=root_dir, env=env, timeout=20)
            self.assertEqual(second.returncode, 0)
            w.user32.GetWindowRect(win.hwnd, w.ctypes.byref(rect))
            self.assertTrue(w.point_on_screen(rect.left + 20, rect.top + 5),
                            (rect.left, rect.top))
            self.assertIsNone(first.poll(), "the 1st instance must keep running")
        finally:
            first.kill()


if __name__ == "__main__":
    unittest.main()
