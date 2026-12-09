"""Fenêtre (Tkinter) et ligne de commande : remplir la feuille « par planteur ».

Lancement : double-clic sur Lancer_remplissage.bat, ou
    python -m traca.presentation.tkinter.remplissage [source.xlsx [resultat.xlsx]]
"""

import os
import sys

from traca.application import remplissage as cas


def run_gui():
    import threading
    import tkinter as tk
    from tkinter import filedialog, messagebox, ttk

    root = tk.Tk()
    root.title("Remplissage « par planteur »")
    root.geometry("720x480")
    root.minsize(600, 400)

    path_var = tk.StringVar()
    out_var = tk.StringVar()
    sec_var = tk.StringVar(value=cas.RULE_DOMINANT)
    cert_var = tk.StringVar(value=cas.RULE_DOMINANT)

    candidates = cas.registres_a_remplir()
    if candidates:
        path_var.set(str(candidates[0]))

    def on_path_change(*_):
        p = path_var.get()
        if p:
            b, e = os.path.splitext(p)
            out_var.set(f"{b} - rempli{e}")
    path_var.trace_add("write", on_path_change)
    on_path_change()

    frm = ttk.Frame(root, padding=14)
    frm.pack(fill="both", expand=True)
    frm.columnconfigure(1, weight=1)

    def browse_in():
        p = filedialog.askopenfilename(filetypes=[("Excel", "*.xlsx *.xlsm")])
        if p:
            path_var.set(p)

    def browse_out():
        p = filedialog.asksaveasfilename(defaultextension=".xlsx", filetypes=[("Excel", "*.xlsx")])
        if p:
            out_var.set(p)

    ttk.Label(frm, text="Fichier source :").grid(row=0, column=0, sticky="w")
    ttk.Entry(frm, textvariable=path_var).grid(row=0, column=1, sticky="ew", padx=6)
    ttk.Button(frm, text="Parcourir…", command=browse_in).grid(row=0, column=2)

    ttk.Label(frm, text="Fichier résultat :").grid(row=1, column=0, sticky="w", pady=6)
    ttk.Entry(frm, textvariable=out_var).grid(row=1, column=1, sticky="ew", padx=6)
    ttk.Button(frm, text="Parcourir…", command=browse_out).grid(row=1, column=2)

    ttk.Label(frm, text="Section si plusieurs :").grid(row=2, column=0, sticky="w")
    ttk.Combobox(frm, textvariable=sec_var, state="readonly",
                 values=[cas.RULE_DOMINANT, cas.RULE_ALL]).grid(row=2, column=1, sticky="ew", padx=6)

    ttk.Label(frm, text="Certification si plusieurs :").grid(row=3, column=0, sticky="w", pady=6)
    ttk.Combobox(frm, textvariable=cert_var, state="readonly",
                 values=[cas.RULE_DOMINANT, cas.RULE_RA, cas.RULE_ALL]).grid(row=3, column=1, sticky="ew", padx=6)

    btn = ttk.Button(frm, text="Remplir « par planteur »")
    btn.grid(row=4, column=0, columnspan=3, pady=10, sticky="ew")

    txt = tk.Text(frm, height=12, state="disabled", wrap="word")
    txt.grid(row=5, column=0, columnspan=3, sticky="nsew")
    frm.rowconfigure(5, weight=1)

    def log(msg):
        def _w():
            txt.configure(state="normal")
            txt.insert("end", msg + "\n")
            txt.see("end")
            txt.configure(state="disabled")
        root.after(0, _w)

    def work():
        try:
            res = cas.remplir_par_planteur(path_var.get(), out_var.get() or None,
                          sec_var.get(), cert_var.get(), log=log)
            root.after(0, lambda: messagebox.showinfo(
                "Terminé",
                f"{res['filled']} planteurs remplis.\n{res['anomalies']} anomalie(s) "
                f"(voir la feuille « Anomalies »).\n\n{res['out']}"))
        except Exception as exc:  # noqa: BLE001
            message = str(exc)  # « exc » n'existe plus quand la fenêtre d'erreur s'affiche
            log(f"ERREUR : {message}")
            root.after(0, lambda: messagebox.showerror("Erreur", message))
        finally:
            root.after(0, lambda: btn.configure(state="normal"))

    def start():
        if not os.path.isfile(path_var.get()):
            messagebox.showwarning("Fichier", "Choisissez un fichier Excel valide.")
            return
        btn.configure(state="disabled")
        log("— Traitement en cours (quelques secondes) —")
        threading.Thread(target=work, daemon=True).start()

    btn.configure(command=start)
    root.mainloop()


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if argv:
        cas.remplir_par_planteur(argv[0], argv[1] if len(argv) > 1 else None)
    else:
        run_gui()


if __name__ == "__main__":
    main()
