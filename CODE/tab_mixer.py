"""
tab_mixer.py  (Phase 9 / T014)
The Mixer tab: one channel strip per track, a master strip, and a compact inline FX rack.

Replaces tabs.MixerTab through tabs.load_tab("mixer", ...). app.py and tabs.py are not edited.

Channel strip (top to bottom): track name, ARM / M / S toggles, PAN slider, vertical volume
fader with a level meter, volume readout, five FX on/off toggles (EQ CMP DST DLY REV) and an
"FX..." button that opens the existing FxDialog. The master strip has the same layout with the
master fader (engine.master_gain, kept in step with the top-bar slider), L/R meters and a
MASTER FX button.

Where the numbers come from:
  * per-track level: `track.peak`, one float the audio callback sets for every track on each
    block (post-fader, 0.0 when silent, muted, or stopped). Tracks that never ran have no such
    attribute yet, so the tab reads it with getattr(..., 0.0).
  * master level: engine.peak_l / engine.peak_r.
The tab shows meters only while the engine stream is active (engine.is_active), so a stale
value left over from a closed stream is never drawn.

Track state changes made here go through the same calls as the Tracks tab strips
(engine.arm_track, app._on_track_changed) so both tabs stay equal; on_show() re-syncs the whole
tab from the model and adds / removes strips when the track list changed.
"""
import math
import tkinter as tk
from tkinter import ttk

import desk_quad as dq
import speaker_sets as ssets
import quad_mixer
import spatial_params as sp_reg
import upmix_612 as u612
import ui_theme as theme
from scroll_frame import ScrollableFrame
from tabs import BaseTab
from fx_dialog import FxDialog

FX_SLOTS = (("EQ", "eq"), ("CMP", "compressor"), ("DST", "distortion"),
            ("DLY", "delay"), ("REV", "reverb"))

STRIP_WIDTH = 104          # px at scale 1.0
MASTER_WIDTH = 132
FADER_LENGTH = 176
METER_WIDTH = 12
METER_FLOOR_DB = -60.0
METER_DECAY = 0.82         # displayed level falls to 82 % per 150 ms tick when the signal drops
CLIP_LEVEL = 0.99

_ARM_ON = "#FF3333"
_MUTE_ON = "#FFAA00"
_SOLO_ON = "#FFEE33"


def level_to_fraction(level):
    """Meter height 0..1 for a linear level (dB scale from -60 dB to 0 dB, clipped at 1)."""
    if level <= 0.0:
        return 0.0
    db = 20.0 * math.log10(level)
    if db <= METER_FLOOR_DB:
        return 0.0
    return min(1.0, (db - METER_FLOOR_DB) / -METER_FLOOR_DB)


def format_gain(gain):
    """'-6.0 dB' style readout for a linear gain; '-inf' at zero."""
    if gain <= 0.0005:
        return "-inf dB"
    return f"{20.0 * math.log10(gain):+.1f} dB"


def format_pan(pan):
    if abs(pan) < 0.02:
        return "C"
    return f"{abs(pan):.2f}{'L' if pan < 0 else 'R'}"


def _toggle(parent, text, var, color, command, width=3):
    """A small push-to-toggle button (Checkbutton without indicator)."""
    p = theme.PALETTE
    return tk.Checkbutton(parent, text=text, variable=var, command=command, indicatoron=False,
                          width=width, bg=p["surface3"], fg=p["text"], selectcolor=color,
                          activebackground="#444444", activeforeground=p["text"],
                          font=theme.font("SMALL"), relief="flat", bd=0, highlightthickness=0,
                          padx=2, pady=3, takefocus=False)


class _Meter:
    """Vertical level bar on a tk.Canvas. Fixed pixel size; the Mixer tab rebuilds strips on a scale change."""

    def __init__(self, parent, height, channels=1):
        self.channels = channels
        self.width = theme.scaled(METER_WIDTH) * channels + theme.scaled(2) * (channels - 1)
        self.height = height
        self.canvas = tk.Canvas(parent, width=self.width, height=height, bg="#0A0A0A",
                                highlightthickness=0, bd=0)
        self.shown = [0.0] * channels        # displayed linear levels (with fall-off)

    def update(self, levels):
        self.canvas.delete("all")
        cw = theme.scaled(METER_WIDTH)
        gap = theme.scaled(2)
        for i, level in enumerate(levels):
            shown = max(level, self.shown[i] * METER_DECAY)
            self.shown[i] = shown if shown > 1e-4 else 0.0
            frac = level_to_fraction(self.shown[i])
            x0 = i * (cw + gap)
            if frac > 0:
                top = self.height - int(frac * self.height)
                color = "#FF3333" if self.shown[i] >= CLIP_LEVEL else (
                    "#FFCC00" if frac > 0.85 else "#00FF66")
                self.canvas.create_rectangle(x0, top, x0 + cw, self.height, fill=color, width=0)

    def reset(self):
        self.shown = [0.0] * self.channels
        self.canvas.delete("all")


class _FxRack:
    """Five on/off toggles bound to an EffectsChain's `enabled` flags plus a button that opens
    the full rack. `get_chains()` returns the chains to switch (one for a track, L and R for
    the master bus); `after_change()` runs after a toggle (the master bus mirrors L into R)."""

    def __init__(self, parent, get_chains, open_full, open_text="FX...", after_change=None):
        self.get_chains = get_chains
        self.after_change = after_change
        self.vars = {}
        self.buttons = {}
        box = tk.Frame(parent, bg=theme.PALETTE["surface1"])
        self.frame = box
        for label, attr in FX_SLOTS:
            var = tk.BooleanVar(value=False)
            btn = _toggle(box, label, var, theme.PALETTE["fx"], lambda a=attr: self._on_toggle(a),
                          width=6)
            btn.pack(fill="x", pady=1)
            self.vars[attr] = var
            self.buttons[attr] = btn
        ttk.Button(box, text=open_text, style="Fx.TButton", takefocus=False,
                   command=open_full).pack(fill="x", pady=(3, 0))
        self.sync()

    def _on_toggle(self, attr):
        on = self.vars[attr].get()
        for chain in self.get_chains():
            getattr(chain, attr).enabled = on
        if self.after_change:
            self.after_change()

    def sync(self):
        chains = self.get_chains()
        for _label, attr in FX_SLOTS:
            self.vars[attr].set(bool(getattr(chains[0], attr).enabled))


