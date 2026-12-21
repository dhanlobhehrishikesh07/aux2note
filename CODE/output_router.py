"""
output_router.py  (Desk Quad Phase C -> Desk Hex Phase H2)

The ONE place where logical speakers are mapped to physical output columns.
Logical order:
    Quad (4 ch): 0 FL, 1 FR, 2 RL, 3 RR
    Hex  (6 ch): 0 FL, 1 FR, 2 SL, 3 SR, 4 RL, 5 RR

Rule: logical speaker i goes to physical output column `cmap[i]`.
Audio-thread safe: zero allocation in steady state, no locks, never raises.
"""

from typing import Dict, Optional, Sequence, Tuple, Union

import numpy as np

from desk_quad import casio_column_map, ORIENT_BACK, ORIENT_KEYS
from speaker_sets import identity_map, parse_column_map

LOGICAL_NAMES = ("FL", "FR", "RL", "RR")
IDENTITY = (0, 1, 2, 3)
DEFAULT_MAX_FRAMES = 8192
DEFAULT_MAX_CHANNELS = 8

MapSpec = Union[None, str, Sequence[int]]


class OutputRouter:
    """Maps logical columns 0..N-1 to physical output columns in place."""

    def __init__(self, max_frames: int = DEFAULT_MAX_FRAMES, max_channels: int = DEFAULT_MAX_CHANNELS):
        self._scratch = np.zeros((int(max_frames), int(max_channels)), dtype=np.float32)
        self._cache: Dict[Tuple[object, int], Optional[Tuple[int, ...]]] = {}
        for orient in (ORIENT_BACK, ORIENT_KEYS):
            cmap = casio_column_map(orient)
            self._cache[(orient, 4)] = None if cmap == IDENTITY else cmap
        self._cache[("0,1,2,3,4,5", 6)] = None
        self._cache[((0, 1, 2, 3, 4, 5), 6)] = None

    @staticmethod
    def column_map(mapping: MapSpec, n_channels: Optional[int] = None) -> Tuple[int, ...]:
        """Resolve `mapping` to an N-tuple of output column indices (invalid -> identity)."""
        if mapping is None:
            return identity_map(4 if n_channels is None else int(n_channels))
        if isinstance(mapping, str):
            s = mapping.strip()
            if s in (ORIENT_BACK, ORIENT_KEYS):
                if n_channels is None or int(n_channels) == 4:
                    return casio_column_map(s)
            if n_channels is None:
                parts = [p for p in s.replace(" ", ",").split(",") if p.strip()]
                n = len(parts) if len(parts) >= 2 else 4
            else:
                n = int(n_channels)
            try:
                return parse_column_map(s, n)
            except ValueError:
                return identity_map(n)
        if isinstance(mapping, (tuple, list)):
            n = len(mapping) if n_channels is None else int(n_channels)
            try:
                return parse_column_map(mapping, n)
            except ValueError:
                return identity_map(n)
        return identity_map(4 if n_channels is None else int(n_channels))

    def _resolve(self, mapping: MapSpec, n_channels: int) -> Optional[Tuple[int, ...]]:
        if mapping is None:
            return None
        key_val = tuple(mapping) if isinstance(mapping, list) else mapping
        cache_key = (key_val, n_channels)
        if cache_key in self._cache:
            return self._cache[cache_key]
        cmap = self.column_map(mapping, n_channels=n_channels)
        ident = identity_map(n_channels)
        res = None if cmap == ident else cmap
        if len(self._cache) < 256:
            self._cache[cache_key] = res
        return res

    def _infer_n(self, mapping: MapSpec, n_channels: Optional[int]) -> int:
        if n_channels is not None:
            return int(n_channels)
        if mapping is None:
            return 4
        if isinstance(mapping, str):
            if mapping in (ORIENT_BACK, ORIENT_KEYS):
                return 4
            parts = [p for p in mapping.strip().replace(" ", ",").split(",") if p.strip()]
            return len(parts) if len(parts) >= 2 else 4
        if isinstance(mapping, (tuple, list)):
            return len(mapping) if len(mapping) >= 2 else 4
        return 4

    def route(
        self,
        outdata: np.ndarray,
        frames: int,
        mapping: MapSpec,
        n_channels: Optional[int] = None,
        clear_unused: bool = False,
    ) -> bool:
        """Permute logical columns 0..n-1 of `outdata` in place. Returns True if anything moved."""
        n = self._infer_n(mapping, n_channels)
        if n < 2 or outdata.shape[1] < n:
            return False
        cmap = self._resolve(mapping, n)
        moved = False
        if cmap is not None:
            s = self._scratch
            if s.shape[0] < frames or s.shape[1] < n:
                s = self._scratch = np.zeros((max(frames, s.shape[0]), max(n, s.shape[1])), dtype=np.float32)
            s[:frames, :n] = outdata[:frames, :n]
            for logical in range(n):
                outdata[:frames, cmap[logical]] = s[:frames, logical]
            moved = True
        if clear_unused and outdata.shape[1] > n:
            outdata[:frames, n:] = 0.0
        return moved
