#!/usr/bin/env python3
"""Run actual WPS on SYNTHETIC classes, not an actual CORINE/weather benchmark.

Activate your matching WPS build environment first. From this repository:
  .venv/bin/python examples/test_corine_geogrid.py WPS_DIRECTORY WPS_GEOG_ROOT NEW_OUTPUT

Needs the [corine] extra and netCDF4 for inspecting geogrid outputs.
No ERA5 download, real.exe or wrf.exe is run. Existing outputs are never deleted.
"""
import argparse
from dataclasses import replace
import json
from pathlib import Path
import subprocess

import numpy as np
import rasterio
from rasterio.transform import from_origin
from netCDF4 import Dataset

from wrf_era5_case.config import load_config
from wrf_era5_case.corine import build, write_table
from wrf_era5_case.era5 import build_requests
from wrf_era5_case.namelists import configure_case


def main(wps,geog,output):
    if output.exists():
        raise FileExistsError("Choose a NEW output directory; this test never deletes old results")
    if not (wps/"geogrid.exe").is_file() or not (geog/"albedo_modis/index").is_file():
        raise FileNotFoundError("Supply an existing WPS build and installed mandatory geodata root")
    output.mkdir(parents=True)
    raster = output/"synthetic-classes.tif"
    values = np.full((800,800),111,dtype="uint16")
    values[:,:400] = 312
    values[:,440:] = 0  # Missing east of 5.3E, including part of each domain.
    values[100:250,100:250] = 523
    values[400:430,410:435] = 511  # Inland-water category, not ocean.
    with rasterio.open(raster,"w",driver="GTiff",width=800,height=800,count=1,
                       dtype="uint16",crs="EPSG:4326",transform=from_origin(2,55,.0075,.0075),
                       nodata=0,compress="deflate") as data:
        data.write(values,1)
    source = output/"test.toml"
    source.write_text(f'''[case]
name="synthetic_corine_geogrid"
start="2025-01-10 00:00:00"
end="2025-01-10 01:00:00"
[[domain]]
name="d01"
center_latitude=52.0
center_longitude=5.0
dx=9000
dy=9000
nx=46
ny=46
vertical_levels=40
[[domain]]
name="d02"
parent_id=1
parent_grid_ratio=3
parent_time_step_ratio=3
i_parent_start=15
j_parent_start=15
nx=49
ny=49
vertical_levels=40
[era5]
directory="{output/'unused-era5'}"
margin_degrees=0.2
[geodata]
profile="low"
directory="{geog}"
land_cover="corine"
[geodata.corine]
raster="{raster}"
directory="{output/'tiles'}"
encoding="clc-code"
year=2018
citation="SYNTHETIC QA fixture; not real CORINE data"
[wrf]
physics_profile="demonstration"
time_step_seconds=54
[output]
case_directory="{output/'corine'}"
''')
    config = load_config(source)
    metadata = build(config)
    results = {"scope":"Synthetic WPS integration only; not real CORINE or weather validation", "domains":{}}
    for mode in ("default","corine"):
        case = replace(config,land_cover=mode,corine=config.corine if mode=="corine" else None,
                       case_directory=output/mode)
        configure_case(case,build_requests(case))
        if mode == "corine":
            write_table(case,wps/"geogrid/GEOGRID.TBL")
        else:
            (case.case_directory/"geogrid").symlink_to(wps/"geogrid",target_is_directory=True)
        with (case.case_directory/"launcher.log").open("w") as stream:
            subprocess.run([str(wps/"geogrid.exe")],cwd=case.case_directory,stdout=stream,stderr=subprocess.STDOUT,check=True)
        if "Successful completion" not in (case.case_directory/"geogrid.log").read_text():
            raise RuntimeError(f"{mode}: geogrid did not complete successfully")
    for domain in ("d01","d02"):
        with Dataset(output/"default"/f"geo_em.{domain}.nc") as base, Dataset(output/"corine"/f"geo_em.{domain}.nc") as modified:
            lu = np.asarray(modified["LU_INDEX"][:])
            fractions = np.asarray(modified["LANDUSEF"][:])
            land = np.asarray(modified["LANDMASK"][:])
            assert modified.MMINLU.strip() == "MODIFIED_IGBP_MODIS_NOAH"
            assert fractions.shape[1] == 21 and np.isfinite(fractions).all()
            assert fractions.min() >= -1e-6 and np.max(np.abs(fractions.sum(axis=1)-1)) < 1e-5
            assert lu.min() >= 1 and lu.max() <= 21
            assert 21 in lu  # Lake distinction survives the actual WPS reader.
            assert np.all(land[np.isin(lu,[17,21])] == 0)
            assert np.all(land[~np.isin(lu,[17,21])] == 1)
            # Missing east of 5.3E: those points should retain default data.
            east = np.asarray(modified["XLONG_M"][:]) > 5.4
            reference = np.asarray(base["LU_INDEX"][:])
            assert east.any() and np.array_equal(lu[east],reference[east])
            changed = int(np.count_nonzero(lu != reference))
            assert changed > 0
            results["domains"][domain] = dict(changed_dominant_cells=changed,
                default_fallback_cells_checked=int(east.sum()),fractions_sum_max_error=float(np.max(np.abs(fractions.sum(axis=1)-1))),
                classes=[int(i) for i in np.unique(lu)])
    results["converted_missing_pixels"] = metadata["class_pixel_counts"].get("0",0)
    (output/"verification.json").write_text(json.dumps(results,indent=2)+"\n")
    print(json.dumps(results,indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("wps",type=Path)
    parser.add_argument("geog",type=Path)
    parser.add_argument("output",type=Path)
    args = parser.parse_args()
    main(args.wps.resolve(),args.geog.resolve(),args.output.resolve())