class ChannelStrip(tk.Frame):
    """One track's strip. All widget state is re-read from the Track by sync()."""

    def __init__(self, parent, tab, track):
        p = theme.PALETTE
        super().__init__(parent, bg=p["surface1"], width=theme.scaled(STRIP_WIDTH),
                         highlightbackground=p["border"], highlightthickness=1)
        self.tab = tab
        self.track = track
        self.arm_var = tk.BooleanVar(value=track.armed)
        self.mute_var = tk.BooleanVar(value=track.mute)
        self.solo_var = tk.BooleanVar(value=track.solo)

        self.name_lbl = tk.Label(self, text=track.name, bg=p["surface1"], fg=track.color,
                                 font=theme.font("UI_BOLD"), anchor="center")
        self.name_lbl.pack(fill="x", padx=4, pady=(6, 4))

        row = tk.Frame(self, bg=p["surface1"])
        row.pack(padx=4, pady=2)
        self.arm_btn = _toggle(row, "ARM", self.arm_var, _ARM_ON, self._on_arm)
        self.mute_btn = _toggle(row, "M", self.mute_var, _MUTE_ON, self._on_mute, width=2)
        self.solo_btn = _toggle(row, "S", self.solo_var, _SOLO_ON, self._on_solo, width=2)
        self.solo_btn.configure(fg=p["text"])
        for b in (self.arm_btn, self.mute_btn, self.solo_btn):
            b.pack(side="left", padx=1)

        tk.Label(self, text="PAN", bg=p["surface1"], fg=p["muted"], font=theme.font("SMALL")).pack(
            pady=(6, 0))
        self.pan_scale = tk.Scale(self, from_=-1.0, to=1.0, resolution=0.01, orient="horizontal",
                                  showvalue=False, length=theme.scaled(STRIP_WIDTH - 24),
                                  bg=p["surface1"], troughcolor=p["surface2"], fg=p["text"],
                                  highlightthickness=0, bd=0, sliderlength=theme.scaled(16),
                                  command=self._on_pan)
        self.pan_scale.pack(padx=4)
        self.pan_scale.bind("<Double-Button-1>", lambda e: (self.pan_scale.set(0.0), "break")[1])
        self.pan_lbl = tk.Label(self, text="C", bg=p["surface1"], fg="#00CFFF",
                                font=theme.font("SMALL"))
        self.pan_lbl.pack()

        mid = tk.Frame(self, bg=p["surface1"])
        mid.pack(pady=(6, 0))
        self.vol_scale = tk.Scale(mid, from_=2.0, to=0.0, resolution=0.01, orient="vertical",
                                  showvalue=False, length=theme.scaled(FADER_LENGTH),
                                  bg=p["surface1"], troughcolor=p["surface2"], fg=p["text"],
                                  highlightthickness=0, bd=0, sliderlength=theme.scaled(22),
                                  width=theme.scaled(18), command=self._on_vol)
        self.vol_scale.pack(side="left", padx=(0, 6))
        self.vol_scale.bind("<Double-Button-1>", lambda e: (self.vol_scale.set(1.0), "break")[1])
        self.meter = _Meter(mid, theme.scaled(FADER_LENGTH))
        self.meter.canvas.pack(side="left")
        self.vol_lbl = tk.Label(self, text="0.0 dB", bg=p["surface1"], fg=p["accent"],
                                font=theme.font("SMALL"))
        self.vol_lbl.pack(pady=(2, 6))

        self.rack = _FxRack(self, lambda: [self.track.effects],
                            lambda: tab.app.open_fx(self.track))
        self.rack.frame.pack(fill="x", padx=6, pady=(0, 8))
        self.sync()

    # ---- model -> widgets (no commands fire for Checkbutton var.set; Scale.set may call
    # its command, which only writes the same value back) ------------------------------- #
    def sync(self):
        t = self.track
        self.name_lbl.configure(text=t.name, fg=t.color)
        self.arm_var.set(t.armed)
        self.mute_var.set(t.mute)
        self.solo_var.set(t.solo)
        self.vol_scale.set(t.gain)
        self.pan_scale.set(t.pan)
        self.vol_lbl.configure(text=format_gain(t.gain))
        self.pan_lbl.configure(text=format_pan(t.pan))
        self.rack.sync()

    # ---- widgets -> model -------------------------------------------------------------- #
    def _on_arm(self):
        self.tab.app.engine.arm_track(self.track, self.arm_var.get())
        self.tab.app._on_track_changed()       # Tracks tab strips re-sync (arming unarms others)
        self.tab.sync_states()

    def _on_mute(self):
        self.track.mute = self.mute_var.get()
        self.tab.app._on_track_changed()

    def _on_solo(self):
        self.track.solo = self.solo_var.get()
        self.tab.app._on_track_changed()

    def _on_vol(self, val):
        self.track.gain = float(val)
        self.vol_lbl.configure(text=format_gain(self.track.gain))
        self.tab.sync_tracks_tab_strip(self.track)

    def _on_pan(self, val):
        self.track.pan = float(val)
        self.pan_lbl.configure(text=format_pan(self.track.pan))
        self.tab.sync_tracks_tab_strip(self.track)

    # ---- meter ------------------------------------------------------------------------- #
    def update_meter(self, live):
        self.meter.update([float(getattr(self.track, "peak", 0.0)) if live else 0.0])


