"""
debug_center.py  (Live Looper Pro v2.0, Phase 6)

Panel [4] DEBUG CENTER: tabs Log / Engine / Devices / Tracks, the COPY DEBUG
REPORT button and the F12 test-signal bar. All data comes from debug_log.py.
"""
import tkinter as tk
from tkinter import ttk

import debug_log as dl

LEVEL_COLORS = {"DEBUG": "#6C8F6C", "INFO": "#00FF66", "WARN": "#FFCC00",
                "ERROR": "#FF5555", "CRIT": "#FF2222"}


class DebugCenter(ttk.LabelFrame):
    def __init__(self, parent, dlog, engine, get_settings, get_device_rows,
                 on_rescan, cost_provider=None):
        super().__init__(parent, text=" [4] DEBUG CENTER ", padding=6)
        self.dlog, self.engine = dlog, engine
        self.get_settings, self.get_device_rows = get_settings, get_device_rows
        self.on_rescan, self.cost_provider = on_rescan, cost_provider
        self.columnconfigure(0, weight=1)
        self._shown = (None, None)           # (level, search) currently rendered

        bar = ttk.Frame(self)
        bar.grid(row=0, column=0, sticky="ew", pady=(0, 4))
        self.copy_btn = ttk.Button(bar, text="COPY DEBUG REPORT", command=self.copy_report)
        self.copy_btn.pack(side="left")
        ttk.Label(bar, text="  Level:").pack(side="left")
        self.level_var = tk.StringVar(value="DEBUG")
        self.level_box = ttk.Combobox(bar, textvariable=self.level_var, values=dl.LEVELS,
                                      width=7, state="readonly")
        self.level_box.pack(side="left")
        self.level_box.bind("<<ComboboxSelected>>", lambda e: self.rerender())
        ttk.Label(bar, text="  Search:").pack(side="left")
        self.search_var = tk.StringVar()
        ent = ttk.Entry(bar, textvariable=self.search_var, width=22)
        ent.pack(side="left")
        self.search_var.trace_add("write", lambda *a: self.rerender())
        ttk.Label(bar, text="   F12 = test signal", foreground="#888888").pack(side="right")

        self.test_bar = ttk.Frame(self)           # hidden until F12
        self.test_kind = tk.StringVar(value="sine")
        ttk.Label(self.test_bar, text="TEST SIGNAL (plays instead of the looper; keep volume low):"
                  ).pack(side="left")
        ttk.Radiobutton(self.test_bar, text="Sine 440 Hz", variable=self.test_kind,
                        value="sine").pack(side="left", padx=4)
        ttk.Radiobutton(self.test_bar, text="Noise", variable=self.test_kind,
                        value="noise").pack(side="left", padx=4)
        self.test_btn = ttk.Button(self.test_bar, text="START", command=self.toggle_test)
        self.test_btn.pack(side="left", padx=6)

        self.nb = ttk.Notebook(self)
        self.nb.grid(row=2, column=0, sticky="ew")
        self.console = self._tab_log()
        self.engine_tree = self._tree("Engine", ("Item", "Value"), (200, 600), 7)
        self.dev_tree = self._tree("Devices", ("ID", "Driver", "In", "Out", "Rate", "Name"),
                                   (40, 110, 40, 40, 70, 500), 7, extra="Rescan")
        self.track_tree = self._tree("Tracks", ("Track", "Length s", "Offset ms", "Effects on",
                                                "Est. CPU %"), (180, 80, 90, 300, 90), 7)
        self.nb.bind("<<NotebookTabChanged>>", lambda e: self.refresh())

    # ---- building ------------------------------------------------------ #
    def _tab_log(self):
        f = ttk.Frame(self.nb)
        f.columnconfigure(0, weight=1)
        self.nb.add(f, text=" Log ")
        t = tk.Text(f, height=7, bg="#0A0A0A", fg="#00FF66", insertbackground="white",
                    font=("Consolas", 9), state="disabled")
        sb = ttk.Scrollbar(f, command=t.yview)
        t.configure(yscrollcommand=sb.set)
        t.grid(row=0, column=0, sticky="ew")
        sb.grid(row=0, column=1, sticky="ns")
        for lv, c in LEVEL_COLORS.items():
            t.tag_configure(lv, foreground=c)
        return t

    def _tree(self, title, cols, widths, height, extra=None):
        f = ttk.Frame(self.nb)
        f.columnconfigure(0, weight=1)
        self.nb.add(f, text=f" {title} ")
        tv = ttk.Treeview(f, columns=cols, show="headings", height=height)
        for c, w in zip(cols, widths):
            tv.heading(c, text=c)
            tv.column(c, width=w, anchor="w")
        tv.grid(row=0, column=0, sticky="ew")
        if extra:
            ttk.Button(f, text=extra, command=self.on_rescan).grid(row=0, column=1, sticky="n", padx=4)
        return tv

    # ---- log tab ------------------------------------------------------- #
    def _append(self, rec):
        self.console.configure(state="normal")
        self.console.insert(tk.END, dl.format_record(rec) + "\n", rec[1])
        self.console.see(tk.END)
        self.console.configure(state="disabled")

    def rerender(self):
        recs = self.dlog.records(self.level_var.get(), self.search_var.get())
        self.console.configure(state="normal")
        self.console.delete("1.0", tk.END)
        self.console.configure(state="disabled")
        for r in recs[-500:]:
            self._append(r)

    def pump(self):
        """Called by the app every 30 ms: move new log records to the screen."""
        self.dlog.drain_rt()
        n = 0
        lv, s = self.level_var.get(), self.search_var.get()
        while n < 200:
            try:
                rec = self.dlog.pending.get_nowait()
            except Exception:
                break
            n += 1
            if dl.filter_records([rec], lv, s):
                self._append(rec)

    # ---- other tabs ---------------------------------------------------- #
    def refresh(self):
        """Fill the visible tab (called every 500 ms and on tab change)."""
        tab = self.nb.index(self.nb.select())
        if tab == 1:
            rows = dl.engine_snapshot(self.engine)
            rows[-1] = ("log queue (GUI)", self.dlog.pending.qsize())
            self._fill(self.engine_tree, rows)
        elif tab == 2:
            rows = [(r["id"], r["driver"], r["max_in"], r["max_out"],
                     f"{r['default_sr']:.0f}", r["name"]) for r in (self.get_device_rows() or [])]
            self._fill(self.dev_tree, rows)
        elif tab == 3:
            cost = self.cost_provider() if self.cost_provider else None
            self._fill(self.track_tree, dl.tracks_snapshot(self.engine, cost))

    @staticmethod
    def _fill(tv, rows):
        tv.delete(*tv.get_children())
        for r in rows:
            tv.insert("", "end", values=["-" if v is None else v for v in r])

    # ---- actions ------------------------------------------------------- #
    def copy_report(self):
        text = dl.build_report(self.engine, self.get_settings(), self.dlog,
                               device_rows=self.get_device_rows())
        try:
            self.clipboard_clear()
            self.clipboard_append(text)
            copied = True
        except Exception:
            copied = False
        try:
            path = dl.save_report(text, self.dlog.log_dir)
        except Exception as e:
            path = None
            self.dlog.add(f"Could not save report file: {e}", "WARN")
        self.dlog.add("Debug report " + ("copied to the clipboard" if copied else "NOT copied")
                      + (f" and saved: {path}" if path else "."), "SUCCESS" if copied else "WARN")
        return text

    def toggle_test_bar(self):
        if self.test_bar.winfo_ismapped():
            if self.engine.test_signal_name:
                self.toggle_test()
            self.test_bar.grid_remove()
        else:
            self.test_bar.grid(row=1, column=0, sticky="ew", pady=(0, 4))

    def toggle_test(self):
        if self.engine.test_signal_name:
            self.engine.set_test_signal(None)
            self.test_btn.config(text="START")
        elif not self.engine.is_active:
            self.dlog.add("Mount the audio engine before using the test signal.", "WARN")
        else:
            self.engine.set_test_signal(self.test_kind.get())
            self.test_btn.config(text="STOP")
