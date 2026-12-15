"""Fenêtre cible pour les tests : un champ texte pré-rempli.

Usage : python cible_tk.py <titre> <fichier_sortie>
Quand on appuie sur Entrée dans le champ, son contenu est écrit (UTF-8) dans
le fichier de sortie et la fenêtre se ferme.
"""
import ctypes
import sys
import tkinter as tk

try:  # mêmes coordonnées que ClicPy, quelle que soit l'échelle d'affichage
    ctypes.windll.user32.SetProcessDPIAware()
except Exception:
    pass

title, out = sys.argv[1], sys.argv[2]
root = tk.Tk()
root.title(title)
root.geometry("400x120+200+200")
root.attributes("-topmost", True)
entry = tk.Entry(root, font=("Segoe UI", 12))
entry.place(x=20, y=20, width=360, height=30)
entry.insert(0, "ancien texte à effacer")


def done(_event=None):
    with open(out, "w", encoding="utf-8") as fh:
        fh.write(entry.get())
    root.destroy()


entry.bind("<Return>", done)
root.after(20000, root.destroy)  # garde-fou
root.mainloop()
