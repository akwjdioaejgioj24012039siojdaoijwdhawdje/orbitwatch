"""Command line: detect change inside one polygon between two date windows.

    python -m orbitwatch_pipeline --aoi examples/johi_flood_2022.geojson \
        --before 2022-05-01/2022-06-15 --after 2022-09-01/2022-09-30 --out out/johi
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .detect import Thresholds, change_masks, detect_change
from .fetch import find_best_scene, read_scene, tile_id
from .quicklook import change_overlay, save_png, true_colour


def load_aoi(path: Path) -> tuple[dict, str]:
    """Return (polygon geometry in EPSG:4326, name) from a GeoJSON file."""
    data = json.loads(path.read_text(encoding="utf-8"))
    name = path.stem
    if data.get("type") == "FeatureCollection":
        data = data["features"][0]
    if data.get("type") == "Feature":
        name = (data.get("properties") or {}).get("name", name)
        data = data["geometry"]
    if data.get("type") not in ("Polygon", "MultiPolygon"):
        raise ValueError(f"AOI must be a Polygon or MultiPolygon, got {data.get('type')}")
    return data, name


def run(aoi_path: Path, before: str, after: str, out_dir: Path, max_cloud: float, candidates: int) -> dict:
    aoi, name = load_aoi(aoi_path)
    print(f"AOI: {name}")

    print("Before:")
    b_item, grid, _ = find_best_scene(aoi, before, max_cloud=max_cloud, candidates=candidates)
    tile = tile_id(b_item)
    print("After (same tile, same pixel grid):")
    a_item, _, _ = find_best_scene(aoi, after, grid=grid, tile=tile, max_cloud=max_cloud, candidates=candidates)

    print(f"Reading bands ({grid.shape[1]}x{grid.shape[0]} px at 20 m)...")
    b_scene, a_scene = read_scene(b_item, grid), read_scene(a_item, grid)

    t = Thresholds()
    report = detect_change(b_scene, a_scene, grid.aoi_mask, t)
    masks = change_masks(b_scene, a_scene, t)
    masks = {k: v & grid.aoi_mask for k, v in masks.items() if not k.startswith("_")}

    out_dir.mkdir(parents=True, exist_ok=True)
    before_img = true_colour(b_scene, grid.aoi_mask)
    after_img = true_colour(a_scene, grid.aoi_mask)
    images = {
        "before": save_png(before_img, out_dir / "before.png").name,
        "after": save_png(after_img, out_dir / "after.png").name,
        "changes": save_png(change_overlay(after_img, masks), out_dir / "changes.png").name,
    }

    result = {
        "aoi": name,
        "tile": tile,
        "before_window": before,
        "after_window": after,
        **report.to_dict(),
        "thresholds": t.__dict__,
        "images": images,
    }
    (out_dir / "report.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    return result


def print_summary(r: dict) -> None:
    print()
    print(f"{r['before_id']} ({r['before_date']})  ->  {r['after_id']} ({r['after_date']})")
    print(f"Clear in both scenes: {r['clear_fraction']:.0%} of AOI")
    for k, v in r["index_means"].items():
        print(f"  mean {k.upper()}: {v['before']} -> {v['after']}")
    for c in r["changes"]:
        flag = "SIGNIFICANT" if c["significant"] else "-"
        print(f"  {c['name']:<16} {c['hectares']:>10.1f} ha  {c['fraction']:>6.1%}  {flag}")
    if not r["enough_clear_data"]:
        print("Not enough clear imagery to trust this comparison.")


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="orbitwatch-detect", description=__doc__.splitlines()[0])
    p.add_argument("--aoi", required=True, type=Path, help="GeoJSON polygon (EPSG:4326)")
    p.add_argument("--before", required=True, help="date window, e.g. 2022-05-01/2022-06-15")
    p.add_argument("--after", required=True, help="date window, e.g. 2022-09-01/2022-09-30")
    p.add_argument("--out", type=Path, default=Path("out"))
    p.add_argument("--max-cloud", type=float, default=60.0, help="max tile cloud %% to consider")
    p.add_argument("--candidates", type=int, default=5, help="scenes to test per window")
    args = p.parse_args(argv)
    try:
        result = run(args.aoi, args.before, args.after, args.out, args.max_cloud, args.candidates)
    except LookupError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    print_summary(result)
    print(f"\nWrote {args.out / 'report.json'} and PNGs")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
