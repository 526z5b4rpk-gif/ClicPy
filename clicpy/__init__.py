"""ClicPy : écrire dans une fenêtre Windows en simulant souris et clavier.

Exemple ::

    import clicpy
    clicpy.fill_field("Bloc-notes", 200, 150, "Bonjour à tous", enter=True)
"""

import sys

from .constants import CLEAR_MODES, TYPE_METHODS

# La partie souris / clavier n'existe que sous Windows ; le module de mesure
# (clicpy.instruments) reste utilisable ailleurs, par exemple pour les tests.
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
