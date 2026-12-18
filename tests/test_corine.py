"""Synthetic classification rasters test conversion, not weather accuracy."""
from dataclasses import replace
import json
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

rasterio = pytest.importorskip("rasterio")
from rasterio.transform import from_origin

from conftest import write_config
from wrf_era5_case import corine
from wrf_era5_case.config import ConfigurationError, load_config
from wrf_era5_case.era5 import build_requests
from wrf_era5_case.namelists import configure_case


def corine_case(tmp_path, monkeypatch, *, encoding="clc-code", value=111):
    monkeypatch.setattr(corine,"TILE_SIZE",8)
    source = write_config(tmp_path)
    text = source.read_text().replace("dx = 9000","dx = 1000").replace("dy = 9000","dy = 1000")
    text = text.replace("nx = 100","nx = 10").replace("ny = 100","ny = 10").replace("margin_degrees = 1.0","margin_degrees = 0.0")
    text = text.replace('[geodata]', '[geodata]\nland_cover = "corine"')
    text += f'''\n[geodata.corine]
raster = "classes.tif"
encoding = "{encoding}"
resolution_arcseconds = 30
year = 2018
citation = "Synthetic classification fixture; not real CORINE"
'''
    source.write_text(text)
    values = np.full((24,24),value,dtype="uint16")
    with rasterio.open(tmp_path/"classes.tif","w",driver="GTiff",width=24,height=24,
                       count=1,dtype="uint16",crs="EPSG:4326",transform=from_origin(4.9,52.1,1/120,1/120),nodata=0) as data:
        data.write(values,1)
    return load_config(source)


def pixel(metadata,longitude,latitude):
    grid = metadata["grid"]
    x = int((longitude-grid["west"])/grid["step_degrees"])
    y = int((latitude-grid["south"])/grid["step_degrees"])
    tile = corine.TILE_SIZE
    x0,y0 = x//tile*tile,y//tile*tile
    name = f"{x0+1:05d}-{x0+tile:05d}.{y0+1:05d}-{y0+tile:05d}"
    values = np.frombuffer((Path(metadata["geogrid_directory"])/name).read_bytes(),dtype="uint8").reshape(tile,tile)
    return values[y-y0,x-x0]


def test_mapping_defines_all_44_codes_and_water_conventions(tmp_path):
    config = load_config(write_config(tmp_path))
    # Default cases do not require a CORINE source or optional raster package.
    config = replace(config,corine=SimpleNamespace(mapping_file=None))
    mapping = corine.load_mapping(corine.mapping_path(config))
    assert len(mapping) == 44
    assert (mapping[511],mapping[512],mapping[523],mapping[335],mapping[111]) == (21,21,17,15,13)


def test_reprojects_and_writes_south_to_north_tiles(tmp_path,monkeypatch):
    config = corine_case(tmp_path,monkeypatch)
    with rasterio.open(config.corine.raster,"r+") as data:
        values = data.read(1)
        values[:12,:12] = 523
        values[12:,:12] = 312
        values[:12,12:] = 511
        values[12:,12:] = 111
        data.write(values,1)
    metadata = corine.build(config)
    assert pixel(metadata,4.97,52.03) == 17
    assert pixel(metadata,4.97,51.97) == 1
    assert pixel(metadata,5.03,52.03) == 21
    assert pixel(metadata,5.03,51.97) == 13
    assert metadata == corine.prepared(config) == corine.build(config)
    index = (Path(metadata["geogrid_directory"])/"index").read_text()
    assert 'mminlu="MODIFIED_IGBP_MODIS_NOAH"' in index
    assert 'row_order=bottom_top' in index and 'missing_value=0.' in index


def test_clc_index_encoding_and_missing_pixels_are_not_ocean(tmp_path,monkeypatch):
    config = corine_case(tmp_path,monkeypatch,encoding="clc-index",value=23)
    with rasterio.open(config.corine.raster,"r+") as data:
        values = data.read(1); values[12:,12:] = 0; data.write(values,1)
    metadata = corine.build(config)
    assert pixel(metadata,4.97,52.03) == 4
    assert pixel(metadata,5.03,51.97) == 0
    assert metadata["class_pixel_counts"]["0"] > 0