class MasterStrip(tk.Frame):
    def __init__(self, parent, tab):
        p = theme.PALETTE
        super().__init__(parent, bg=p["surface1"], width=theme.scaled(MASTER_WIDTH),
                         highlightbackground=p["accent"], highlightthickness=1)
        self.tab = tab
        engine = tab.app.engine
        tk.Label(self, text="MASTER", bg=p["surface1"], fg=p["accent"],
                 font=theme.font("UI_BOLD")).pack(padx=4, pady=(6, 4))
        # same height as a channel strip's ARM/M/S + PAN rows so the faders line up
        tk.Frame(self, bg=p["surface1"], height=theme.scaled(84)).pack()
        mid = tk.Frame(self, bg=p["surface1"])
        mid.pack(pady=(6, 0))
        self.vol_scale = tk.Scale(mid, from_=2.0, to=0.0, resolution=0.01, orient="vertical",
                                  showvalue=False, length=theme.scaled(FADER_LENGTH),
                                  bg=p["surface1"], troughcolor=p["surface2"], fg=p["text"],
                                  highlightthickness=0, bd=0, sliderlength=theme.scaled(22),
                                  width=theme.scaled(18), command=self._on_vol)
        self.vol_scale.pack(side="left", padx=(0, 6))
        self.vol_scale.bind("<Double-Button-1>", lambda e: (self.vol_scale.set(1.0), "break")[1])
        self.meter = _Meter(mid, theme.scaled(FADER_LENGTH), channels=2)
        self.meter.canvas.pack(side="left")
        self.vol_lbl = tk.Label(self, text="0.0 dB", bg=p["surface1"], fg=p["accent"],
                                font=theme.font("SMALL"))
        self.vol_lbl.pack(pady=(2, 6))
        self.rack = _FxRack(self, lambda: [engine.master_fx_l, engine.master_fx_r],
                            tab.app.open_master_fx, open_text="MASTER FX...")
        self.rack.frame.pack(fill="x", padx=6, pady=(0, 8))
        self.sync()

    def sync(self):
        gain = self.tab.app.engine.master_gain
        self.vol_scale.set(gain)
        self.vol_lbl.configure(text=format_gain(gain))
        # the master chains are normally identical; show the L chain
        self.rack.sync()

    def _on_vol(self, val):
        engine = self.tab.app.engine
        engine.master_gain = float(val)
        self.vol_lbl.configure(text=format_gain(engine.master_gain))
        top = getattr(self.tab.app, "master_vol", None)     # keep the top-bar slider in step
        if top is not None and abs(float(top.get()) - engine.master_gain) > 1e-6:
            top.set(engine.master_gain)

    def update_meter(self, live):
        e = self.tab.app.engine
        self.meter.update([float(e.peak_l), float(e.peak_r)] if live else [0.0, 0.0])


class QuadLevelsStrip(tk.Frame):
    """Quad levels (Desk Quad, Phase D3): the three level sliders CTK / Altec / Common, a Reset
    button per slider and the readout `Front -4.8 dB | Rear +0.0 dB | Front minus rear -4.8 dB`.

    The sliders write the registry settings `quad_level_ctk_db`, `quad_level_altec_db` and
    `quad_level_common_db` of the engine's spatial scene, the same three keys the Layout tab
    sliders write; the audio callback reads them once per block. Each tab calls the other's
    `sync_levels()` after a change, so the two stay equal (like the master fader and the top-bar
    slider). With a 2-channel stream, or any mode other than 4-speaker quad, the values are only
    stored and the strip says so.
    """

    def __init__(self, parent, tab):
        p = theme.PALETTE
        super().__init__(parent, bg=p["surface1"], highlightbackground=p["border"],
                         highlightthickness=1)
        self.tab = tab
        self._syncing = False
        self.vars = {}
        head = tk.Frame(self, bg=p["surface1"])
        head.grid(row=0, column=0, columnspan=3, sticky="ew", padx=8, pady=(2, 0))
        tk.Label(head, text="QUAD LEVELS", bg=p["surface1"], fg=p["accent"],
                 font=theme.font("UI_BOLD")).pack(side="left")
        self.readout_lbl = tk.Label(head, text="", bg=p["surface1"], fg=p["accent"],
                                    font=theme.font("MONO"), anchor="w")
        self.readout_lbl.pack(side="left", padx=(12, 0))
        self.status_lbl = tk.Label(head, text="", bg=p["surface1"], fg=p["muted"],
                                   font=theme.font("SMALL"), anchor="w")
        self.status_lbl.pack(side="left", padx=(12, 0))
        for i, (key, name) in enumerate(dq.LEVEL_SLIDERS):
            spec = sp_reg.PARAM_BY_KEY[key]
            cell = tk.Frame(self, bg=p["surface1"])
            cell.grid(row=1, column=i, sticky="ew", padx=(8, 4), pady=(0, 2))
            self.columnconfigure(i, weight=1)
            tk.Label(cell, text=f"{name} dB", bg=p["surface1"], fg=p["muted"],
                     font=theme.font("SMALL")).pack(side="left")
            var = tk.DoubleVar(value=float(spec.default))
            self.vars[key] = var
            scale = tk.Scale(cell, from_=spec.min, to=spec.max, resolution=0.1, orient="horizontal",
                             variable=var, showvalue=True, length=theme.scaled(140),
                             bg=p["surface1"], troughcolor=p["surface2"], fg=p["accent"],
                             highlightthickness=0, bd=0, sliderlength=theme.scaled(16),
                             command=lambda _v, k=key: self._on_slider(k))
            scale.pack(side="left", fill="x", expand=True, padx=4)
            scale.bind("<Double-Button-1>", lambda e, k=key: (self._reset(k), "break")[1])
            tk.Button(cell, text="Reset", command=lambda k=key: self._reset(k), bg=p["surface2"],
                      fg=p["text"], relief="flat", font=theme.font("SMALL"),
                      padx=6, pady=0).pack(side="left")
        self.sync()

    @property
    def params(self):
        return self.tab.engine.spatial_scene.params

    # ---- widgets -> settings ----------------------------------------------------------- #
    def _on_slider(self, key):
        if self._syncing:
            return
        self.params.set(key, self.vars[key].get(), strict=False)
        self._update_readout()
        self.tab.mirror_levels_to_layout()

    def _reset(self, key):
        self.params.set(key, sp_reg.PARAM_BY_KEY[key].default, strict=False)
        self.sync()
        self.tab.mirror_levels_to_layout()

    # ---- settings -> widgets ----------------------------------------------------------- #
    def sync(self):
        self._syncing = True
        try:
            for key, var in self.vars.items():
                val = float(self.params[key])
                if abs(float(var.get()) - val) > 1e-9:
                    var.set(val)
        finally:
            self._syncing = False
        self._update_readout()
        self.update_status()

    def _update_readout(self):
        self.readout_lbl.configure(text=dq.levels_readout(self.params))

    def update_status(self):
        e = self.tab.engine
        on = quad_mixer.levels_active(e.spatial_scene, e._stream_channels_out(),
                                      bool(getattr(e, "is_active", False)))
        self.status_lbl.configure(
            text="active: all four speakers" if on else
            "stored only (needs the 4-speaker quad mode on a running 4-channel stream)",
            fg=theme.PALETTE["accent"] if on else theme.PALETTE["muted"])


