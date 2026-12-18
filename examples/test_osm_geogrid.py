#!/usr/bin/env python3
"""Run actual nested WPS with SYNTHETIC OSM-style land-cover polygons.

Activate the matching WPS build environment first. From this checkout:
  .venv/bin/python examples/test_osm_geogrid.py WPS_DIRECTORY WPS_GEOG_ROOT NEW_OUTPUT

Needs the [osm] extra and an existing WPS/geodata installation. No ERA5 request,
real.exe or weather simulation is run. Existing outputs are never deleted.
Building review is disabled unless --building-review is explicitly supplied.
"""
import argparse
import json
from pathlib import Path
import shutil
import subprocess

import numpy as np
from netCDF4 import Dataset

from wrf_era5_case.config import load_config
from wrf_era5_case.era5 import build_requests
from wrf_era5_case.namelists import configure_case
from wrf_era5_case import osm, urban


def rectangle(west,south,east,north,properties):
    return dict(type="Feature",properties=properties,geometry=dict(type="Polygon",coordinates=[[
        [west,south],[east,south],[east,north],[west,north],[west,south]]]))


def check_metgrid(work,wps,intermediates):
    for hour in (0,1):
        name = f"ERA5:2025-01-10_{hour:02d}"
        source = intermediates/name
        if not source.is_file():
            raise FileNotFoundError(f"Optional metgrid check needs {source}")
        (work/name).symlink_to(source)
    (work/"metgrid").symlink_to(wps/"metgrid",target_is_directory=True)
    with (work/"metgrid-launcher.log").open("w") as stream:
        subprocess.run([str(wps/"metgrid.exe")],cwd=work,stdout=stream,stderr=subprocess.STDOUT,check=True)
    if "Successful completion" not in (work/"metgrid.log").read_text():
        raise RuntimeError("Metgrid did not complete successfully; inspect its logs")
    paths = sorted(work.glob("met_em.d??.*.nc"))
    assert len(paths) == 4 and all(p.stat().st_size>0 for p in paths)
    for path in paths:
        with Dataset(path) as data, Dataset(work/f"geo_em.{path.name.split('.')[1]}.nc") as geo:
            assert np.array_equal(data["LANDUSEF"][:],geo["LANDUSEF"][:])
            for variable in data.variables.values():
                if np.dtype(variable.dtype).kind == "f":
                    assert np.isfinite(np.ma.asarray(variable[:]).compressed()).all()
    return dict(status="PASS",outputs=[p.name for p in paths],landuse_fractions_preserved=True,
                unmasked_nonfinite_values=0,overflow_flag_in_log="IEEE_OVERFLOW_FLAG" in (work/"metgrid-launcher.log").read_text())


def main(wps,geog,output,intermediates=None,building_review=False):
    if output.exists():
        raise FileExistsError("Choose a NEW directory; this test never deletes old results")
    if not (wps/"geogrid.exe").is_file() or not (geog/"albedo_modis/index").is_file():
        raise FileNotFoundError("Supply an existing WPS build and installed mandatory geodata root")
    output.mkdir(parents=True)
    source = output/"synthetic-polygons.geojson"
    features = [rectangle(4.4,51.7,4.7,52.3,dict(natural="wood")),
                rectangle(4.75,51.9,5.1,52.2,dict(landuse="residential")),
                rectangle(4.8,52.0,4.84,52.04,dict(natural="water")),
                rectangle(4.95,52.0,4.951,52.001,dict(building="yes",height="12 m")),
                rectangle(4.96,52.01,4.961,52.011,dict(building="yes",height="20")),
                rectangle(4.97,52.02,4.971,52.021,dict(building="yes"))]
    source.write_text(json.dumps(dict(type="FeatureCollection",features=features))+"\n")
    case = output/"case.toml"
    case.write_text(f'''# Synthetic integration fixture: not real OSM data.
[case]
name="synthetic_osm_geogrid"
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
land_cover="osm"
[geodata.osm]
source="{source}"
directory="{output/'osm-cache'}"
snapshot_date="2026-12-16"
citation="SYNTHETIC OSM-style polygons; not actual OpenStreetMap data"
[urban_morphology]
enabled={str(building_review).lower()}
source="{source}"
snapshot_date="2026-12-16"
citation="SYNTHETIC building footprints; not surveyed buildings"
[wrf]
physics_profile="demonstration"
time_step_seconds=54
[output]
case_directory="{output/'wps'}"
''')
    config = load_config(case)
    osm.build(config)
    configure_case(config,build_requests(config))
    work = config.case_directory
    (work/"geogrid").symlink_to(wps/"geogrid",target_is_directory=True)
    table_hash = osm.sha256(wps/"geogrid/GEOGRID.TBL")
    with (work/"launcher.log").open("w") as stream:
        subprocess.run([str(wps/"geogrid.exe")],cwd=work,stdout=stream,stderr=subprocess.STDOUT,check=True)
    if "Successful completion" not in (work/"geogrid.log").read_text():
        raise RuntimeError("Geogrid did not complete successfully")
    result = osm.apply(config,work)
    for domain in ("d01","d02"):
        name = f"geo_em.{domain}.nc"
        with Dataset(work/"osm-baseline"/name) as before, Dataset(work/name) as after:
            coverage = np.asarray(after["OSM_COVERAGE"][0])
            old,new = np.asarray(before["LANDUSEF"][0]),np.asarray(after["LANDUSEF"][0])
            assert (coverage>0).any() and (coverage==0).any()
            assert np.array_equal(old[:,coverage==0],new[:,coverage==0])
            for key in ("LU_INDEX","LANDMASK"):
                assert np.array_equal(np.asarray(before[key][0])[coverage==0],np.asarray(after[key][0])[coverage==0])
            assert np.max(np.abs(new.sum(axis=0)-1)) < 1e-5 and new.min() >= 0
            assert ((coverage>0)&(coverage<1)).any()
            for key in before.variables:
                if key not in ("LANDUSEF","LU_INDEX","LANDMASK"):
                    assert np.array_equal(before[key][:],after[key][:]),f"Unexpected change in {key}"
            assert np.array_equal(after["LANDMASK"][0],~np.isin(after["LU_INDEX"][0],[17,21]))
            result["domains"][name]["unchanged_outside_mapped_areas"] = True
    result["scope"] = "Synthetic WPS/OSM fractional overlay only; no real land-cover or weather validation"
    result["urban_review"] = urban.prepare(config,work)["status"] if building_review else "DISABLED"
    assert osm.sha256(wps/"geogrid/GEOGRID.TBL") == table_hash
    if intermediates is not None:
        result["metgrid"] = dict(reused_intermediates=str(intermediates),
            overlay=check_metgrid(work,wps,intermediates),
            scope="Synthetic land cover plus existing ERA5 intermediates; no real.exe or weather run")
        baseline = work/"osm-baseline"
        shutil.copy2(work/"namelist.wps",baseline/"namelist.wps")
        result["metgrid"]["default_control"] = check_metgrid(baseline,wps,intermediates)
    (output/"verification.json").write_text(json.dumps(result,indent=2)+"\n")
    print(json.dumps(result,indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("wps",type=Path)
    parser.add_argument("geog",type=Path)
    parser.add_argument("output",type=Path)
    parser.add_argument("--intermediates",type=Path,help="Optional existing ERA5:2025-01-10_00 and _01 files for actual metgrid check")
    parser.add_argument("--building-review",action="store_true",help="Also run the separate synthetic building review (not WRF export)")
    args = parser.parse_args()
    main(args.wps.resolve(),args.geog.resolve(),args.output.resolve(),args.intermediates.resolve() if args.intermediates else None,args.building_review)
