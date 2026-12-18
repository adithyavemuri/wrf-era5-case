"""Analytical building geometry and explicit height assumptions."""
from dataclasses import replace
import json

import pytest
pytest.importorskip("shapely")
pytest.importorskip("rasterio")
pytest.importorskip("netCDF4")
from shapely.geometry import box
from shapely.strtree import STRtree

from wrf_era5_case import urban
from wrf_era5_case.config import UrbanMorphologyConfig, ConfigurationError, load_config
from test_osm import feature, fixture_grid, osm_case
from conftest import write_config


def test_height_units_and_levels_are_never_silently_assumed():
    assert urban.height({"height":"10 m"}) == (10,"height_tag")
    assert urban.height({"height":"100 ft"})[0] == pytest.approx(30.48)
    assert urban.height({"building:levels":"3"}) == (None,"missing_height")
    assert urban.height({"building:levels":"3"},3.2) == pytest.approx((9.6,"prescribed_level_height"))
    for bad in ("unknown","12;15","-4","0","nan"):
        assert urban.height({"height":bad})[0] is None
    assert urban.height({"height":"invalid","building:levels":"3"},3)[0] is None


def test_area_weights_missing_heights_and_overlapping_parts():
    cell = box(0,0,10,10)
    records = [(box(0,0,2,2),10,"height_tag"),(box(2,0,6,2),20,"height_tag"),(box(6,0,8,2),None,"missing_height")]
    result = urban.summarize(cell,records,STRtree([r[0] for r in records]))
    assert result["mapped_footprint_fraction"] == pytest.approx(.16)
    assert result["height_known_footprint_fraction"] == pytest.approx(.75)
    assert result["footprint_area_weighted_height_m"] == pytest.approx(50/3)
    assert result["footprint_area_weighted_height_std_m"] == pytest.approx((200/9)**.5)
    records.append((box(0,0,1,1),10,"height_tag"))
    with pytest.raises(ValueError,match="Overlapping"):
        urban.summarize(cell,records,STRtree([r[0] for r in records]))


def test_review_does_not_modify_geogrid_or_enable_urban_physics(tmp_path):
    config = osm_case(tmp_path)
    buildings = tmp_path/"buildings.geojson"
    buildings.write_text(json.dumps(dict(type="FeatureCollection",features=[feature(4.995,51.995,4.997,51.997,dict(building="yes",height="12"))])))
    config = replace(config,urban_morphology=UrbanMorphologyConfig(buildings,"2026-12-16","Synthetic building fixture"))
    work = tmp_path/"wps";work.mkdir()
    geo = work/"geo_em.d01.nc";fixture_grid(geo)
    before = urban.sha256(geo)
    record = urban.prepare(config,work)
    assert record["status"] == "REVIEW_ONLY_NOT_WRF_URBAN_INPUT"
    assert urban.sha256(geo) == before
    assert (work/"urban-morphology/building-metrics.csv").is_file()
    assert config.namelist_options["physics"]["sf_urban_physics"] == 0
    with pytest.raises(RuntimeError,match="already exists"):
        urban.prepare(config,work)


def test_supported_urban_combinations_and_missing_configuration(tmp_path):
    source = write_config(tmp_path)
    source.write_text(source.read_text()+'''\n[namelist.physics]
sf_urban_physics=2
bl_pbl_physics=5
''')
    with pytest.raises(ConfigurationError,match="BEP/BEM"):
        load_config(source)
    source.write_text(source.read_text().replace("bl_pbl_physics=5","bl_pbl_physics=1"))
    assert load_config(source).namelist_options["physics"]["sf_urban_physics"] == 2
    source.write_text(source.read_text()+'''\n[urban_morphology]
enabled=true
source="buildings.geojson"
snapshot_date="2026-12-16"
citation="Synthetic"
level_height_m=-1
''')
    with pytest.raises(ConfigurationError,match="level_height_m"):
        load_config(source)