class HexLevelsStrip(tk.Frame):
    """Desk Hex levels (Phase H8): Front / Side / Rear / Common sliders with Reset per slider,
    Reset all, effective dB readout and 'active: all six speakers' / 'stored only' status."""

    def __init__(self, parent, tab):
        p = theme.PALETTE
        super().__init__(parent, bg=p["surface1"], highlightbackground=p["border"],
                         highlightthickness=1)
        self.tab = tab
        self._syncing = False
        self.vars = {}
        n_cols = len(ssets.HEX_LEVEL_SLIDERS)
        head = tk.Frame(self, bg=p["surface1"])
        head.grid(row=0, column=0, columnspan=n_cols, sticky="ew", padx=8, pady=(2, 0))
        tk.Label(head, text="HEX LEVELS", bg=p["surface1"], fg=p["accent"],
                 font=theme.font("UI_BOLD")).pack(side="left")
        self.readout_lbl = tk.Label(head, text="", bg=p["surface1"], fg=p["accent"],
                                    font=theme.font("MONO"), anchor="w")
        self.readout_lbl.pack(side="left", padx=(12, 0))
        self.status_lbl = tk.Label(head, text="", bg=p["surface1"], fg=p["muted"],
                                   font=theme.font("SMALL"), anchor="w")
        self.status_lbl.pack(side="left", padx=(12, 0))
        tk.Button(head, text="Reset all", command=self.reset_all, bg=p["surface2"],
                  fg=p["text"], relief="flat", font=theme.font("SMALL"),
                  padx=6, pady=0).pack(side="right")
        for i, (key, name) in enumerate(ssets.HEX_LEVEL_SLIDERS):
            spec = sp_reg.PARAM_BY_KEY[key]
            cell = tk.Frame(self, bg=p["surface1"])
            cell.grid(row=1, column=i, sticky="ew", padx=(8, 4), pady=(0, 2))
            self.columnconfigure(i, weight=1)
            tk.Label(cell, text=f"{name} dB", bg=p["surface1"], fg=p["muted"],
                     font=theme.font("SMALL")).pack(side="left")
            var = tk.DoubleVar(value=float(spec.default))
            self.vars[key] = var
            scale = tk.Scale(cell, from_=spec.min, to=spec.max, resolution=0.1, orient="horizontal",
                             variable=var, showvalue=True, length=theme.scaled(115),
                             bg=p["surface1"], troughcolor=p["surface2"], fg=p["accent"],
                             highlightthickness=0, bd=0, sliderlength=theme.scaled(16),
                             command=lambda _v, k=key: self._on_slider(k))
            scale.pack(side="left", fill="x", expand=True, padx=4)
            scale.bind("<Double-Button-1>", lambda e, k=key: (self._reset(k), "break")[1])
            tk.Button(cell, text="Reset", command=lambda k=key: self._reset(k), bg=p["surface2"],
                      fg=p["text"], relief="flat", font=theme.font("SMALL"),
                      padx=6, pady=0).pack(side="left")
        self.sync()

    @property
    def params(self):
        return self.tab.engine.spatial_scene.params

    def _on_slider(self, key):
        if self._syncing:
            return
        self.params.set(key, self.vars[key].get(), strict=False)
        self._update_readout()
        self.tab.mirror_levels_to_layout()

    def _reset(self, key):
        self.params.set(key, sp_reg.PARAM_BY_KEY[key].default, strict=False)
        self.sync()
        self.tab.mirror_levels_to_layout()

    def reset_all(self):
        for key in ssets.HEX_LEVEL_KEYS:
            self.params.set(key, sp_reg.PARAM_BY_KEY[key].default, strict=False)
        self.sync()
        self.tab.mirror_levels_to_layout()

    def sync(self):
        self._syncing = True
        try:
            for key, var in self.vars.items():
                val = float(self.params[key])
                if abs(float(var.get()) - val) > 1e-9:
                    var.set(val)
        finally:
            self._syncing = False
        self._update_readout()
        self.update_status()

    def _update_readout(self):
        self.readout_lbl.configure(text=ssets.hex_levels_readout(self.params))

    def update_status(self):
        e = self.tab.engine
        on = quad_mixer.hex_levels_active(e.spatial_scene, e._stream_channels_out(), bool(getattr(e, "is_active", False)))
        self.status_lbl.configure(
            text="active: all six speakers" if on else "stored only (needs the 6-speaker hex mode on a running 6-channel stream)",
            fg=theme.PALETTE["accent"] if on else theme.PALETTE["muted"])


