"""Spectral indices computed from surface reflectance (0..1 floats).

All functions return float32 arrays with NaN where the index is undefined
(either input NaN, or the denominator is zero).
"""

from __future__ import annotations

import numpy as np


def normalized_difference(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """(a - b) / (a + b), NaN where a + b == 0 or either input is NaN."""
    a = np.asarray(a, dtype=np.float32)
    b = np.asarray(b, dtype=np.float32)
    denom = a + b
    out = np.full(np.broadcast(a, b).shape, np.nan, dtype=np.float32)
    ok = np.isfinite(denom) & (denom != 0)
    np.divide(a - b, denom, out=out, where=ok)
    return out


def ndvi(nir: np.ndarray, red: np.ndarray) -> np.ndarray:
    """Vegetation: high (> ~0.4) for healthy vegetation."""
    return normalized_difference(nir, red)


def ndwi(green: np.ndarray, nir: np.ndarray) -> np.ndarray:
    """McFeeters NDWI: positive over open water."""
    return normalized_difference(green, nir)


def ndbi(swir: np.ndarray, nir: np.ndarray) -> np.ndarray:
    """Built-up: SWIR reflects more than NIR over roofs, roads, bare soil."""
    return normalized_difference(swir, nir)
