"""Example: write into Notepad.

Open Notepad before running this script
(its title is "Untitled - Notepad"; on a French Windows, "Sans titre - Bloc-notes").
"""

import os
import sys

# Lets this script run directly, without installing ClicPy
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import clicpy  # noqa: E402

try:
    window = clicpy.find_window("Notepad")
except LookupError:
    window = clicpy.find_window("Bloc-notes")  # French Windows
print("Window found:", window)

# Click in the middle of the text area, clear it, then type
clicpy.fill_field(window.hwnd, 200, 150, "Hello, this was typed by ClicPy!\nIt works.")