class Hex612LevelsStrip(tk.Frame):
    METER_LABELS = ("FL", "FR", "SL", "SR", "RL", "RR", "TL", "TR", "SUB")

    def __init__(self, parent, tab):
        p = theme.PALETTE
        super().__init__(parent, bg=p["surface1"], highlightbackground=p["border"], highlightthickness=1)
        self.tab = tab; self._syncing = False; self.vars = {}
        n_cols = len(ssets.HEX612_LEVEL_SLIDERS)
        head = tk.Frame(self, bg=p["surface1"])
        head.grid(row=0, column=0, columnspan=n_cols, sticky="ew", padx=8, pady=(2, 0))
        tk.Label(head, text="6.1.2 DOME LEVELS", bg=p["surface1"], fg=p["accent"], font=theme.font("UI_BOLD")).pack(side="left")
        self.readout_lbl = tk.Label(head, text="", bg=p["surface1"], fg=p["accent"], font=theme.font("MONO"), anchor="w")
        self.readout_lbl.pack(side="left", padx=(10, 0))
        self.status_lbl = tk.Label(head, text="", bg=p["surface1"], fg=p["muted"], font=theme.font("SMALL"), anchor="w")
        self.status_lbl.pack(side="left", padx=(10, 0))
        tk.Button(head, text="Reset all", command=self.reset_all, bg=p["surface2"], fg=p["text"], relief="flat", font=theme.font("SMALL"), padx=6, pady=0).pack(side="right")
        for i, (key, name) in enumerate(ssets.HEX612_LEVEL_SLIDERS):
            spec = sp_reg.PARAM_BY_KEY[key]
            cell = tk.Frame(self, bg=p["surface1"]); cell.grid(row=1, column=i, sticky="ew", padx=(6, 4), pady=(0, 2)); self.columnconfigure(i, weight=1)
            tk.Label(cell, text=name.split(" (")[0], bg=p["surface1"], fg=p["muted"], font=theme.font("SMALL")).pack(side="left")
            var = tk.DoubleVar(value=float(spec.default)); self.vars[key] = var
            scale = tk.Scale(cell, from_=spec.min, to=spec.max, resolution=0.1, orient="horizontal", variable=var, showvalue=True, length=theme.scaled(85), bg=p["surface1"], troughcolor=p["surface2"], fg=p["accent"], highlightthickness=0, bd=0, sliderlength=theme.scaled(14), command=lambda _v, k=key: self._on_slider(k))
            scale.pack(side="left", fill="x", expand=True, padx=2)
            scale.bind("<Double-Button-1>", lambda e, k=key: (self._reset(k), "break")[1])
            tk.Button(cell, text="R", command=lambda k=key: self._reset(k), bg=p["surface2"], fg=p["text"], relief="flat", font=theme.font("SMALL"), padx=4, pady=0).pack(side="left")
        mrow = tk.Frame(self, bg=p["surface1"]); mrow.grid(row=2, column=0, columnspan=n_cols, sticky="ew", padx=8, pady=(2, 4))
        tk.Label(mrow, text="8ch+Sub:", bg=p["surface1"], fg=p["muted"], font=theme.font("SMALL")).pack(side="left", padx=(0, 6))
        self._meter_bars = {}
        self._meter_shown = {lbl: 0.0 for lbl in self.METER_LABELS}
        for lbl in self.METER_LABELS:
            mf = tk.Frame(mrow, bg=p["surface1"]); mf.pack(side="left", padx=4)
            tk.Label(mf, text=lbl, bg=p["surface1"], fg="#00CFFF" if lbl in ("TL", "TR") else ("#FF9900" if lbl == "SUB" else p["muted"]), font=theme.font("SMALL")).pack(side="left", padx=(0, 2))
            cv = tk.Canvas(mf, width=theme.scaled(46), height=theme.scaled(10), bg="#0A0A0A", highlightthickness=0); cv.pack(side="left")
            self._meter_bars[lbl] = cv
        self.sync()

    @property
    def params(self): return self.tab.engine.spatial_scene.params

    def _on_slider(self, key):
        if self._syncing: return
        self.params.set(key, self.vars[key].get(), strict=False); self._update_readout(); self.tab.mirror_levels_to_layout()

    def _reset(self, key):
        self.params.set(key, sp_reg.PARAM_BY_KEY[key].default, strict=False); self.sync(); self.tab.mirror_levels_to_layout()

    def reset_all(self):
        for key in ssets.HEX612_LEVEL_KEYS + ("dh_sub_tap_db",): self.params.set(key, sp_reg.PARAM_BY_KEY[key].default, strict=False)
        self.sync(); self.tab.mirror_levels_to_layout()

    def sync(self):
        self._syncing = True
        try:
            for key, var in self.vars.items():
                val = float(self.params[key])
                if abs(float(var.get()) - val) > 1e-9: var.set(val)
        finally: self._syncing = False
        self._update_readout(); self.update_status()

    def _update_readout(self): self.readout_lbl.configure(text=ssets.hex612_levels_readout(self.params))

    def update_status(self):
        e = self.tab.engine; ch = e._stream_channels_out(); act = bool(getattr(e, "is_active", False))
        on612 = quad_mixer.hex612_levels_active(e.spatial_scene, ch, act); on6 = quad_mixer.hex_levels_active(e.spatial_scene, ch, act)
        txt = ("active: 6.1.2 (all 8 speakers + sub)" if on612 else ("active: 6.0 hex fallback (USB detached)" if on6 else "stored only (attach USB dongle on 6ch stream)"))
        self.status_lbl.configure(text=txt, fg=theme.PALETTE["accent"] if (on612 or on6) else theme.PALETTE["muted"])

    def update_meters(self, live):
        e = self.tab.engine; pks = getattr(e, "channel_peaks", None) if live else None; sub_pk = float(getattr(e, "sub_peak", 0.0)) if live else 0.0
        for idx, lbl in enumerate(self.METER_LABELS):
            cv = self._meter_bars[lbl]
            raw = sub_pk if lbl == "SUB" else (float(pks[idx]) if (pks is not None and idx < len(pks)) else 0.0)
            shown = max(raw, self._meter_shown.get(lbl, 0.0) * METER_DECAY) if live else 0.0
            if shown < 1e-4: shown = 0.0
            self._meter_shown[lbl] = shown
            frac = level_to_fraction(shown)
            try:
                w = max(1, int(cv.winfo_width() or theme.scaled(46))); h = max(1, int(cv.winfo_height() or theme.scaled(10)))
                cv.delete("all"); fw = int(frac * w)
                if fw > 0:
                    col = "#FF4444" if shown >= CLIP_LEVEL else ("#FF9900" if lbl == "SUB" else ("#00CFFF" if lbl in ("TL", "TR") else "#00FF66"))
                    cv.create_rectangle(0, 0, fw, h, fill=col, outline="")
            except tk.TclError: pass


