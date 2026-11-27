"""Compare a before and after scene over the same pixel grid and classify change.

Phase 1 uses fixed thresholds. Phase 2 will replace them with thresholds tuned
against a seasonal baseline.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field

import numpy as np

from .indices import ndbi, ndvi, ndwi


@dataclass(frozen=True)
class Thresholds:
    # Water gain: was dry, is now water.
    ndwi_water: float = 0.0
    # Vegetation loss: was vegetated and NDVI dropped by at least this much.
    ndvi_vegetated: float = 0.4
    ndvi_drop: float = 0.25
    # Built-up gain: NDBI rose by this much and the pixel is not vegetation/water now.
    ndbi_rise: float = 0.15
    ndvi_bare: float = 0.2
    # A change class is "significant" when it covers this share of clear AOI pixels...
    min_fraction: float = 0.02
    # ...and at least this many pixels (guards tiny AOIs against noise).
    min_pixels: int = 25
    # Refuse to report if less than this share of the AOI is clear in both scenes.
    min_clear_fraction: float = 0.5


@dataclass
class Scene:
    """Reflectance bands (0..1 floats) on a shared grid, plus a usable-pixel mask."""

    red: np.ndarray
    green: np.ndarray
    nir: np.ndarray
    swir: np.ndarray
    clear: np.ndarray  # bool: cloud-free and inside the AOI
    blue: np.ndarray | None = None  # only needed for true-colour quicklooks
    id: str = ""
    date: str = ""
    pixel_area_m2: float = 400.0  # 20 m pixels

    def indices(self) -> dict[str, np.ndarray]:
        return {
            "ndvi": ndvi(self.nir, self.red),
            "ndwi": ndwi(self.green, self.nir),
            "ndbi": ndbi(self.swir, self.nir),
        }


@dataclass
class ChangeClass:
    name: str
    pixels: int
    hectares: float
    fraction: float
    significant: bool


@dataclass
class ChangeReport:
    before_id: str
    before_date: str
    after_id: str
    after_date: str
    aoi_pixels: int
    clear_pixels: int
    clear_fraction: float
    enough_clear_data: bool
    index_means: dict[str, dict[str, float | None]]
    changes: list[ChangeClass] = field(default_factory=list)

    @property
    def significant_changes(self) -> list[ChangeClass]:
        return [c for c in self.changes if c.significant]

    def to_dict(self) -> dict:
        d = asdict(self)
        d["significant_changes"] = [c.name for c in self.significant_changes]
        return d


def _mean(a: np.ndarray, mask: np.ndarray) -> float | None:
    vals = a[mask & np.isfinite(a)]
    return round(float(vals.mean()), 4) if vals.size else None


def change_masks(before: Scene, after: Scene, t: Thresholds = Thresholds()) -> dict[str, np.ndarray]:
    """Boolean per-pixel masks for each change class (only over jointly clear pixels)."""
    b, a = before.indices(), after.indices()
    valid = before.clear & after.clear
    for idx in (b, a):
        for arr in idx.values():
            valid &= np.isfinite(arr)

    water_after = a["ndwi"] >= t.ndwi_water
    water_gain = valid & (b["ndwi"] < t.ndwi_water) & water_after
    veg_loss = valid & (b["ndvi"] >= t.ndvi_vegetated) & (a["ndvi"] - b["ndvi"] <= -t.ndvi_drop)
    builtup_gain = (
        valid
        & (a["ndbi"] - b["ndbi"] >= t.ndbi_rise)
        & (a["ndvi"] < t.ndvi_bare)
        & ~water_after
    )
    return {
        "water_gain": water_gain,
        "vegetation_loss": veg_loss,
        "builtup_gain": builtup_gain,
        "_valid": valid,
    }


def detect_change(
    before: Scene,
    after: Scene,
    aoi_mask: np.ndarray,
    t: Thresholds = Thresholds(),
) -> ChangeReport:
    """Classify change between two scenes. `aoi_mask` is True inside the polygon."""
    if before.red.shape != after.red.shape:
        raise ValueError(f"grid mismatch: {before.red.shape} vs {after.red.shape}")

    masks = change_masks(before, after, t)
    valid = masks.pop("_valid") & aoi_mask
    aoi_pixels = int(aoi_mask.sum())
    clear_pixels = int(valid.sum())
    clear_fraction = clear_pixels / aoi_pixels if aoi_pixels else 0.0
    enough = clear_fraction >= t.min_clear_fraction

    bi, ai = before.indices(), after.indices()
    index_means = {
        name: {"before": _mean(bi[name], valid), "after": _mean(ai[name], valid)}
        for name in ("ndvi", "ndwi", "ndbi")
    }

    changes = []
    for name, m in masks.items():
        n = int((m & aoi_mask).sum())
        frac = n / clear_pixels if clear_pixels else 0.0
        changes.append(
            ChangeClass(
                name=name,
                pixels=n,
                hectares=round(n * before.pixel_area_m2 / 10_000, 2),
                fraction=round(frac, 4),
                significant=enough and frac >= t.min_fraction and n >= t.min_pixels,
            )
        )

    return ChangeReport(
        before_id=before.id,
        before_date=before.date,
        after_id=after.id,
        after_date=after.date,
        aoi_pixels=aoi_pixels,
        clear_pixels=clear_pixels,
        clear_fraction=round(clear_fraction, 4),
        enough_clear_data=enough,
        index_means=index_means,
        changes=changes,
    )
