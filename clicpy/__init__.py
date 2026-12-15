"""ClicPy: write into a Windows window by simulating the mouse and keyboard.

Example::

    import clicpy
    clicpy.fill_field("Notepad", 200, 150, "Hello everyone", enter=True)
"""

import sys

from .constants import CLEAR_MODES, TYPE_METHODS

# The mouse / keyboard part only exists on Windows; the measurement module
# (clicpy.instruments) stays usable elsewhere, for example in tests.
if sys.platform == "win32":
    from .core import clear_field, click, fill_field, write
    from .capture import capture_points, point_under_cursor, save_scenario
    from .winapi import find_window, list_windows, press_key, hotkey

__all__ = [
    "CLEAR_MODES", "TYPE_METHODS", "clear_field", "click", "fill_field", "write",
    "capture_points", "point_under_cursor", "save_scenario",
    "find_window", "list_windows", "press_key", "hotkey",
]
__version__ = "0.1.0"