class Upmix612Strip(tk.Frame):
    """Phase A4: Compact 6.1.2 Pure-Math STFT Upmixer strip (mirrored with Layout tab)."""

    def __init__(self, parent, tab):
        p = theme.PALETTE
        super().__init__(parent, bg=p["surface1"], highlightbackground=p["border"], highlightthickness=1)
        self.tab = tab; self._syncing = False; self.vars = {}
        n_cols = len(u612.UPMIX_SLIDER_SPECS)

        head = tk.Frame(self, bg=p["surface1"])
        head.grid(row=0, column=0, columnspan=n_cols, sticky="ew", padx=8, pady=(2, 0))
        tk.Label(head, text="6.1.2 IMMERSIVE UPMIX (LAYER 1 DSP)", bg=p["surface1"], fg="#00CFFF", font=theme.font("UI_BOLD")).pack(side="left")

        self.preset_var = tk.StringVar(value=u612.UPMIX_PRESET_LABELS["off"])
        self.preset_combo = ttk.Combobox(head, textvariable=self.preset_var, state="readonly", width=18, values=[lbl for _, lbl in u612.UPMIX_PRESETS])
        self.preset_combo.pack(side="left", padx=(8, 6))
        self.preset_combo.bind("<<ComboboxSelected>>", self._on_preset_selected)

        self.apply_tracks_var = tk.BooleanVar(value=True)
        self.apply_tracks_chk = tk.Checkbutton(
            head, text="Upmix Plain Tracks", variable=self.apply_tracks_var,
            command=self._on_apply_tracks, bg=p["surface1"], fg=p["text"],
            selectcolor=p["surface2"], activebackground=p["surface1"], font=theme.font("SMALL"),
        )
        self.apply_tracks_chk.pack(side="left", padx=(4, 8))

        self.info_lbl = tk.Label(head, text="", bg=p["surface1"], fg=p["muted"], font=theme.font("MONO"), anchor="w")
        self.info_lbl.pack(side="left", padx=(6, 0))
        tk.Button(head, text="Reset Upmix", command=self.reset_all, bg=p["surface2"], fg=p["text"], relief="flat", font=theme.font("SMALL"), padx=6, pady=0).pack(side="right")

        for i, (key, label) in enumerate(u612.UPMIX_SLIDER_SPECS):
            spec = sp_reg.PARAM_BY_KEY[key]
            cell = tk.Frame(self, bg=p["surface1"])
            cell.grid(row=1, column=i, sticky="ew", padx=(6, 4), pady=(0, 2))
            self.columnconfigure(i, weight=1)
            tk.Label(cell, text=label, bg=p["surface1"], fg=p["muted"], font=theme.font("SMALL")).pack(side="left")
            var = tk.DoubleVar(value=float(spec.default)); self.vars[key] = var
            res = 0.5 if key == "upmix_haas_ms" else 0.05
            tk.Scale(
                cell, from_=spec.min, to=spec.max, resolution=res, orient="horizontal",
                variable=var, showvalue=True, length=theme.scaled(78),
                bg=p["surface1"], troughcolor=p["surface2"], fg="#00CFFF",
                highlightthickness=0, bd=0, sliderlength=theme.scaled(12),
                command=lambda _v, k=key: self._on_slider(k),
            ).pack(side="left", fill="x", expand=True, padx=2)
        self.sync()

    def _params(self): return self.tab.engine.spatial_scene.params

    def _on_preset_selected(self, _e=None):
        if self._syncing: return
        lbl = self.preset_var.get()
        key = next((k for k, v in u612.UPMIX_PRESETS if v == lbl), "off")
        u612.apply_upmix_preset(self._params(), key)
        self.sync(); self.tab.mirror_upmix_to_layout()

    def _on_apply_tracks(self):
        if self._syncing: return
        self._params().set("upmix_apply_to_tracks", bool(self.apply_tracks_var.get()), strict=False)
        self.tab.mirror_upmix_to_layout()

    def _on_slider(self, key):
        if self._syncing: return
        self._params().set(key, float(self.vars[key].get()), strict=False)
        self.update_status(); self.tab.mirror_upmix_to_layout()

    def reset_all(self):
        u612.apply_upmix_preset(self._params(), "off")
        self._params().set("upmix_apply_to_tracks", True, strict=False)
        self.sync(); self.tab.mirror_upmix_to_layout()

    def sync(self):
        self._syncing = True
        try:
            ps = self._params()
            pk = str(ps["upmix_preset"])
            self.preset_var.set(u612.UPMIX_PRESET_LABELS.get(pk, u612.UPMIX_PRESET_LABELS["off"]))
            self.apply_tracks_var.set(bool(ps["upmix_apply_to_tracks"]))
            for k, v in self.vars.items(): v.set(float(ps[k]))
            self.update_status()
        finally:
            self._syncing = False

    def update_status(self):
        e = self.tab.engine; ps = self._params(); pk = str(ps["upmix_preset"])
        us = e.upmix_stats() if hasattr(e, "upmix_stats") else {"preset": pk}
        if pk == "off":
            self.info_lbl.configure(text="bypassed (bit-exact direct)", fg=theme.PALETTE["muted"])
        else:
            mode_tag = "MONO-3D" if us.get("is_mono") else "STEREO-PAE"
            self.info_lbl.configure(
                text=(
                    f"STFT {us.get('latency_ms', 10.67):.1f}ms | {mode_tag} | coh={us.get('coherence', 1.0):.2f} | "
                    f"Sur={us.get('surround_pct', 0):.0f}% Ht={us.get('height_pct', 0):.0f}%"
                ),
                fg="#00CFFF",
            )


