"""Find and read Sentinel-2 L2A scenes for a polygon.

Data source: Copernicus Sentinel-2 L2A Cloud-Optimized GeoTIFFs on AWS, indexed by
Element 84's Earth Search STAC API. No account or API key is needed, which keeps
Phase 1 runnable by anyone. Google Earth Engine / Copernicus Data Space can be
added later behind the same `find_best_scene` / `read_scene` interface.

Everything is read on the 20 m grid of the SCL band (SWIR is 20 m natively);
10 m bands are averaged down to it.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np
import rasterio
from rasterio.enums import Resampling
from rasterio.features import geometry_mask
from rasterio.warp import transform_geom
from rasterio.windows import Window
from rasterio.windows import bounds as window_bounds
from rasterio.windows import from_bounds
from rasterio.windows import transform as window_transform
from shapely.geometry import shape

from .detect import Scene
from .masking import clear_mask

EARTH_SEARCH_URL = "https://earth-search.aws.element84.com/v1"
COLLECTION = "sentinel-2-l2a"

BAND_ASSETS = {"red": "red", "green": "green", "blue": "blue", "nir": "nir", "swir": "swir16"}
SCL_ASSET = "scl"

GDAL_ENV = dict(
    GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR",
    CPL_VSIL_CURL_ALLOWED_EXTENSIONS=".tif,.TIF,.tiff",
    GDAL_HTTP_MAX_RETRY="3",
    GDAL_HTTP_RETRY_DELAY="2",
)


@dataclass
class Grid:
    """A pixel window over one Sentinel-2 tile, covering the AOI."""

    crs: object
    window: Window  # in the 20 m SCL grid
    transform: object
    bounds: tuple[float, float, float, float]
    aoi_mask: np.ndarray  # True inside the polygon
    aoi_geom: dict  # polygon in the tile CRS

    @property
    def shape(self) -> tuple[int, int]:
        return int(self.window.height), int(self.window.width)


def tile_id(item) -> str:
    p = item.properties
    if "grid:code" in p:
        return p["grid:code"]
    return f"{p.get('mgrs:utm_zone')}{p.get('mgrs:latitude_band')}{p.get('mgrs:grid_square')}"


def search_items(aoi_geojson: dict, date_range: str, max_cloud: float = 60.0, tile: str | None = None):
    """STAC items whose footprint fully contains the AOI, least cloudy first."""
    from pystac_client import Client

    client = Client.open(EARTH_SEARCH_URL)
    search = client.search(
        collections=[COLLECTION],
        intersects=aoi_geojson,
        datetime=date_range,
        query={"eo:cloud_cover": {"lt": max_cloud}},
        max_items=200,
    )
    aoi = shape(aoi_geojson)
    items = [it for it in search.items() if shape(it.geometry).contains(aoi)]
    if tile:
        items = [it for it in items if tile_id(it) == tile]
    items.sort(key=lambda it: it.properties.get("eo:cloud_cover", 100.0))
    return items


def build_grid(item, aoi_geojson: dict) -> Grid:
    """Smallest whole-pixel window of the item's 20 m grid that covers the AOI."""
    with rasterio.Env(**GDAL_ENV), rasterio.open(item.assets[SCL_ASSET].href) as src:
        geom = transform_geom("EPSG:4326", src.crs, aoi_geojson)
        minx, miny, maxx, maxy = shape(geom).bounds
        inv = ~src.transform
        c0, r0 = inv * (minx, maxy)
        c1, r1 = inv * (maxx, miny)
        col0, row0 = max(math.floor(c0), 0), max(math.floor(r0), 0)
        col1, row1 = min(math.ceil(c1), src.width), min(math.ceil(r1), src.height)
        window = Window(col0, row0, col1 - col0, row1 - row0)
        transform = window_transform(window, src.transform)
        aoi_mask = geometry_mask(
            [geom], out_shape=(row1 - row0, col1 - col0), transform=transform, invert=True
        )
        return Grid(
            crs=src.crs,
            window=window,
            transform=transform,
            bounds=window_bounds(window, src.transform),
            aoi_mask=aoi_mask,
            aoi_geom=geom,
        )


