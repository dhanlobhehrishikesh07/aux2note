"""
spatial_params_dialog.py  (Aux2Note Spatial Audio v3 — Phase 9)

Complete Parameter Registry GUI dialog with hover math tooltips, per-parameter /
per-group / global Reset-to-Default, Honest Limits tab (Guide Section 12), and
built-in Blind A/B Listening Test dialog (`BlindABDialog`).
"""

import tkinter as tk
from tkinter import ttk

import spatial_mastering as smast
import spatial_params as sp_reg
import ui_theme as theme

HONEST_LIMITS_TEXT = (
    "Aux2Note Spatial Audio v3 — Honest Acoustic Limits\n"
    "--------------------------------------------------\n\n"
    "1. Sweet Spot & Head Movement:\n"
    "   Speaker panning and crosstalk cancellation are strongest at the sweet spot.\n"
    "   Moving your head breaks stereo/XTC imaging unless head tracking is enabled.\n\n"
    "2. Elevation Without Height Speakers:\n"
    "   Ear-level speaker rings (stereo, quad, 5.1) give weak physical elevation cues.\n"
    "   Height speakers (7.1.4 / cube) or a good HRTF on headphones are needed for\n"
    "   convincing overhead sound.\n\n"
    "3. Real Room A Reflections:\n"
    "   Speakers cannot remove the physical listening room's natural reflections —\n"
    "   they can only add virtual reflections or partly equalise steady-state peaks.\n"
    "   Always treat Room A acoustically first, and use headphones when you need a\n"
    "   dry reference.\n\n"
    "4. Approximate vs. Measured Room A:\n"
    "   Typing room dimensions gives Sabine/Eyring estimates and geometric alignment\n"
    "   only (no correction EQ). Run the sweep measurement to enable bounded EQ.\n\n"
    "5. Doppler & Decorrelation Colouration:\n"
    "   Strong Doppler pitch shifts and heavy all-pass decorrelation can colour\n"
    "   musical instruments; both are off or mild by default for that reason."
)


class _HoverMathTooltip:
    def __init__(self, widget, text_fn):
        self.widget = widget
        self.text_fn = text_fn
        self._tip = None
        widget.bind("<Enter>", self._show, add="+")
        widget.bind("<Leave>", self._hide, add="+")

    def _show(self, _evt=None):
        if self._tip is not None:
            return
        txt = self.text_fn()
        if not txt:
            return
        x = self.widget.winfo_rootx() + 18
        y = self.widget.winfo_rooty() + self.widget.winfo_height() + 4
        tw = tk.Toplevel(self.widget)
        tw.wm_overrideredirect(True)
        tw.wm_geometry(f"+{x}+{y}")
        tk.Label(
            tw, text=txt, justify="left", bg="#0F172A", fg="#E2E8F0",
            relief="solid", borderwidth=1, padx=8, pady=6,
            font=theme.font("MONO"), wraplength=theme.scaled(420),
        ).pack()
        self._tip = tw

    def _hide(self, _evt=None):
        if self._tip is not None:
            try:
                self._tip.destroy()
            except Exception:
                pass
            self._tip = None


def format_param_tooltip(spec):
    if spec.kind in ("float", "int") and (spec.min is not None or spec.max is not None):
        rng = f"\nRange: [{spec.min}, {spec.max}] {spec.unit}   Default: {spec.default}"
    elif spec.kind == "enum":
        rng = f"\nChoices: {', '.join(str(c) for c in spec.choices)}   Default: {spec.default}"
    else:
        rng = f"\nDefault: {spec.default}"
    return f"{spec.label} ({spec.key})\n{spec.description}\nFormula: {spec.math_note}{rng}"