class HybridAIStrip(tk.Frame):
    """Phase B4: Compact Layer 2 Multi-Model Hybrid AI strip (mirrored with Layout tab)."""

    AI_MODES = (
        ("off", "Off (Layer 1 Math)"),
        ("conductor_0ms", "AI Conductor (0 ms)"),
        ("hybrid_2stem", "Hybrid 2-Stem (Voc/Mus)"),
        ("hybrid_4stem", "Hybrid 4-Stem (V/D/B/O)"),
    )
    AI_SLIDERS = (
        ("ai_conductor_strength", "Conductor"),
        ("ai_semantic_height", "Sky Lift"),
        ("ai_blend", "AI Blend"),
        ("ai_vocal_gain_db", "Vocal dB"),
        ("ai_vocal_elev_deg", "Vocal Elev°"),
        ("ai_bass_sub_boost_db", "Bass Sub dB"),
    )

    def __init__(self, parent, tab):
        p = theme.PALETTE
        super().__init__(parent, bg=p["surface1"], highlightbackground=p["border"], highlightthickness=1)
        self.tab = tab; self._syncing = False; self.vars = {}
        n_cols = len(self.AI_SLIDERS)

        head = tk.Frame(self, bg=p["surface1"])
        head.grid(row=0, column=0, columnspan=n_cols, sticky="ew", padx=8, pady=(2, 0))
        tk.Label(head, text="LAYER 2: HYBRID AI (CONDUCTOR + LIVE STEMS)", bg=p["surface1"], fg="#B266FF", font=theme.font("UI_BOLD")).pack(side="left")

        self.mode_var = tk.StringVar(value=self.AI_MODES[0][1])
        self.mode_combo = ttk.Combobox(head, textvariable=self.mode_var, state="readonly", width=22, values=[lbl for _, lbl in self.AI_MODES])
        self.mode_combo.pack(side="left", padx=(8, 6))
        self.mode_combo.bind("<<ComboboxSelected>>", self._on_mode_selected)

        self.info_lbl = tk.Label(head, text="", bg=p["surface1"], fg=p["muted"], font=theme.font("MONO"), anchor="w")
        self.info_lbl.pack(side="left", padx=(6, 0))
        tk.Button(head, text="Reset AI", command=self.reset_all, bg=p["surface2"], fg=p["text"], relief="flat", font=theme.font("SMALL"), padx=6, pady=0).pack(side="right")
        tk.Button(head, text="Open AI Live ->", command=lambda: self.tab.app.select_tab("ai_live"), bg="#7B2CBF", fg="white", relief="flat", font=theme.font("SMALL"), padx=6, pady=0).pack(side="right", padx=(0, 6))

        for i, (key, label) in enumerate(self.AI_SLIDERS):
            spec = sp_reg.PARAM_BY_KEY[key]
            cell = tk.Frame(self, bg=p["surface1"])
            cell.grid(row=1, column=i, sticky="ew", padx=(6, 4), pady=(0, 2))
            self.columnconfigure(i, weight=1)
            tk.Label(cell, text=label, bg=p["surface1"], fg=p["muted"], font=theme.font("SMALL")).pack(side="left")
            var = tk.DoubleVar(value=float(spec.default)); self.vars[key] = var
            res = 1.0 if "deg" in key else (0.5 if "db" in key else 0.05)
            tk.Scale(
                cell, from_=spec.min, to=spec.max, resolution=res, orient="horizontal",
                variable=var, showvalue=True, length=theme.scaled(74),
                bg=p["surface1"], troughcolor=p["surface2"], fg="#B266FF",
                highlightthickness=0, bd=0, sliderlength=theme.scaled(12),
                command=lambda _v, k=key: self._on_slider(k),
            ).pack(side="left", fill="x", expand=True, padx=2)
        self.sync()

    def _params(self): return self.tab.engine.spatial_scene.params

    def _on_mode_selected(self, _e=None):
        if self._syncing: return
        lbl = self.mode_var.get()
        key = next((k for k, v in self.AI_MODES if v == lbl), "off")
        self._params().set("ai_mode", key, strict=False)
        # Auto-start isolated AI worker when user selects 2-stem or 4-stem
        e = self.tab.engine
        if key in ("hybrid_2stem", "hybrid_4stem") and hasattr(e, "start_ai_worker"):
            ws = e.ai_worker_stats() if hasattr(e, "ai_worker_stats") else {}
            want_s = 4 if key == "hybrid_4stem" else 2
            if not ws.get("running") or ws.get("stems") != want_s:
                e.start_ai_worker(model_id="builtin_causal_4stem" if want_s == 4 else "builtin_causal_2stem", stems_hint=want_s, async_spawn=True)
        elif key in ("off", "conductor_0ms") and hasattr(e, "stop_ai_worker"):
            ws = e.ai_worker_stats() if hasattr(e, "ai_worker_stats") else {}
            if ws.get("running"):
                e.stop_ai_worker()
        self.update_status(); self.tab.mirror_ai_to_layout()

    def _on_slider(self, key):
        if self._syncing: return
        self._params().set(key, float(self.vars[key].get()), strict=False)
        self.update_status(); self.tab.mirror_ai_to_layout()

    def reset_all(self):
        ps = self._params()
        ps.set("ai_mode", "off", strict=False)
        for k, _ in self.AI_SLIDERS:
            ps.set(k, sp_reg.PARAM_BY_KEY[k].default, strict=False)
        e = self.tab.engine
        if hasattr(e, "stop_ai_worker") and getattr(getattr(e, "_ai_bridge", None), "is_running", False):
            e.stop_ai_worker()
        self.sync(); self.tab.mirror_ai_to_layout()

    def sync(self):
        self._syncing = True
        try:
            ps = self._params()
            mk = str(ps["ai_mode"]) if "ai_mode" in ps else "off"
            lbl = dict(self.AI_MODES).get(mk, self.AI_MODES[0][1])
            self.mode_var.set(lbl)
            for k, v in self.vars.items():
                if k in ps: v.set(float(ps[k]))
            self.update_status()
        finally:
            self._syncing = False

    def update_status(self):
        e = self.tab.engine; ps = self._params()
        mk = str(ps["ai_mode"]) if "ai_mode" in ps else "off"
        if mk == "off":
            self.info_lbl.configure(text="Layer 1 C99 math only (0 ms)", fg=theme.PALETTE["muted"])
            return
        cs = e.ai_conductor_stats() if hasattr(e, "ai_conductor_stats") else {}
        ws = e.ai_worker_stats() if hasattr(e, "ai_worker_stats") else {}
        if mk == "conductor_0ms":
            self.info_lbl.configure(
                text=f"0ms COND | Speech={cs.get('speech_prob',0)*100:.0f}% Sky={cs.get('sky_prob',0)*100:.0f}% Sub={cs.get('sub_impact_prob',0)*100:.0f}%",
                fg="#B266FF",
            )
        else:
            self.info_lbl.configure(
                text=f"AI[{ws.get('state','IDLE')}] {ws.get('infer_ms',0):.1f}ms | Voc={ws.get('vocal_peak',0):.2f} Mus={ws.get('music_peak',0):.2f} | Speech={cs.get('speech_prob',0)*100:.0f}%",
                fg="#B266FF",
            )


