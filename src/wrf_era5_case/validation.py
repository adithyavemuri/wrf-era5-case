from __future__ import annotations

import importlib.util
import os
from dataclasses import dataclass
from pathlib import Path

from .config import CaseConfig
from .era5 import build_requests
from .grib_cache import available
from .geodata import geodata_status


@dataclass(frozen=True)
class Check:
    status: str
    name: str
    detail: str


def _writable_target(path: Path) -> bool:
    current = path
    while not current.exists() and current != current.parent:
        current = current.parent
    return current.is_dir() and os.access(current, os.W_OK)


def run_checks(config: CaseConfig) -> list[Check]:
    checks: list[Check] = []
    credentials = Path.home() / ".cdsapirc"
    if credentials.is_file():
        checks.append(Check("PASS", "CDS credentials", f"found {credentials}"))
    else:
        checks.append(Check(
            "FAIL", "CDS credentials",
            "~/.cdsapirc was not found; configure CDS access at https://cds.climate.copernicus.eu/how-to-api",
        ))

    if importlib.util.find_spec("cdsapi"):
        checks.append(Check("PASS", "CDS client", "cdsapi is importable"))
    else:
        checks.append(Check("FAIL", "CDS client", "cdsapi is not installed; install this package first"))

    for label, path in (
        ("ERA5 directory", config.era5_directory),
        ("geodata directory", config.geography_directory),
        ("case directory", config.case_directory),
    ):
        status = "PASS" if _writable_target(path) else "FAIL"
        checks.append(Check(status, label, f"writable target: {path}" if status == "PASS" else f"not writable: {path}"))

    geography = geodata_status(config)
    if config.corine is not None:
        exists = config.corine.raster.is_file()
        checks.append(Check("PASS" if exists else "FAIL", "CORINE raster",
                            str(config.corine.raster) if exists else "Download the categorical CORINE GeoTIFF and set geodata.corine.raster; RGB maps are not classification data"))
        present = importlib.util.find_spec("rasterio") is not None
        checks.append(Check("PASS" if present else "FAIL", "CORINE converter",
                            "rasterio available" if present else "Install optional dependencies: python -m pip install -e '.[corine]'"))
        if config.corine.mapping_file is not None and not config.corine.mapping_file.is_file():
            checks.append(Check("FAIL", "CORINE mapping", f"File not found: {config.corine.mapping_file}"))
    if config.osm is not None:
        exists = config.osm.source.is_file()
        checks.append(Check("PASS" if exists else "FAIL", "OSM polygons",
                            str(config.osm.source) if exists else "Supply a tagged longitude/latitude GeoJSON FeatureCollection in geodata.osm.source"))
        present = all(importlib.util.find_spec(name) is not None for name in ("rasterio", "shapely"))
        checks.append(Check("PASS" if present else "FAIL", "OSM converter",
                            "rasterio and shapely available" if present else "Install optional dependencies: python -m pip install -e '.[osm]'"))
        if config.osm.mapping_file is not None and not config.osm.mapping_file.is_file():
            checks.append(Check("FAIL", "OSM mapping", f"File not found: {config.osm.mapping_file}"))
    if config.urban_morphology is not None:
        exists = config.urban_morphology.source.is_file()
        checks.append(Check("PASS" if exists else "FAIL", "Urban building source", str(config.urban_morphology.source)))
        present = all(importlib.util.find_spec(name) is not None for name in ("rasterio","shapely","netCDF4"))
        checks.append(Check("PASS" if present else "FAIL", "Urban morphology review dependencies",
                            "available" if present else "Install the optional [osm] dependencies"))
    if geography["installed"]:
        checks.append(Check("PASS", "WPS geodata", f"found {geography['geog_data_path']}"))
    else:
        checks.append(Check("INFO", "WPS geodata", f"not installed in {config.geography_directory}"))

    requests = build_requests(config)
    ready = sum(available(item) for item in requests)
    checks.append(Check(
        "PASS" if ready == len(requests) else "INFO",
        "ERA5 files", f"{ready} of {len(requests)} daily GRIB files already available",
    ))
    return checks


def checks_pass(checks: list[Check]) -> bool:
    return not any(item.status == "FAIL" for item in checks)
