"""Opt-in categorical CORINE -> existing WRF MODIS classes, not new physics."""
from __future__ import annotations

import csv
import hashlib
from importlib.resources import files
import json
import math
from pathlib import Path
import shutil
import tempfile

from .config import CaseConfig
from .domain import era5_area

TILE_SIZE = 1200
MMINLU = "MODIFIED_IGBP_MODIS_NOAH"
CLC_CODES = (111,112,121,122,123,124,131,132,133,141,142,
             211,212,213,221,222,223,231,241,242,243,244,
             311,312,313,321,322,323,324,331,332,333,334,335,
             411,412,421,422,423,511,512,521,522,523)


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def mapping_path(config: CaseConfig) -> Path:
    return config.corine.mapping_file or Path(str(files("wrf_era5_case").joinpath("data", "corine-modis.csv")))


def load_mapping(path: Path) -> dict[int, int]:
    mapping = {}
    with path.open(newline="") as stream:
        reader = csv.DictReader(stream)
        if not {"clc_code", "modis_class"}.issubset(reader.fieldnames or []):
            raise ValueError("CORINE mapping CSV needs clc_code and modis_class columns")
        for row in reader:
            code, target = int(row["clc_code"]), int(row["modis_class"])
            if code in mapping or code not in CLC_CODES or target not in {*range(1,18), 21}:
                raise ValueError(f"Invalid or duplicate CORINE/MODIS class in {path.name}: {code} -> {target}")
            mapping[code] = target
    if set(mapping) != set(CLC_CODES):
        raise ValueError("CORINE mapping must define exactly the 44 CLC codes")
    return mapping


def _request(config: CaseConfig) -> dict:
    option = config.corine
    if option is None:
        raise ValueError("Select geodata.land_cover='corine' first")
    return dict(schema_version=1, source=dict(path=str(option.raster), sha256=sha256(option.raster)),
                mapping=dict(path=str(mapping_path(config)), sha256=sha256(mapping_path(config))),
                settings=dict(area_nwse=list(era5_area(config)), encoding=option.encoding,
                              resolution_arcseconds=option.resolution_arcseconds,
                              year=option.year, citation=option.citation))


def _identity(request: dict) -> str:
    return hashlib.sha256(json.dumps(request, sort_keys=True).encode()).hexdigest()


def prepared(config: CaseConfig) -> dict:
    """Verify source, mapping, tiles and index before handing them to WPS."""
    request = _request(config)
    root = config.corine.directory / _identity(request)
    marker = root / "corine-manifest.json"
    if not marker.is_file():
        raise RuntimeError("CORINE tiles are not prepared for these inputs; run 'wrf-era5-case corine build CASE.toml'")
    metadata = json.loads(marker.read_text())
    if any(metadata.get(key) != value for key, value in request.items()):
        raise RuntimeError("CORINE cache metadata differs from the requested inputs; preserve it and use a new directory")
    for name, expected in metadata["outputs"].items():
        if Path(name).name != name or sha256(root / name) != expected:
            raise RuntimeError(f"CORINE cache file changed: {name}; preserve it and use a new directory")
    return metadata


