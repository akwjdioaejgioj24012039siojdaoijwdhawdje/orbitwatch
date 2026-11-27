# Phase 1: pipeline proof — 2022 Sindh flood

**Goal:** compute NDVI / NDWI / NDBI for one hard-coded polygon and detect a known past change.
**Result:** ✅ the flood is detected clearly, with no false alarms in the other change classes.

## Test case

- **Place:** ~15 × 13 km of farmland around Johi, Dadu district, Sindh, Pakistan, just west of Manchar Lake ([`pipeline/examples/johi_flood_2022.geojson`](../pipeline/examples/johi_flood_2022.geojson)).
- **Event:** the 2022 monsoon floods. The area stayed under water for weeks, and Johi town was protected by a ring embankment.
- **Before:** `S2A_42RUQ_20220513_0_L2A` (13 May 2022, pre-monsoon)
- **After:** `S2B_42RUQ_20220928_0_L2A` (28 Sep 2022)
- Both scenes were 100% cloud-free over the polygon and on the same tile (MGRS 42RUQ), giving 496,274 pixels at 20 m.

## Output

| Change class | Area | Share of AOI | Flagged |
|---|---:|---:|:---:|
| Water gain | 9,625 ha | 48.5% | **yes** |
| Vegetation loss | 13 ha | 0.1% | no |
| Built-up gain | 21 ha | 0.1% | no |

Mean index inside the polygon: NDWI −0.19 → **+0.07**, NDVI 0.10 → −0.07, NDBI 0.06 → −0.26.

| Before (13 May) | After (28 Sep) | Detected new water (blue) |
|---|---|---|
| ![before](img/johi_2022_before.jpg) | ![after](img/johi_2022_after.jpg) | ![changes](img/johi_2022_changes.jpg) |

The water mask follows the visible flood edge, and Johi town (top centre) correctly stays dry behind its embankment.

## What went wrong on the way (and was fixed)

1. **Double-applied reflectance offset.** The first run reported mean NDVI of 1,312, which is impossible because NDVI lies in −1..1. Earth Search COGs already have the baseline-04.00 offset removed, but their metadata still advertises `offset: -0.1`. Applying it again pushed water reflectance negative. That produced a spurious 4–5% "built-up gain" and hid ~40% of the flooded pixels. Fixed in `fetch.scale_offset`, with a regression test.

## Known limitations → Phase 2

- **Shallow / muddy water is under-detected.** Some turbid flood edges (brown areas at lower right) stay below the NDWI 0 threshold. MNDWI (green vs SWIR) usually handles turbid water better.
- **Vegetation loss is invisible against a dry-season baseline.** May is pre-sowing, so there was little vegetation to lose. Phase 2's seasonal baseline (same month in previous years) is what makes vegetation loss meaningful.
- **Fixed thresholds.** All values are in `detect.Thresholds` and have only been checked on this one event.
- **Single tile.** A polygon that straddles two Sentinel-2 tiles is rejected. That's fine for farm-sized areas.
- **Data source.** Earth Search / AWS was used because it needs no account. Google Earth Engine (named in the main README) can be added later behind the same `find_best_scene` / `read_scene` interface.
