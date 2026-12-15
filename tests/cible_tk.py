"""Fenêtre cible pour les tests : un champ texte pré-rempli.

Usage : python cible_tk.py <titre> <fichier_sortie> [dialogue]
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

# Journal des événements reçus (diagnostic des tests) : <sortie>.log
_log = open(out + ".log", "w", encoding="utf-8")
for seq in ("<ButtonPress-1>", "<KeyPress>", "<FocusIn>", "<FocusOut>"):
    entry.bind(seq, lambda e, s=seq: _log.write(
        f"{s} keysym={getattr(e, 'keysym', '')} state={e.state} x={e.x} "
        f"texte={entry.get()!r}\n") or _log.flush(), add="+")

if len(sys.argv) > 3 and sys.argv[3] == "dialogue":
    # Boîte de dialogue modale : c'est elle qui prendra le premier plan
    def open_dialog():
        dlg = tk.Toplevel(root)
        dlg.title(title + " - Dialogue")
        dlg.geometry("250x80+260+240")
        dlg.transient(root)
        dlg.grab_set()
        dlg.focus_force()
    root.after(300, open_dialog)
root.after(20000, root.destroy)  # garde-fou
root.mainloop()