def scale_offset(item_properties: dict, asset_fields: dict) -> tuple[float, float, float | None]:
    """Reflectance = DN * scale + offset.

    Processing baseline >= 04.00 adds +1000 to DNs, advertised as offset -0.1. Earth
    Search re-harmonises those items (``earthsearch:boa_offset_applied: true``): the
    DNs already have the 1000 removed, but the asset metadata still lists -0.1.
    Applying it again would push dark pixels (water!) negative, so skip it there.
    """
    rb = (asset_fields.get("raster:bands") or [{}])[0]
    offset = float(rb.get("offset", 0.0))
    if item_properties.get("earthsearch:boa_offset_applied"):
        offset = 0.0
    return float(rb.get("scale", 1e-4)), offset, rb.get("nodata", 0)


def to_reflectance(dn: np.ndarray, scale: float, offset: float, nodata: float | None) -> np.ndarray:
    """DN -> surface reflectance, NaN for nodata, clamped at 0.

    With the -0.1 offset of processing baseline >= 04.00, very dark pixels (water,
    shadow) come out slightly negative. Left as-is, two near-zero bands make
    (a - b) / (a + b) explode, so they are clamped to 0, which keeps every index in [-1, 1].
    """
    dn = dn.astype(np.float32)
    refl = np.maximum(dn * scale + offset, 0.0)
    if nodata is not None:
        refl[dn == nodata] = np.nan
    return refl


def _read_on_grid(href: str, grid: Grid, resampling=Resampling.average) -> np.ndarray:
    with rasterio.open(href) as src:
        if src.crs != grid.crs:
            raise ValueError(f"asset CRS {src.crs} does not match grid CRS {grid.crs}")
        win = from_bounds(*grid.bounds, transform=src.transform)
        win = Window(round(win.col_off), round(win.row_off), round(win.width), round(win.height))
        return src.read(1, window=win, out_shape=grid.shape, resampling=resampling, boundless=True, fill_value=0)


def read_scl(item, grid: Grid) -> np.ndarray:
    with rasterio.Env(**GDAL_ENV):
        return _read_on_grid(item.assets[SCL_ASSET].href, grid, Resampling.nearest)


def clear_fraction(item, grid: Grid) -> float:
    """Share of AOI pixels that are cloud-free in this item (cheap: reads SCL only)."""
    scl = read_scl(item, grid)
    n = grid.aoi_mask.sum()
    return float((clear_mask(scl) & grid.aoi_mask).sum() / n) if n else 0.0


def read_scene(item, grid: Grid) -> Scene:
    bands = {}
    with rasterio.Env(**GDAL_ENV):
        for name, key in BAND_ASSETS.items():
            asset = item.assets[key]
            scale, offset, nodata = scale_offset(item.properties, asset.extra_fields)
            bands[name] = to_reflectance(_read_on_grid(asset.href, grid), scale, offset, nodata)
    scl = read_scl(item, grid)
    clear = clear_mask(scl) & grid.aoi_mask
    for arr in bands.values():
        clear &= np.isfinite(arr)
    return Scene(
        **bands,
        clear=clear,
        id=item.id,
        date=item.datetime.date().isoformat() if item.datetime else "",
        pixel_area_m2=abs(grid.transform.a * grid.transform.e),
    )


def find_best_scene(
    aoi_geojson: dict,
    date_range: str,
    grid: Grid | None = None,
    tile: str | None = None,
    max_cloud: float = 60.0,
    candidates: int = 5,
    log=print,
):
    """Pick the item with the most cloud-free AOI pixels among the `candidates` least cloudy.

    Returns (item, grid, clear_fraction). Pass `grid`/`tile` from the first scene so the
    second lands on the identical pixel grid.
    """
    items = search_items(aoi_geojson, date_range, max_cloud=max_cloud, tile=tile)
    if not items:
        raise LookupError(f"no Sentinel-2 scenes fully covering the AOI in {date_range}" + (f" on tile {tile}" if tile else ""))
    log(f"  {len(items)} scenes found in {date_range}; checking the {min(candidates, len(items))} least cloudy")

    best = None
    for item in items[:candidates]:
        g = grid or build_grid(item, aoi_geojson)
        frac = clear_fraction(item, g)
        log(f"    {item.id}: tile cloud {item.properties.get('eo:cloud_cover', float('nan')):.1f}%, AOI clear {frac:.0%}")
        if best is None or frac > best[2]:
            best = (item, g, frac)
        if frac >= 0.99:
            break
    return best
