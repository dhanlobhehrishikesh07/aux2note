"""
output_router.py  (Desk Quad Phase C)

The ONE place where logical speakers are mapped to output columns.

Everything that plays on the 4-channel stream (the looper mix, the F12 test signal, the
speaker tests, later the live quad renderer and the probe tool) writes LOGICAL columns

    0 FL   1 FR   2 RL   3 RR        (RL = the rear speaker on your left, seen from your seat)

and the router then applies the Casio orientation (plan section 12):

    back_panel_to_listener -> (0, 1, 2, 3)     nothing to do
    keys_to_listener       -> (0, 1, 3, 2)     columns 2 and 3 are swapped

Rule: logical speaker i goes to output column  cmap[i]  with  cmap = casio_column_map(orientation).
For the two orientations this is its own inverse, so "swap twice" is the identity.

Audio-thread rules: `route` allocates nothing (the scratch is made in __init__ and only grows
if a block is larger than any seen before, exactly like the engine's own scratch buffers), takes
no lock, and reads the orientation as one plain string per block, so changing the setting while
audio plays takes effect on the next block.  An unknown value is treated as "no swap" (the
registry only accepts the two valid values; the audio thread never raises).

No sounddevice, no Tk: testable offline.
"""

from typing import Dict, Optional, Tuple

import numpy as np

from desk_quad import casio_column_map, ORIENT_BACK, ORIENT_KEYS

LOGICAL_NAMES = ("FL", "FR", "RL", "RR")
IDENTITY = (0, 1, 2, 3)
DEFAULT_MAX_FRAMES = 8192


class OutputRouter:
    """Maps logical columns 0..3 to output columns for the chosen Casio orientation."""

    def __init__(self, max_frames: int = DEFAULT_MAX_FRAMES):
        self._scratch = np.zeros((int(max_frames), 4), dtype=np.float32)
        # Only maps that differ from the identity are stored; a missing key means "leave as is".
        self._maps: Dict[str, Tuple[int, int, int, int]] = {}
        for orient in (ORIENT_BACK, ORIENT_KEYS):
            cmap = casio_column_map(orient)
            if cmap != IDENTITY:
                self._maps[orient] = cmap

    @staticmethod
    def column_map(orientation: Optional[str]) -> Tuple[int, int, int, int]:
        """Output column of each logical speaker; unknown or None -> identity."""
        try:
            return casio_column_map(orientation)
        except ValueError:
            return IDENTITY

    def route(self, outdata: np.ndarray, frames: int, orientation: Optional[str]) -> bool:
        """Permute columns 0..3 of `outdata` in place. Returns True if anything was moved.

        Streams with fewer than 4 columns are left alone (a 2-channel stream has no rear)."""
        if outdata.shape[1] < 4:
            return False
        cmap = self._maps.get(orientation)
        if cmap is None:
            return False
        s = self._scratch
        if s.shape[0] < frames:                       # a block larger than any before
            s = self._scratch = np.zeros((frames, 4), dtype=np.float32)
        s[:frames] = outdata[:frames, :4]             # copy into preallocated scratch
        for logical in range(4):
            outdata[:frames, cmap[logical]] = s[:frames, logical]
        return True
