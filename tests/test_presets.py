"""Preset buttons: JSON parsing everywhere, real sending on Windows."""
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from clicpy import presets as pr  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))

try:
    import tkinter as tk
    _r = tk.Tk()
    _r.destroy()
    HAS_DISPLAY = True
except Exception:  # no tkinter, or no display (Linux without X)
    HAS_DISPLAY = False


class TestParsing(unittest.TestCase):
    def test_simple_values_kept_as_written(self):
        cfg = pr.parse_presets({"buttons": ["1,234", "2,456", 89.456, 12]})
        self.assertEqual([b.value for b in cfg.buttons], ["1,234", "2,456", "89.456", "12"])
        self.assertEqual([b.label for b in cfg.buttons], ["1,234", "2,456", "89.456", "12"])
        self.assertFalse(cfg.has_target)

    def test_labels_and_options(self):
        cfg = pr.parse_presets({
            "buttons": [{"label": "Low", "value": "1,234", "enter": False}, "5"],
            "target": {"window": "App", "x": 10, "y": 20, "enter": True},
            "columns": 2})
        self.assertEqual(cfg.buttons[0].label, "Low")
        self.assertEqual(cfg.buttons[0].options, {"enter": False})
        self.assertTrue(cfg.has_target)
        self.assertEqual(cfg.columns, 2)

    def test_example_file(self):
        _data, cfg = pr.load_presets(os.path.join(HERE, "..", "examples", "presets.json"))
        self.assertEqual([b.value for b in cfg.buttons], ["1,234", "2,456", "89,456"])

    def test_series(self):
        _data, cfg = pr.load_presets(os.path.join(HERE, "..", "examples",
                                                  "presets_series.json"))
        self.assertEqual(list(cfg.series), ["Series A", "Series B", "Series C"])
        self.assertEqual(cfg.selected, "Series A")          # first one by default
        self.assertEqual([b.value for b in cfg.buttons], ["1,234", "2,456", "89,456"])
        self.assertTrue(cfg.has_series_choice)
        cfg = pr.parse_presets({"series": {"A": ["1"], "B": ["2"]}, "selected": "B"})
        self.assertEqual([b.value for b in cfg.buttons], ["2"])
        cfg = pr.parse_presets({"series": {"A": ["1"]}, "selected": "gone"})
        self.assertEqual(cfg.selected, "A")
        self.assertFalse(pr.parse_presets({"buttons": ["1"]}).has_series_choice)

    def test_errors(self):
        for data in ({}, {"buttons": []}, {"buttons": [True]}, {"buttons": [{"label": "x"}]},
                     {"buttons": ["1"], "colour": "red"},
                     {"buttons": [{"value": "1", "window": "x"}]},
                     {"buttons": ["1"], "target": {"x": 1}},
                     {"buttons": ["1"], "target": {"x": 1, "y": 2, "clear": "bogus"}},
                     {"buttons": ["1"], "columns": "two"},
                     {"buttons": ["1"], "series": {"A": ["2"]}},
                     {"series": {}}, {"series": ["1"]}, {"series": {"A": []}},
                     {"series": {"": ["1"]}}, {"series": {"A": ["1"], "B": [False]}}):
            with self.subTest(data=data), self.assertRaises(pr.PresetsError):
                pr.parse_presets(data)

    def test_update_file_keeps_other_keys(self):
        path = os.path.join(tempfile.mkdtemp(), "p.json")
        with open(path, "w", encoding="utf-8") as fh:
            json.dump({"title": "Été", "buttons": ["1"], "target": {"enter": True}}, fh)
        pr.update_file(path, target={"window": "App", "x": 3, "y": 4})
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
        self.assertEqual(data["title"], "Été")
        self.assertEqual(data["target"], {"enter": True, "window": "App", "x": 3, "y": 4})


@unittest.skipUnless(HAS_DISPLAY, "tkinter with a display")
class TestWindow(unittest.TestCase):
    def test_buttons_and_saved_target(self):
        path = os.path.join(tempfile.mkdtemp(), "p.json")
        with open(path, "w", encoding="utf-8") as fh:
            json.dump({"buttons": ["1,234", "2,456", "89,456"], "columns": 3}, fh)
        _data, cfg = pr.load_presets(path)
        root = tk.Tk()
        app = pr.PresetsApp(root, cfg, path)
        try:
            self.assertEqual([b.cget("text") for b in app.buttons], ["1,234", "2,456", "89,456"])
            self.assertIn("No field", app.status.cget("text"))
            app.set_target("My application", 120, 80)
            self.assertIn("My application", app.status.cget("text"))
        finally:
            app.close()
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
        self.assertEqual(data["target"], {"window": "My application", "x": 120, "y": 80})
        self.assertIn("position", data)


    def test_series_drop_down(self):
        path = os.path.join(tempfile.mkdtemp(), "p.json")
        with open(path, "w", encoding="utf-8") as fh:
            json.dump({"series": {"A": ["1,234", "2,456"], "B": ["7", "8", "9"]}}, fh)
        _data, cfg = pr.load_presets(path)
        root = tk.Tk()
        app = pr.PresetsApp(root, cfg, path)
        try:
            self.assertEqual(list(app.series_box.cget("values")), ["A", "B"])
            self.assertEqual([b.cget("text") for b in app.buttons], ["1,234", "2,456"])
            app.series_var.set("B")
            app.series_box.event_generate("<<ComboboxSelected>>")
            root.update()
            self.assertEqual([b.cget("text") for b in app.buttons], ["7", "8", "9"])
            self.assertEqual([b.value for b in app.cfg.buttons], ["7", "8", "9"])
        finally:
            app.close()
        with open(path, encoding="utf-8") as fh:
            self.assertEqual(json.load(fh)["selected"], "B")   # reopens on B
        _data, cfg = pr.load_presets(path)
        self.assertEqual(cfg.selected, "B")

    def test_no_drop_down_for_single_list(self):
        root = tk.Tk()
        app = pr.PresetsApp(root, pr.parse_presets({"buttons": ["1"]}))
        try:
            self.assertIsNone(app.series_box)
        finally:
            app.close()