class SpatialParamsDialog(tk.Toplevel):
    def __init__(self, parent, scene, on_change=None):
        super().__init__(parent)
        self.scene = scene
        self.on_change = on_change
        self.vars = {}
        p = theme.PALETTE
        self.title("Spatial Audio v3 — Parameter Registry & Math Reference")
        self.configure(bg=p["bg"])
        self.geometry(f"{theme.scaled(780)}x{theme.scaled(580)}")
        self.transient(parent)

        top = tk.Frame(self, bg=p["bg"], padx=10, pady=8)
        top.pack(fill="x")
        tk.Label(top, text="PARAMETER REGISTRY (hover any label for exact math formula)",
                 bg=p["bg"], fg=p["accent"], font=theme.font("UI_BOLD")).pack(side="left")
        ttk.Button(top, text="RESET ALL TO DEFAULTS", style="Neutral.TButton",
                   command=self._reset_all).pack(side="right")

        nb = ttk.Notebook(self)
        nb.pack(fill="both", expand=True, padx=10, pady=(0, 8))

        for grp in sp_reg.GROUPS:
            specs = [s for s in sp_reg.PARAM_REGISTRY if s.group == grp]
            frame = tk.Frame(nb, bg=p["bg"], padx=10, pady=8)
            nb.add(frame, text=grp)
            hdr = tk.Frame(frame, bg=p["bg"])
            hdr.pack(fill="x", pady=(0, 6))
            tk.Label(hdr, text=f"{grp} Parameters ({len(specs)})",
                     bg=p["bg"], fg=p["text"], font=theme.font("UI_BOLD")).pack(side="left")
            ttk.Button(hdr, text=f"Reset {grp}", style="Neutral.TButton",
                       command=lambda g=grp: self._reset_group(g)).pack(side="right")

            grid_f = tk.Frame(frame, bg=p["bg"])
            grid_f.pack(fill="both", expand=True)
            grid_f.columnconfigure(2, weight=1)

            for row_i, spec in enumerate(specs):
                unit_s = f" [{spec.unit}]" if spec.unit else ""
                lbl = tk.Label(grid_f, text=f"{spec.label}{unit_s}",
                               bg=p["bg"], fg=p["text"], font=theme.font("SMALL"), cursor="question_arrow")
                lbl.grid(row=row_i, column=0, sticky="w", padx=(0, 10), pady=2)
                _HoverMathTooltip(lbl, lambda s=spec: format_param_tooltip(s))

                val = self.scene.params[spec.key]
                if spec.kind == "bool":
                    v = tk.BooleanVar(value=bool(val))
                    self.vars[spec.key] = v
                    w = tk.Checkbutton(grid_f, text="", variable=v,
                                       command=lambda k=spec.key: self._apply_key(k),
                                       bg=p["bg"], activebackground=p["bg"], selectcolor=p["surface2"], fg=p["accent"])
                elif spec.kind == "enum":
                    v = tk.StringVar(value=str(val))
                    self.vars[spec.key] = v
                    w = ttk.Combobox(grid_f, textvariable=v, state="readonly", width=18,
                                     values=[str(c) for c in spec.choices])
                    w.bind("<<ComboboxSelected>>", lambda _e, k=spec.key: self._apply_key(k))
                else:
                    v = tk.StringVar(value=str(val))
                    self.vars[spec.key] = v
                    w = tk.Entry(grid_f, textvariable=v, width=14, bg=p["surface2"], fg=p["text"],
                                 insertbackground="white", relief="flat", font=theme.font("MONO"))
                    w.bind("<Return>", lambda _e, k=spec.key: self._apply_key(k))
                    w.bind("<FocusOut>", lambda _e, k=spec.key: self._apply_key(k))
                w.grid(row=row_i, column=1, sticky="w", padx=(0, 8), pady=2)
                _HoverMathTooltip(w, lambda s=spec: format_param_tooltip(s))

                tk.Label(grid_f, text=spec.math_note[:46],
                         bg=p["bg"], fg=p["muted"], font=theme.font("MONO")).grid(row=row_i, column=2, sticky="w", padx=(0, 8), pady=2)
                ttk.Button(grid_f, text="↺", width=3, style="Neutral.TButton",
                           command=lambda k=spec.key: self._reset_one(k)).grid(row=row_i, column=3, sticky="e", pady=2)

        lim_f = tk.Frame(nb, bg=p["bg"], padx=12, pady=10)
        nb.add(lim_f, text="Honest Limits")
        txt = tk.Text(lim_f, bg=p["surface1"], fg=p["text"], font=theme.font("MONO"),
                      relief="flat", wrap="word", padx=10, pady=10)
        txt.insert("1.0", HONEST_LIMITS_TEXT)
        txt.config(state="disabled")
        txt.pack(fill="both", expand=True)

        foot = tk.Frame(self, bg=p["bg"], padx=10, pady=8)
        foot.pack(fill="x")
        ttk.Button(foot, text="CLOSE", style="Primary.TButton", command=self.destroy).pack(side="right")

    def _sync_key_ui(self, key):
        v = self.vars.get(key)
        if v is None:
            return
        cur = self.scene.params[key]
        if isinstance(v, tk.BooleanVar):
            v.set(bool(cur))
        else:
            v.set(str(cur))

    def _apply_key(self, key):
        v = self.vars.get(key)
        if v is None:
            return
        try:
            self.scene.params[key] = v.get()
        except Exception:
            pass
        self._sync_key_ui(key)
        if self.on_change is not None:
            self.on_change()

    def _reset_one(self, key):
        self.scene.params[key] = sp_reg.PARAM_BY_KEY[key].default
        self._sync_key_ui(key)
        if self.on_change is not None:
            self.on_change()

    def _reset_group(self, group):
        for spec in sp_reg.PARAM_REGISTRY:
            if spec.group == group:
                self.scene.params[spec.key] = spec.default
                self._sync_key_ui(spec.key)
        if self.on_change is not None:
            self.on_change()

    def _reset_all(self):
        self.scene.params.reset_all()
        for key in self.vars:
            self._sync_key_ui(key)
        if self.on_change is not None:
            self.on_change()