class Tab(BaseTab):
    title = "Mixer"

    def __init__(self, parent, app):
        super().__init__(parent, app)
        p = theme.PALETTE
        self.engine = app.engine
        self.strips = {}                    # track.id -> ChannelStrip
        self.columnconfigure(0, weight=1)
        self.rowconfigure(0, weight=1)

        self.scroll = ScrollableFrame(self, vertical=True, horizontal=True)
        self.scroll.grid(row=0, column=0, sticky="nsew", padx=(8, 4), pady=8)
        self.body = self.scroll.body
        self.empty_lbl = tk.Label(
            self.body, bg=p["bg"], fg="#555555", font=theme.font("UI"),
            text="No tracks yet - click '+ TRACK' or 'IMPORT' to add one.\n"
                 "Each track gets a channel strip here.")
        self.master_strip = MasterStrip(self, self)
        self.master_strip.grid(row=0, column=1, sticky="ns", padx=(4, 8), pady=8)
        self.levels_strip = QuadLevelsStrip(self, self)
        self.hex_levels_strip = HexLevelsStrip(self, self)
        self.hex612_levels_strip = Hex612LevelsStrip(self, self)
        self.upmix_strip = Upmix612Strip(self, self)
        self.ai_strip = HybridAIStrip(self, self)
        self._update_active_levels_strip()
        self._rebuild_tracks()
        theme.add_scale_listener(self._on_scale)

    # ---- UI scale (T016) -------------------------------------------------------------- #
    def _on_scale(self, scale):
        """Strip sizes (fader, meter, widths) are fixed at build time, so build every strip again.
        Nothing is lost: each strip re-reads gain, pan, arm / mute / solo and the FX toggles from
        the Track / engine in sync()."""
        try:
            for strip in list(self.strips.values()):
                strip.destroy()
            self.strips.clear()
            self.master_strip.destroy()
            self.master_strip = MasterStrip(self, self)
            self.master_strip.grid(row=0, column=1, sticky="ns", padx=(4, 8), pady=8)
            self.levels_strip.destroy()
            self.hex_levels_strip.destroy()
            self.hex612_levels_strip.destroy()
            self.upmix_strip.destroy()
            self.ai_strip.destroy()
            self.levels_strip = QuadLevelsStrip(self, self)
            self.hex_levels_strip = HexLevelsStrip(self, self)
            self.hex612_levels_strip = Hex612LevelsStrip(self, self)
            self.upmix_strip = Upmix612Strip(self, self)
            self.ai_strip = HybridAIStrip(self, self)
            self._update_active_levels_strip()
            self._rebuild_tracks()
            self.sync_states()
        except tk.TclError:
            pass

    def destroy(self):
        theme.remove_scale_listener(self._on_scale)
        super().destroy()

    # ---- track list -> strips --------------------------------------------------------- #
    def _rebuild_tracks(self):
        """Make the strip set equal to engine.tracks (add new, drop removed, keep order)."""
        tracks = list(self.engine.tracks)
        ids = {t.id for t in tracks}
        for tid in [i for i in self.strips if i not in ids]:
            self.strips.pop(tid).destroy()
        for t in tracks:
            if t.id not in self.strips:
                self.strips[t.id] = ChannelStrip(self.body, self, t)
        for strip in self.strips.values():
            strip.pack_forget()
        self.empty_lbl.pack_forget()
        for t in tracks:
            self.strips[t.id].pack(side="left", fill="y", padx=3, pady=0)
        if not tracks:
            self.empty_lbl.pack(padx=40, pady=60)

    def sync_states(self):
        for strip in self.strips.values():
            strip.sync()
        self.master_strip.sync()
        self.levels_strip.sync()
        self.hex_levels_strip.sync()
        self.hex612_levels_strip.sync()
        self._update_active_levels_strip()

    def _is_hex612_ui(self):
        sc = self.engine.spatial_scene; preset = str(getattr(sc, "layout_preset", "")).strip().lower()
        return (preset == "desk_hex_612" or ssets.HEX612_SET.matches_speakers(getattr(sc, "speakers", ())) or self.engine._stream_channels_out() >= 8)

    def _is_hex_ui(self):
        sc = self.engine.spatial_scene; preset = str(getattr(sc, "layout_preset", "")).strip().lower()
        return (preset == "desk_hex" or ssets.HEX_SET.matches_speakers(getattr(sc, "speakers", ())) or self.engine._stream_channels_out() >= 6)

    def _update_active_levels_strip(self):
        if self._is_hex612_ui():
            self.levels_strip.grid_remove(); self.hex_levels_strip.grid_remove()
            self.hex612_levels_strip.grid(row=1, column=0, columnspan=2, sticky="ew", padx=8, pady=(0, 4))
            self.upmix_strip.grid(row=2, column=0, columnspan=2, sticky="ew", padx=8, pady=(0, 4))
            self.ai_strip.grid(row=3, column=0, columnspan=2, sticky="ew", padx=8, pady=(0, 8))
        elif self._is_hex_ui():
            self.levels_strip.grid_remove(); self.hex612_levels_strip.grid_remove()
            self.hex_levels_strip.grid(row=1, column=0, columnspan=2, sticky="ew", padx=8, pady=(0, 4))
            self.upmix_strip.grid(row=2, column=0, columnspan=2, sticky="ew", padx=8, pady=(0, 4))
            self.ai_strip.grid(row=3, column=0, columnspan=2, sticky="ew", padx=8, pady=(0, 8))
        else:
            self.hex_levels_strip.grid_remove(); self.hex612_levels_strip.grid_remove(); self.upmix_strip.grid_remove(); self.ai_strip.grid_remove()
            self.levels_strip.grid(row=1, column=0, columnspan=2, sticky="ew", padx=8, pady=(0, 8))

    # ---- Quad / Hex levels: mirrored with the Layout tab ------------------------------ #
    def sync_levels(self):
        """Layout tab -> Mixer tab: re-read Quad and Hex sliders from the settings."""
        self.levels_strip.sync()
        self.hex_levels_strip.sync()
        self.hex612_levels_strip.sync()
        self.upmix_strip.sync()
        self.ai_strip.sync()
        self._update_active_levels_strip()

    def mirror_levels_to_layout(self):
        layout = getattr(self.app, "tab_widgets", {}).get("layout")
        sync = getattr(layout, "sync_levels", None)
        if sync is not None:
            sync()

    def sync_upmix(self):
        self.upmix_strip.sync()

    def mirror_upmix_to_layout(self):
        layout = getattr(self.app, "tab_widgets", {}).get("layout")
        sync = getattr(layout, "sync_upmix", None)
        if sync is not None:
            sync()

    def sync_ai(self):
        self.ai_strip.sync()

    def mirror_ai_to_layout(self):
        for tname in ("audio", "layout", "ai_live"):
            tb = getattr(self.app, "tab_widgets", {}).get(tname)
            sync = getattr(tb, "sync_ai", None)
            if sync is not None: sync()

    def sync_tracks_tab_strip(self, track):
        """Light update of the matching Tracks tab header (volume / pan sliders, readouts);
        a full refresh_track_ui_states() would also redraw every waveform on each slider step."""
        tracks_tab = getattr(self.app, "tracks_tab", None)
        strip = getattr(tracks_tab, "track_strips", {}).get(track.id) if tracks_tab else None
        if strip is not None:
            strip.sync_from_model()

    # ---- tab contract ----------------------------------------------------------------- #
    def on_show(self):
        self._rebuild_tracks()
        self.sync_states()
        self.on_tick()

    def on_tick(self):
        live = bool(getattr(self.engine, "is_active", False))
        for strip in self.strips.values():
            strip.update_meter(live)
        self.master_strip.update_meter(live)
        self.levels_strip.update_status()
        self.hex_levels_strip.update_status()
        self.hex612_levels_strip.update_status()
        self.hex612_levels_strip.update_meters(live)
        self.upmix_strip.update_status()
        self.ai_strip.update_status()
        self._update_active_levels_strip()
