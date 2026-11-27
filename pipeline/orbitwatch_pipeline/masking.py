"""Cloud / bad-pixel masking using the Sentinel-2 L2A Scene Classification Layer."""

from __future__ import annotations

import numpy as np

# SCL classes (Sentinel-2 L2A product spec)
SCL_NO_DATA = 0
SCL_SATURATED = 1
SCL_DARK_AREA = 2
SCL_CLOUD_SHADOW = 3
SCL_VEGETATION = 4
SCL_NOT_VEGETATED = 5
SCL_WATER = 6
SCL_UNCLASSIFIED = 7
SCL_CLOUD_MEDIUM = 8
SCL_CLOUD_HIGH = 9
SCL_THIN_CIRRUS = 10
SCL_SNOW = 11

INVALID_SCL = (
    SCL_NO_DATA,
    SCL_SATURATED,
    SCL_CLOUD_SHADOW,
    SCL_CLOUD_MEDIUM,
    SCL_CLOUD_HIGH,
    SCL_THIN_CIRRUS,
)


def clear_mask(scl: np.ndarray) -> np.ndarray:
    """True where the pixel is usable (not cloud, shadow, cirrus, saturated or nodata)."""
    return ~np.isin(scl, INVALID_SCL)