def build(config: CaseConfig) -> dict:
    """Windowed, nearest-neighbour reprojection; never treats missing data as sea."""
    request = _request(config)
    root = config.corine.directory / _identity(request)
    if root.exists():
        return prepared(config)
    try:
        import numpy as np
        import rasterio
        from rasterio.enums import Resampling
        from rasterio.transform import from_origin
        from rasterio.vrt import WarpedVRT
        from rasterio.windows import Window
    except ImportError as error:
        raise RuntimeError("CORINE conversion needs the optional dependencies: python -m pip install -e '.[corine]'") from error
    mapping = load_mapping(mapping_path(config))
    lookup = np.zeros(524, dtype="uint8")
    for index, code in enumerate(CLC_CODES, 1):
        lookup[index if config.corine.encoding == "clc-index" else code] = mapping[code]
    north, west, south, east = request["settings"]["area_nwse"]
    step = config.corine.resolution_arcseconds / 3600
    span = TILE_SIZE * step
    west, south = math.floor(west/span)*span, math.floor(south/span)*span
    nx = round((math.ceil(east/span)*span-west)/step)
    ny = round((math.ceil(north/span)*span-south)/step)
    if nx > 99999 or ny > 99999:
        raise ValueError("CORINE conversion extent exceeds WPS five-digit tile addressing; select a smaller domain")
    config.corine.directory.mkdir(parents=True, exist_ok=True)
    staging = Path(tempfile.mkdtemp(prefix=".corine-", dir=config.corine.directory))
    counts = np.zeros(22, dtype="int64")
    try:
        with rasterio.open(config.corine.raster) as source:
            if source.count != 1 or source.crs is None or source.dtypes[0][0] not in "ui":
                raise ValueError("CORINE raster must have one integer classification band and a declared CRS, not an RGB/WMS image")
            raster_metadata = dict(crs=str(source.crs),width=source.width,height=source.height,
                                   bounds=list(source.bounds),pixel_size=list(source.res),
                                   nodata=source.nodata,rasterio_version=rasterio.__version__)
            with WarpedVRT(source, crs="EPSG:4326", transform=from_origin(west,south+ny*step,step,step),
                           width=nx,height=ny,resampling=Resampling.nearest,nodata=0) as vrt:
                for y in range(0,ny,TILE_SIZE):
                    for x in range(0,nx,TILE_SIZE):
                        raw = vrt.read(1,window=Window(x,ny-y-TILE_SIZE,TILE_SIZE,TILE_SIZE),masked=True).filled(0)
                        valid = raw != 0
                        if np.any(raw[valid] < 0) or np.any(raw[valid] >= len(lookup)) or np.any(lookup[raw[valid]] == 0):
                            raise ValueError("Unrecognised CORINE values: check encoding (1–44 versus 111–523) and raster nodata metadata")
                        values = lookup[raw]
                        counts += np.bincount(values.ravel(),minlength=22)
                        (staging/f"{x+1:05d}-{x+TILE_SIZE:05d}.{y+1:05d}-{y+TILE_SIZE:05d}").write_bytes(values[::-1].tobytes())
        if counts[1:].sum() == 0:
            raise ValueError("No valid CORINE classes overlap the requested area; check raster location/CRS and domain")
        index = f'''type=categorical
category_min=1
category_max=21
projection=regular_ll
dx={step:.15g}
dy={step:.15g}
known_x=1.0
known_y=1.0
known_lat={south+step/2:.15g}
known_lon={west+step/2:.15g}
wordsize=1
tile_x={TILE_SIZE}
tile_y={TILE_SIZE}
tile_z=1
tile_bdr=0
row_order=bottom_top
endian=big
missing_value=0.
units="category"
description="CORINE reclassified to existing WRF MODIS classes"
mminlu="{MMINLU}"
iswater=17
islake=21
isice=15
isurban=13
'''
        (staging/"index").write_text(index)
        metadata = dict(request, mode="corine", request_sha256=_identity(request), geogrid_directory=str(root),
                        raster_metadata=raster_metadata,
                        grid=dict(west=west,south=south,nx=nx,ny=ny,step_degrees=step),
                        class_pixel_counts={str(i):int(count) for i,count in enumerate(counts) if count},
                        missing_policy="Zero is missing: retain lower-priority default MODIS, never invent ocean/land",
                        outputs={p.name:sha256(p) for p in sorted(staging.iterdir())})
        (staging/"corine-manifest.json").write_text(json.dumps(metadata,indent=2,sort_keys=True)+"\n")
        staging.rename(root)
    except Exception:
        shutil.rmtree(staging)
        raise
    return metadata


def table_fragment(metadata: dict) -> str:
    # WPS table strings can truncate long absolute paths. A short run-local
    # alias resolves to the hash-verified immutable cache instead.
    return '''===============================
name=LANDUSEF
        priority=2
        dest_type=categorical
        z_dim_name=land_cat
        interp_option=corine:average_gcell(0.0)
        abs_path=corine:./corine_tiles/
===============================
'''


def write_table(config: CaseConfig, base: Path) -> Path:
    """Standalone handoff: a private table, never edit the WPS installation."""
    target = config.case_directory / "GEOGRID.TBL"
    metadata = prepared(config)
    contents = base.read_text()+"\n"+table_fragment(metadata)
    if target.exists() and target.read_text() != contents:
        raise RuntimeError("Refusing to overwrite an existing different GEOGRID.TBL; use a new case directory")
    target.parent.mkdir(parents=True,exist_ok=True)
    alias = target.parent/"corine_tiles"
    root = Path(metadata["geogrid_directory"])
    if alias.exists() or alias.is_symlink():
        if not alias.is_symlink() or alias.resolve() != root.resolve():
            raise RuntimeError("Existing corine_tiles path differs; use a new case directory")
    else:
        alias.symlink_to(root,target_is_directory=True)
    target.write_text(contents)
    return target