@pytest.mark.parametrize("value",[99,255,999])
def test_unknown_classes_fail_without_leaving_a_cache(tmp_path,monkeypatch,value):
    config = corine_case(tmp_path,monkeypatch,value=value)
    with pytest.raises(ValueError,match="Unrecognised"):
        corine.build(config)
    assert not list(config.corine.directory.iterdir())


def test_no_coverage_and_missing_crs_fail(tmp_path,monkeypatch):
    config = corine_case(tmp_path,monkeypatch,value=0)
    with pytest.raises(ValueError,match="No valid CORINE"):
        corine.build(config)
    with rasterio.open(config.corine.raster) as data:
        profile = dict(data.profile,crs=None)
        values = data.read(1)
    with rasterio.open(config.corine.raster,"w",**profile) as data:
        data.write(values,1)
    with pytest.raises(ValueError,match="declared CRS"):
        corine.build(config)


def test_tampered_tile_reuse_is_rejected(tmp_path,monkeypatch):
    config = corine_case(tmp_path,monkeypatch)
    metadata = corine.build(config)
    tile = next(name for name in metadata["outputs"] if name != "index")
    (Path(metadata["geogrid_directory"])/tile).write_bytes(b"corrupt")
    with pytest.raises(RuntimeError,match="changed"):
        corine.build(config)


def test_case_uses_private_table_and_preserves_wrf_physics(tmp_path,monkeypatch):
    config = corine_case(tmp_path,monkeypatch)
    corine.build(config)
    outputs = configure_case(config,build_requests(config))
    wps = outputs["namelist_wps"].read_text()
    assert "'corine+lowres'" in wps and "opt_geogrid_tbl_path = './'" in wps
    manifest = json.loads(outputs["manifest"].read_text())
    assert manifest["land_cover"]["table_fragment_sha256"] == corine.sha256(outputs["corine_table_fragment"])
    assert "priority=2" in outputs["corine_table_fragment"].read_text()
    default = replace(config,land_cover="default",corine=None,case_directory=tmp_path/"default")
    ordinary = configure_case(default,build_requests(default))
    assert outputs["namelist_input"].read_bytes() == ordinary["namelist_input"].read_bytes()
    assert "corine" not in ordinary["namelist_wps"].read_text().lower()
    assert "land_cover" not in json.loads(ordinary["manifest"].read_text())
    base = tmp_path/"base.tbl";base.write_text("installed WPS table\n")
    table = corine.write_table(config,base)
    assert base.read_text() == "installed WPS table\n"
    assert table.read_text().startswith(base.read_text())


def test_partial_or_invalid_crosswalk_is_rejected(tmp_path):
    path = tmp_path/"mapping.csv"
    for contents in ("wrong,header\n111,13\n", "clc_code,modis_class\n111,13\n", "clc_code,modis_class\n111,99\n", "clc_code,modis_class\n111,13\n111,13\n"):
        path.write_text(contents)
        with pytest.raises(ValueError):
            corine.load_mapping(path)


def test_projected_raster_and_disjoint_location(tmp_path,monkeypatch):
    from rasterio.transform import from_bounds
    from rasterio.warp import transform_bounds
    config = corine_case(tmp_path,monkeypatch)
    bounds = transform_bounds("EPSG:4326","EPSG:3035",4.8,51.8,5.2,52.2)
    values = np.full((40,40),231,dtype="uint16")
    with rasterio.open(config.corine.raster,"w",driver="GTiff",width=40,height=40,
                       count=1,dtype="uint16",crs="EPSG:3035",transform=from_bounds(*bounds,40,40),nodata=0) as data:
        data.write(values,1)
    metadata = corine.build(config)
    assert pixel(metadata,5.0,52.0) == 10
    assert metadata["raster_metadata"]["crs"] == "EPSG:3035"
    # A perfectly readable raster from a different continent is not valid coverage.
    with rasterio.open(config.corine.raster,"w",driver="GTiff",width=40,height=40,
                       count=1,dtype="uint16",crs="EPSG:4326",transform=from_origin(-80,10,.01,.01),nodata=0) as data:
        data.write(values,1)
    with pytest.raises(ValueError,match="No valid CORINE"):
        corine.build(config)


def test_default_does_not_activate_corine_and_bad_modes_fail(tmp_path):
    source = write_config(tmp_path)
    assert load_config(source).land_cover == "default"
    source.write_text(source.read_text().replace('[geodata]', '[geodata]\nland_cover="unknown"'))
    with pytest.raises(ConfigurationError,match="land_cover"):
        load_config(source)
