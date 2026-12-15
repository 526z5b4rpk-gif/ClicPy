"""Exemple : écrire dans le Bloc-notes.

Ouvrez le Bloc-notes avant de lancer ce script
(le titre est « Sans titre - Bloc-notes », ou « Untitled - Notepad » en anglais).
"""

import os
import sys

# Permet de lancer ce script directement, sans installer ClicPy
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import clicpy  # noqa: E402

fenetre = clicpy.find_window("Bloc-notes")
print("Fenêtre trouvée :", fenetre)

# Clic au milieu de la zone de texte, effacement, puis saisie
clicpy.fill_field(fenetre.hwnd, 200, 150, "Bonjour, ceci est écrit par ClicPy !\nÇa marche.")
