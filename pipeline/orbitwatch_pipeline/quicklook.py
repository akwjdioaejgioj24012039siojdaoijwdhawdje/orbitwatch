"""Small PNG previews: true-colour before/after and a change overlay."""

from __future__ import annotations

from pathlib import Path

import numpy as np
from PIL import Image

from .detect import Scene

CHANGE_COLOURS = {
    "vegetation_loss": (255, 150, 0),
    "builtup_gain": (230, 30, 30),
    "water_gain": (0, 120, 255),  # drawn last so flooding is on top
}


def true_colour(scene: Scene, aoi_mask: np.ndarray, gain: float = 3.5) -> np.ndarray:
    blue = scene.blue if scene.blue is not None else scene.green
    rgb = np.dstack([scene.red, scene.green, blue])
    rgb = np.clip(np.nan_to_num(rgb * gain, nan=0.0), 0, 1) ** (1 / 1.2)
    img = (rgb * 255).astype(np.uint8)
    img[~aoi_mask] = (img[~aoi_mask] * 0.35).astype(np.uint8)  # dim outside the polygon
    return img


def change_overlay(base: np.ndarray, masks: dict[str, np.ndarray], alpha: float = 0.6) -> np.ndarray:
    out = base.astype(np.float32)
    for name, colour in CHANGE_COLOURS.items():
        m = masks.get(name)
        if m is not None and m.any():
            out[m] = out[m] * (1 - alpha) + np.array(colour, np.float32) * alpha
    return out.astype(np.uint8)


def save_png(img: np.ndarray, path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(img).save(path)
    return path
