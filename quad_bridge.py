import threading
import tkinter as tk
from tkinter import ttk, messagebox
from ctypes import cast, POINTER
import numpy as np
import pyaudiowpatch as pyaudio
from comtypes import CLSCTX_ALL
from pycaw.pycaw import AudioUtilities, IAudioEndpointVolume


class QuadBridgeApp:
    def __init__(self, root):
        self.root = root
        self.root.title("4-Speaker Mixer (Altec 31W + CTK-2500 4W)")
        self.root.geometry("450x390")
        self.root.resizable(False, False)
        self.root.configure(bg="#181818")

        self.running = False
        self.thread = None
        self.endpoint_vol = self._init_endpoint_volume()

        self.auto_match = tk.BooleanVar(value=True)
        self.swap_lr = tk.BooleanVar(value=True)
        self.ctk_gain = 1.0
        self._updating_sliders = False

        # Styling
        style = ttk.Style()
        style.theme_use("clam")
        style.configure("TLabel", background="#181818", foreground="#f0f0f0", font=("Segoe UI", 10))
        style.configure("Title.TLabel", background="#181818", foreground="#4ade80", font=("Segoe UI", 12, "bold"))
        style.configure("Sub.TLabel", background="#181818", foreground="#9ca3af", font=("Segoe UI", 9))
        style.configure("TCheckbutton", background="#181818", foreground="#f0f0f0", font=("Segoe UI", 10))

        ttk.Label(root, text="Altec (31W) + CTK-2500 (4W) Control", style="Title.TLabel").pack(pady=(12, 2))
        self.status_lbl = ttk.Label(root, text="Status: Stopped (Click START to bridge audio)", style="Sub.TLabel")
        self.status_lbl.pack(pady=(0, 10))

        # --- MASTER SLIDER (Default Auto-Matched) ---
        master_frame = tk.Frame(root, bg="#222222", bd=1, relief="solid")
        master_frame.pack(fill="x", padx=20, pady=(0, 10))

        self.master_lbl = tk.Label(
            master_frame, text="MASTER VOLUME (Auto-Matched): 70%",
            bg="#222222", fg="#4ade80", font=("Segoe UI", 10, "bold")
        )
        self.master_lbl.pack(anchor="w", padx=10, pady=(8, 0))

        self.master_slider = tk.Scale(
            master_frame, from_=0, to=100, orient="horizontal",
            bg="#222222", fg="#f0f0f0", troughcolor="#333333",
            highlightthickness=0, command=self._on_master
        )
        self.master_slider.pack(fill="x", padx=10, pady=(2, 6))

        ttk.Checkbutton(
            master_frame,
            text="Auto-Match by Speaker Size & Watts (Single Slider)",
            variable=self.auto_match,
            command=self._on_mode_toggle,
        ).pack(anchor="w", padx=10, pady=(0, 8))

        # --- INDIVIDUAL SLIDERS ---
        ind_frame = tk.Frame(root, bg="#181818")
        ind_frame.pack(fill="x", padx=20)

        self.altec_lbl = ttk.Label(ind_frame, text="Altec VS4121 (Front 31W): 70%")
        self.altec_lbl.pack(anchor="w")
        self.altec_slider = tk.Scale(
            ind_frame, from_=0, to=100, orient="horizontal",
            bg="#181818", fg="#f0f0f0", troughcolor="#333333",
            highlightthickness=0, command=self._on_altec
        )
        self.altec_slider.pack(fill="x", pady=(0, 8))

        self.ctk_lbl = ttk.Label(ind_frame, text="Casio CTK-2500 (Rear 4W): 85%")
        self.ctk_lbl.pack(anchor="w")
        self.ctk_slider = tk.Scale(
            ind_frame, from_=0, to=150, orient="horizontal",
            bg="#181818", fg="#f0f0f0", troughcolor="#333333",
            highlightthickness=0, command=self._on_ctk
        )
        self.ctk_slider.pack(fill="x", pady=(0, 8))

        # Swap Rear L/R checkbox
        ttk.Checkbutton(
            root, text="Swap Rear L/R (CTK keys facing you)", variable=self.swap_lr
        ).pack(pady=(2, 10))

        # Start / Stop button
        self.btn = tk.Button(
            root, text="START BRIDGE", command=self.toggle,
            bg="#16a34a", fg="white", font=("Segoe UI", 11, "bold"),
            relief="flat", width=22, height=2, cursor="hand2"
        )
        self.btn.pack()

        # Initialize default at 70% Master
        self.master_slider.set(70)
        self._on_master(70)
        self._on_mode_toggle()
        self.root.protocol("WM_DELETE_WINDOW", self.on_close)

    def _init_endpoint_volume(self):
        try:
            devices = AudioUtilities.GetSpeakers()
            interface = devices.Activate(IAudioEndpointVolume._iid_, CLSCTX_ALL, None)
            return cast(interface, POINTER(IAudioEndpointVolume))
        except Exception:
            return None

    def _set_altec_hw_volume(self, pct):
        """Sets Windows Front L/R (channels 0 & 1) without lowering Rear L/R."""
        if self.endpoint_vol is None:
            return
        try:
            scalar = max(0.0, min(1.0, pct / 100.0))
            ch_count = self.endpoint_vol.GetChannelCount()
            if ch_count >= 2:
                self.endpoint_vol.SetChannelVolumeLevelScalar(0, scalar, None)
                self.endpoint_vol.SetChannelVolumeLevelScalar(1, scalar, None)
            if ch_count >= 4:
                # Keep Rear hardware channels at 100% so our digital slider controls CTK cleanly
                self.endpoint_vol.SetChannelVolumeLevelScalar(2, 1.0, None)
                self.endpoint_vol.SetChannelVolumeLevelScalar(3, 1.0, None)
        except Exception:
            pass

    def _on_mode_toggle(self):
        state = "disabled" if self.auto_match.get() else "normal"
        fg = "#6b7280" if self.auto_match.get() else "#f0f0f0"
        self.altec_slider.config(state=state, fg=fg)
        self.ctk_slider.config(state=state, fg=fg)
        if self.auto_match.get():
            self._on_master(self.master_slider.get())

    def _on_master(self, val):
        m = int(float(val))
        self.master_lbl.config(text=f"MASTER VOLUME (Auto-Matched): {m}%")
        if not self.auto_match.get():
            return

        # Wattage & size balance curve:
        # Altec (31W): linear 0..100%
        # CTK (4W): boosted slightly at low/mid levels to match Altec,
        #           softly capped at 115% at max to prevent 2W speaker distortion
        altec_pct = m
        ctk_pct = int(min(115, (m ** 0.88) * 2.0)) if m > 0 else 0

        self._updating_sliders = True
        self.altec_slider.config(state="normal")
        self.ctk_slider.config(state="normal")
        self.altec_slider.set(altec_pct)
        self.ctk_slider.set(ctk_pct)
        self.altec_slider.config(state="disabled")
        self.ctk_slider.config(state="disabled")
        self._updating_sliders = False

        self.altec_lbl.config(text=f"Altec VS4121 (Front 31W): {altec_pct}%")
        self.ctk_lbl.config(text=f"Casio CTK-2500 (Rear 4W): {ctk_pct}%")
        self._set_altec_hw_volume(altec_pct)
        self.ctk_gain = ctk_pct / 100.0

    def _on_altec(self, val):
        if self._updating_sliders:
            return
        pct = int(float(val))
        self.altec_lbl.config(text=f"Altec VS4121 (Front 31W): {pct}%")
        self._set_altec_hw_volume(pct)

    def _on_ctk(self, val):
        if self._updating_sliders:
            return
        pct = int(float(val))
        self.ctk_lbl.config(text=f"Casio CTK-2500 (Rear 4W): {pct}%")
        self.ctk_gain = pct / 100.0

    def toggle(self):
        if self.running:
            self.stop()
        else:
            self.start()

    def start(self):
        self.running = True
        self.btn.config(text="STOP BRIDGE", bg="#dc2626")
        self.status_lbl.config(text="Status: Starting WASAPI loopback...")
        self.thread = threading.Thread(target=self._audio_loop, daemon=True)
        self.thread.start()

    def stop(self):
        self.running = False
        self.btn.config(text="START BRIDGE", bg="#16a34a")
        self.status_lbl.config(text="Status: Stopped")

    def _audio_loop(self):
        p = pyaudio.PyAudio()
        in_stream = None
        out_stream = None
        try:
            wasapi_info = p.get_host_api_info_by_type(pyaudio.paWASAPI)
            default_speakers = p.get_device_info_by_index(wasapi_info["defaultOutputDevice"])
            loopback_dev = p.get_wasapi_loopback_analogue_by_dict(default_speakers)

            out_ch = int(default_speakers["maxOutputChannels"])
            in_ch = int(loopback_dev["maxInputChannels"])
            rate = int(default_speakers["defaultSampleRate"])
            chunk = 512

            if out_ch < 4:
                self.root.after(
                    0,
                    lambda: messagebox.showerror(
                        "Not in 4-Channel Mode",
                        f"Default speakers only report {out_ch} channels.\n"
                        "Set Speakers to Quadraphonic in Realtek Audio Console first.",
                    ),
                )
                self.root.after(0, self.stop)
                return

            in_stream = p.open(
                format=pyaudio.paFloat32,
                channels=in_ch,
                rate=rate,
                input=True,
                input_device_index=loopback_dev["index"],
                frames_per_buffer=chunk,
            )

            out_stream = p.open(
                format=pyaudio.paFloat32,
                channels=out_ch,
                rate=rate,
                output=True,
                output_device_index=default_speakers["index"],
                frames_per_buffer=chunk,
            )

            self.root.after(
                0,
                lambda: self.status_lbl.config(
                    text=f"LIVE: {default_speakers['name'][:26]} ({out_ch}ch @ {rate}Hz)"
                ),
            )

            while self.running:
                raw = in_stream.read(chunk, exception_on_overflow=False)
                data = np.frombuffer(raw, dtype=np.float32).reshape(-1, in_ch)

                fl = data[:, 0]
                fr = data[:, 1] if in_ch > 1 else fl

                g = self.ctk_gain
                out = np.zeros((data.shape[0], out_ch), dtype=np.float32)

                # Soft limiter (tanh) protects the 2W CTK-2500 speakers from harsh clipping
                if self.swap_lr.get():
                    out[:, 2] = np.tanh(fr * g) * 0.95
                    out[:, 3] = np.tanh(fl * g) * 0.95
                else:
                    out[:, 2] = np.tanh(fl * g) * 0.95
                    out[:, 3] = np.tanh(fr * g) * 0.95

                out_stream.write(out.tobytes())

        except Exception as e:
            err = str(e)
            self.root.after(0, lambda: messagebox.showerror("Audio Error", err))
            self.root.after(0, self.stop)
        finally:
            if in_stream is not None:
                in_stream.stop_stream()
                in_stream.close()
            if out_stream is not None:
                out_stream.stop_stream()
                out_stream.close()
            p.terminate()

    def on_close(self):
        self.running = False
        self.root.destroy()


if __name__ == "__main__":
    root = tk.Tk()
    app = QuadBridgeApp(root)
    root.mainloop()