@unittest.skipUnless(HAS_DISPLAY and sys.platform == "win32", "Windows + tkinter")
class TestRealSend(unittest.TestCase):
    def test_button_types_its_value(self):
        import clicpy
        tmp = tempfile.mkdtemp()
        out = os.path.join(tmp, "field.txt")
        title = f"Presets target {os.getpid()}"
        proc = subprocess.Popen([sys.executable, os.path.join(HERE, "target_tk.py"), title, out])
        root = None
        try:
            deadline = time.monotonic() + 15
            while True:
                try:
                    clicpy.find_window(title, exact=True)
                    break
                except LookupError:
                    self.assertLess(time.monotonic(), deadline, "target window missing")
                    time.sleep(0.2)
            time.sleep(0.5)
            cfg = pr.parse_presets({
                "series": {"A": ["0"], "B": ["1,234", "2,456", "89,456"]},
                "target": {"window": title, "x": 60, "y": 35, "enter": True, "delay": 0.2},
                "position": "+700+200"})
            root = tk.Tk()
            app = pr.PresetsApp(root, cfg)
            root.update()
            app.select_series("B")
            root.update()
            app.buttons[2].invoke()
            deadline = time.monotonic() + 15
            while app.sending:
                self.assertLess(time.monotonic(), deadline, app.status.cget("text"))
                root.update()
                time.sleep(0.02)
            self.assertIn("Sent 89,456", app.status.cget("text"))
            proc.wait(timeout=10)
            with open(out, encoding="utf-8") as fh:
                self.assertEqual(fh.read(), "89,456")
        finally:
            if root is not None:
                root.destroy()
            if proc.poll() is None:
                proc.kill()


@unittest.skipUnless(sys.platform == "win32", "Windows only")
class TestBatchFile(unittest.TestCase):
    """presets.bat with no argument creates presets.json from the series example."""

    def run_bat(self, *args):
        import shutil
        root = os.path.dirname(HERE)
        tmp = tempfile.mkdtemp()
        shutil.copy(os.path.join(root, "presets.bat"), tmp)
        os.makedirs(os.path.join(tmp, "examples"))
        shutil.copy(os.path.join(root, "examples", "presets_series.json"),
                    os.path.join(tmp, "examples"))
        out = os.path.join(tmp, "args.txt")
        # Fake "clicpy" package next to the .bat (python -m looks in the current
        # folder first): the real pythonw runs it, and it records its arguments
        os.makedirs(os.path.join(tmp, "clicpy"))
        open(os.path.join(tmp, "clicpy", "__init__.py"), "w").close()
        with open(os.path.join(tmp, "clicpy", "__main__.py"), "w") as fh:
            fh.write(f"import json, sys\njson.dump(sys.argv[1:], open({out!r}, 'w'))\n")
        env = {**os.environ,
               "PATH": os.path.dirname(sys.executable) + os.pathsep + os.environ["PATH"]}
        subprocess.run(["cmd", "/c", "presets.bat", *args], cwd=tmp, env=env, timeout=30)
        deadline = time.monotonic() + 15
        while not os.path.exists(out) or not os.path.getsize(out):
            self.assertLess(time.monotonic(), deadline, "pythonw was not started")
            time.sleep(0.1)
        time.sleep(0.2)
        with open(out) as fh:
            return tmp, json.load(fh)

    def test_default_file_has_series(self):
        tmp, args = self.run_bat()
        self.assertEqual(args, ["presets", "presets.json"])
        _data, cfg = pr.load_presets(os.path.join(tmp, "presets.json"))
        self.assertTrue(cfg.has_series_choice)

    def test_other_file(self):
        tmp, args = self.run_bat("my values.json")
        self.assertEqual(args, ["presets", "my values.json"])
        self.assertFalse(os.path.exists(os.path.join(tmp, "presets.json")))


if __name__ == "__main__":
    unittest.main()
