"""Target window for the tests: a prefilled text field.

Usage: python target_tk.py <title> <output_file> [dialog]
When Enter is pressed in the field, its content is written (UTF-8) to the
output file and the window closes.
"""
import ctypes
import sys
import tkinter as tk

try:  # same coordinates as ClicPy, whatever the display scale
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
entry.insert(0, "old text to clear")


def done(_event=None):
    with open(out, "w", encoding="utf-8") as fh:
        fh.write(entry.get())
    root.destroy()


entry.bind("<Return>", done)

# Log of received events (test diagnostics): <output>.log
_log = open(out + ".log", "w", encoding="utf-8")
for seq in ("<ButtonPress-1>", "<KeyPress>", "<FocusIn>", "<FocusOut>"):
    entry.bind(seq, lambda e, s=seq: _log.write(
        f"{s} keysym={getattr(e, 'keysym', '')} state={e.state} x={e.x} "
        f"text={entry.get()!r}\n") or _log.flush(), add="+")

if len(sys.argv) > 3 and sys.argv[3] == "dialog":
    # Modal dialog: it is the one that will take the foreground
    def open_dialog():
        dlg = tk.Toplevel(root)
        dlg.title(title + " - Dialog")
        dlg.geometry("250x80+260+240")
        dlg.transient(root)
        dlg.grab_set()
        dlg.focus_force()
    root.after(300, open_dialog)
root.after(20000, root.destroy)  # safety net
root.mainloop()
