"""Local OKX DEMO sign-in. Credentials stay in the runner process."""

from collections.abc import Sequence
from functools import partial

from btc_os.okx_demo import DemoCredentials

NAMES = ("key", "secret", "passphrase")
LABELS = ("API key", "Secret key", "Passphrase")


def check(values: Sequence[str]) -> tuple[int, str] | None:
    for i, value in enumerate(values):
        if not value:
            return i, "Campo vuoto."
        if value != value.strip() or any(not c.isprintable() for c in value):
            return i, "Verifica spazi esterni o caratteri di controllo."
        if i < 2 and any(c.isspace() for c in value):
            return i, "Copia soltanto il singolo valore."
    if values[0] == values[1]:
        return 1, "Hai inserito la stessa chiave due volte."
    return None


def dialog(*, closing: bool = False) -> DemoCredentials | None:
    import tkinter as tk
    from tkinter import ttk

    win = tk.Tk()
    win.title("BTC Quant OS   /   R3.4     •     OKX DEMO")
    win.resizable(True, False)
    win.option_add("*Font", "{Segoe UI} 10")

    def failed(*args: object) -> None:
        msg.set("Errore di interfaccia. Annulla e riprova.")

    win.report_callback_exception = failed
    main = ttk.Frame(win, padding=18)
    main.grid(sticky="nsew")
    win.columnconfigure(0, weight=1)
    main.columnconfigure(0, weight=1)
    ttk.Label(main, text="OKX DEMO   /   Accesso locale", font=("Segoe UI", 15, "bold")).grid(
        row=0, column=0, sticky="w"
    )
    ttk.Label(main, text="LIVE OFF", foreground="#006956").grid(row=0, column=1, sticky="e")
    ttk.Label(
        main, text="Copia i valori uno alla volta. Controlla il conteggio dopo ogni incolla."
    ).grid(row=1, column=0, columnspan=2, sticky="w", pady=(4, 10))
    fields: list[tk.StringVar] = []
    inputs: list[ttk.Entry] = []
    result: DemoCredentials | None = None
    msg = tk.StringVar(value="La finestra si chiude dopo la conferma.")
    visible = tk.BooleanVar(value=False)

    def toggle() -> None:
        for entry in inputs:
            entry.configure(show="" if visible.get() else "*")
        msg.set("Valori visibili sullo schermo." if visible.get() else "Valori nascosti.")

    def paste(i: int, *_args: object) -> str:
        try:
            s = win.clipboard_get()
        except tk.TclError:
            msg.set("Appunti vuoti o non disponibili. Copia il valore sullo Xeon.")
            return "break"
        if not isinstance(s, str) or not s or any(not c.isprintable() for c in s):
            msg.set("Copia un solo valore senza ritorni a capo.")
            return "break"
        fields[i].set(s)
        inputs[i].focus_set()
        inputs[i].icursor("end")
        msg.set(LABELS[i] + " incollata. Controlla i caratteri.")
        return "break"

    for i, name in enumerate(LABELS):
        row = 2 + 2 * i
        count = tk.StringVar(value="0 caratteri")
        value = tk.StringVar()
        fields.append(value)
        value.trace_add(
            "write", lambda *_, c=count, v=value: c.set(str(len(v.get())) + " caratteri")
        )
        ttk.Label(main, text=name).grid(row=row, column=0, sticky="w", pady=(7, 2))
        ttk.Label(main, textvariable=count).grid(row=row, column=1, sticky="e", pady=(7, 2))
        entry = ttk.Entry(
            main,
            textvariable=value,
            show="*",
            width=48,
            font=("Consolas", 11),
            exportselection=False,
        )
        inputs.append(entry)
        entry.grid(row=row + 1, column=0, sticky="ew", ipady=4)
        entry.bind("<<Paste>>", partial(paste, i))
        ttk.Button(main, text="Incolla", command=partial(paste, i)).grid(
            row=row + 1, column=1, sticky="ew", padx=(10, 0)
        )
    ttk.Checkbutton(main, text="Mostra tutto in chiaro", variable=visible, command=toggle).grid(
        row=8, column=0, sticky="w", pady=10
    )
    ttk.Label(main, textvariable=msg, foreground="#834000", wraplength=460).grid(
        row=9, column=0, columnspan=2, sticky="w"
    )
    ttk.Separator(main).grid(row=10, column=0, columnspan=2, sticky="ew", pady=10)
    ttk.Label(
        main,
        text=(
            "Stop pendente. Solo riconciliazione e uscita DEMO."
            if closing
            else "Avvia DEMO abilita gli ordini simulati automatici dopo i controlli."
        ),
    ).grid(row=11, column=0, columnspan=2, sticky="w", pady=(0, 10))

    def close() -> None:
        for v in fields:
            v.set("")
        win.destroy()

    def submit() -> None:
        nonlocal result
        values = [v.get() for v in fields]
        error = check(values)
        if error:
            i, why = error
            msg.set(LABELS[i] + " — " + why)
            inputs[i].focus_set()
            return
        result = DemoCredentials.model_validate(dict(zip(NAMES, values, strict=True)))
        close()

    ttk.Button(main, text="Annulla", command=close).grid(row=12, column=0, sticky="w")
    ttk.Button(main, text="Gestisci stop" if closing else "Avvia DEMO", command=submit).grid(
        row=12, column=1, sticky="e"
    )
    win.protocol("WM_DELETE_WINDOW", close)
    win.bind("<Escape>", lambda e: close())
    inputs[0].focus_set()
    try:
        win.mainloop()
    finally:
        for field in fields:
            field.set("")
    return result