class BlindABDialog(tk.Toplevel):
    def __init__(self, parent, scene, on_apply_params=None):
        super().__init__(parent)
        self.scene = scene
        self.on_apply_params = on_apply_params
        self._orig_params = scene.params.clone()
        pa, pb = scene.params.clone(), scene.params.clone()
        pa["panner"], pb["panner"] = "vbap", "ambisonic"
        self.session = smast.BlindABSession("VBAP (Setting A)", pa, "Ambisonics (Setting B)", pb, n_trials=6)
        p = theme.PALETTE
        self.title("Blind A/B Spatial Listening Test")
        self.configure(bg=p["bg"])
        self.geometry(f"{theme.scaled(460)}x{theme.scaled(280)}")
        self.transient(parent)

        frm = tk.Frame(self, bg=p["bg"], padx=14, pady=12)
        frm.pack(fill="both", expand=True)
        self.hdr_lbl = tk.Label(frm, text="", bg=p["bg"], fg=p["accent"], font=theme.font("UI_BOLD"))
        self.hdr_lbl.pack(anchor="w", pady=(0, 8))

        btn_row = tk.Frame(frm, bg=p["bg"])
        btn_row.pack(fill="x", pady=6)
        ttk.Button(btn_row, text="LISTEN X", style="Primary.TButton",
                   command=lambda: self._audition("X")).pack(side="left", padx=(0, 8))
        ttk.Button(btn_row, text="LISTEN Y", style="Primary.TButton",
                   command=lambda: self._audition("Y")).pack(side="left")

        vote_row = tk.Frame(frm, bg=p["bg"])
        vote_row.pack(fill="x", pady=10)
        for lbl, ch in (("Prefer X", "X"), ("No Difference", "same"), ("Prefer Y", "Y")):
            ttk.Button(vote_row, text=lbl, style="Neutral.TButton",
                       command=lambda c=ch: self._vote(c)).pack(side="left", padx=(0, 8))

        self.res_lbl = tk.Label(frm, text="Audition X and Y, then pick your preference.",
                                bg=p["surface1"], fg=p["text"], font=theme.font("MONO"),
                                justify="left", anchor="w", padx=8, pady=8)
        self.res_lbl.pack(fill="both", expand=True, pady=(6, 0))
        self.protocol("WM_DELETE_WINDOW", self._close)
        self._refresh()

    def _refresh(self):
        if self.session.is_complete():
            s = self.session.finalize()
            self.hdr_lbl.config(text="Blind A/B Test Complete — Results Revealed")
            self.res_lbl.config(
                text=(f"A ({s.label_a}): {s.picked_a} / {s.n_trials}\n"
                      f"B ({s.label_b}): {s.picked_b} / {s.n_trials}\n"
                      f"Same: {s.picked_same} / {s.n_trials}\n"
                      f"Two-sided binomial p = {s.binomial_p_value:.4f}")
            )
        else:
            self.hdr_lbl.config(text=f"Trial {self.session.current_index + 1} of {self.session.n_trials} (Hidden X vs Y)")

    def _audition(self, slot):
        if self.session.is_complete():
            return
        self.scene.params = self.session.get_hidden_params(self.session.current_index, slot).clone()
        if self.on_apply_params is not None:
            self.on_apply_params()
        self.res_lbl.config(text=f"Now auditioning hidden setting {slot}...")

    def _vote(self, choice):
        if self.session.is_complete():
            return
        self.session.record_choice(choice)
        self._refresh()

    def _close(self):
        self.scene.params = self._orig_params.clone()
        if self.on_apply_params is not None:
            self.on_apply_params()
        self.destroy()
