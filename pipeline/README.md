# pipeline

Python satellite fetch + change detection. **Phase 1 (pipeline proof) works:** give it one polygon and two date windows, and it finds the clearest Sentinel-2 scene in each window, computes NDVI / NDWI / NDBI inside the polygon and reports what changed.

## Setup

```bash
cd pipeline
python -m venv .venv
# Windows: .venv\Scripts\activate    macOS/Linux: source .venv/bin/activate
pip install -e ".[dev]"
```

No accounts or API keys are needed. Imagery comes from the public Sentinel-2 L2A Cloud-Optimized GeoTIFFs on AWS, found through the [Earth Search](https://earth-search.aws.element84.com/v1) STAC API. Only the pixels inside the polygon are downloaded.

## Run

```bash
python -m orbitwatch_pipeline --aoi examples/johi_flood_2022.geojson \
    --before 2022-05-01/2022-06-15 --after 2022-09-01/2022-09-30 --out out/johi
```

Writes `out/johi/report.json` (the input for the future alert + LLM summary steps) and `before.png`, `after.png`, `changes.png` (blue = new water, orange = vegetation loss, red = new built-up).

```bash
pytest   # unit tests, synthetic data, no network
```

## How it works

| Module | Does |
|---|---|
| `fetch.py` | STAC search; keeps scenes that fully cover the AOI; reads the SCL cloud mask for the least cloudy candidates and picks the one with the most clear pixels *inside the polygon*. The after scene is forced onto the same MGRS tile so both share one 20 m pixel grid. |
| `masking.py` | Drops cloud, cirrus, shadow, saturated and nodata pixels via the Scene Classification Layer. |
| `indices.py` | NDVI (vegetation), NDWI (water, McFeeters), NDBI (built-up). |
| `detect.py` | Per-pixel change classes with fixed Phase 1 thresholds; a class is *significant* at ≥ 2% of clear AOI pixels. Refuses to report if < 50% of the AOI is clear in both scenes. |
| `quicklook.py` | True-colour PNGs and the change overlay. |

**Gotcha worth knowing:** Sentinel-2 processing baseline 04.00+ shifts DNs by +1000 (offset −0.1). Earth Search has already removed that shift from its COGs (`earthsearch:boa_offset_applied: true`) but still lists the −0.1 offset in the asset metadata. Applying it again makes water reflectance negative and breaks every index, so `fetch.scale_offset` skips it for those items.

Results of the first real test: [docs/phase1-pipeline-proof.md](../docs/phase1-pipeline-proof.md).
