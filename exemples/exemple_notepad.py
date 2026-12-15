"""Exemple : écrire dans le Bloc-notes.

Ouvrez le Bloc-notes avant de lancer ce script
(le titre est « Sans titre - Bloc-notes », ou « Untitled - Notepad » en anglais).
"""

import clicpy

fenetre = clicpy.find_window("Bloc-notes")
print("Fenêtre trouvée :", fenetre)

# Clic au milieu de la zone de texte, effacement, puis saisie
clicpy.fill_field(fenetre.hwnd, 200, 150, "Bonjour, ceci est écrit par ClicPy !\nÇa marche.")
