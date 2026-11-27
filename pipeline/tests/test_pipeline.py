import json

import numpy as np
import pytest

from orbitwatch_pipeline.cli import load_aoi
from orbitwatch_pipeline.detect import Scene, Thresholds, detect_change
from orbitwatch_pipeline.fetch import scale_offset, to_reflectance
from orbitwatch_pipeline.indices import ndbi, ndvi, ndwi, normalized_difference
from orbitwatch_pipeline.masking import SCL_CLOUD_HIGH, SCL_VEGETATION, SCL_WATER, clear_mask

# Typical surface reflectances (red, green, nir, swir16)
VEG = (0.04, 0.08, 0.40, 0.20)
WATER = (0.05, 0.08, 0.03, 0.02)
CONCRETE = (0.20, 0.18, 0.22, 0.30)


def scene(cover, shape=(20, 20), clear=None, **kw):
    """Uniform scene; `cover` is a reflectance tuple or a per-pixel (H, W, 4) array."""
    arr = np.broadcast_to(np.asarray(cover, np.float32), shape + (4,)).copy()
    return Scene(
        red=arr[..., 0], green=arr[..., 1], nir=arr[..., 2], swir=arr[..., 3],
        clear=np.ones(shape, bool) if clear is None else clear, **kw,
    )


def test_normalized_difference_handles_zero_and_nan():
    out = normalized_difference(np.array([1.0, 0.0, np.nan]), np.array([1.0, 0.0, 1.0]))
    assert out[0] == 0
    assert np.isnan(out[1]) and np.isnan(out[2])


def test_indices_sign_conventions():
    r, g, n, s = VEG
    assert ndvi(n, r) > 0.7
    assert ndwi(g, n) < 0
    r, g, n, s = WATER
    assert ndwi(g, n) > 0
    r, g, n, s = CONCRETE
    assert ndbi(s, n) > 0


def test_clear_mask_drops_clouds():
    scl = np.array([SCL_VEGETATION, SCL_WATER, SCL_CLOUD_HIGH, 0])
    assert clear_mask(scl).tolist() == [True, True, False, False]


def test_no_change_reports_nothing_significant():
    aoi = np.ones((20, 20), bool)
    r = detect_change(scene(VEG), scene(VEG), aoi)
    assert r.enough_clear_data
    assert r.significant_changes == []


def test_flooded_field_detected_as_water_gain_and_veg_loss():
    after = np.broadcast_to(np.asarray(VEG, np.float32), (20, 20, 4)).copy()
    after[:10] = WATER  # top half flooded
    r = detect_change(scene(VEG), scene(after), np.ones((20, 20), bool))
    by = {c.name: c for c in r.changes}
    assert by["water_gain"].pixels == 200 and by["water_gain"].significant
    assert by["water_gain"].hectares == pytest.approx(8.0)  # 200 px * 400 m2
    assert by["vegetation_loss"].significant
    assert not by["builtup_gain"].significant


def test_new_construction_detected_as_builtup_gain():
    after = np.broadcast_to(np.asarray(VEG, np.float32), (20, 20, 4)).copy()
    after[:5, :5] = CONCRETE
    r = detect_change(scene(VEG), scene(after), np.ones((20, 20), bool))
    by = {c.name: c for c in r.changes}
    assert by["builtup_gain"].pixels == 25 and by["builtup_gain"].significant
    assert by["water_gain"].pixels == 0


def test_cloudy_after_scene_is_not_trusted():
    clear = np.zeros((20, 20), bool)
    clear[:4] = True  # only 20% clear
    r = detect_change(scene(VEG), scene(WATER, clear=clear), np.ones((20, 20), bool))
    assert not r.enough_clear_data
    assert r.significant_changes == []


def test_changes_outside_aoi_are_ignored():
    aoi = np.zeros((20, 20), bool)
    aoi[10:] = True
    after = np.broadcast_to(np.asarray(VEG, np.float32), (20, 20, 4)).copy()
    after[:10] = WATER  # flood only outside the AOI
    r = detect_change(scene(VEG), scene(after), aoi)
    assert r.aoi_pixels == 200
    assert {c.name: c.pixels for c in r.changes}["water_gain"] == 0


def test_small_change_below_threshold_not_significant():
    after = np.broadcast_to(np.asarray(VEG, np.float32), (100, 100, 4)).copy()
    after[:10, :10] = WATER  # 1% of AOI
    r = detect_change(scene(VEG, (100, 100)), scene(after, (100, 100)),np.ones((100, 100), bool), Thresholds())
    assert {c.name: c.significant for c in r.changes}["water_gain"] is False


def test_grid_mismatch_raises():
    with pytest.raises(ValueError):
        detect_change(scene(VEG, (10, 10)), scene(VEG, (20, 20)), np.ones((10, 10), bool))


def test_reflectance_offset_clamped_and_indices_bounded():
    # Baseline 04.00: DN 1000 == reflectance 0; DN < 1000 would be negative.
    dn_green = np.array([1010, 0, 3000], np.uint16)
    dn_nir = np.array([995, 500, 5000], np.uint16)
    g = to_reflectance(dn_green, 1e-4, -0.1, 0)
    n = to_reflectance(dn_nir, 1e-4, -0.1, 0)
    assert g[0] == pytest.approx(0.001, abs=1e-6) and n[0] == 0
    assert np.isnan(g[1])  # nodata
    w = ndwi(g, n)
    assert np.all(np.abs(w[np.isfinite(w)]) <= 1)


def test_offset_skipped_when_earth_search_already_applied_it():
    fields = {"raster:bands": [{"scale": 0.0001, "offset": -0.1, "nodata": 0}]}
    assert scale_offset({"earthsearch:boa_offset_applied": True}, fields) == (0.0001, 0.0, 0)
    assert scale_offset({"s2:processing_baseline": "04.00"}, fields) == (0.0001, -0.1, 0)
    assert scale_offset({}, {}) == (0.0001, 0.0, 0)


def test_load_aoi_accepts_feature(tmp_path):
    p = tmp_path / "a.geojson"
    p.write_text(json.dumps({
        "type": "Feature", "properties": {"name": "plot"},
        "geometry": {"type": "Polygon", "coordinates": [[[0, 0], [1, 0], [1, 1], [0, 0]]]},
    }))
    geom, name = load_aoi(p)
    assert name == "plot" and geom["type"] == "Polygon"
