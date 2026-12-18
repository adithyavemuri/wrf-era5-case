"""Synthetic polygon/NetCDF tests; no real OSM completeness/weather claim."""
from dataclasses import replace
import json
from pathlib import Path

import numpy as np
import pytest
pytest.importorskip("rasterio")
pytest.importorskip("shapely")
netCDF4 = pytest.importorskip("netCDF4")
from shapely.geometry import box
from shapely.strtree import STRtree

from conftest import write_config
from wrf_era5_case import osm
from wrf_era5_case.config import ConfigurationError, load_config
from wrf_era5_case.era5 import build_requests
from wrf_era5_case.namelists import configure_case


def feature(west,south,east,north,properties):
    return dict(type="Feature",properties=properties,geometry=dict(type="Polygon",coordinates=[[
        [west,south],[east,south],[east,north],[west,north],[west,south]]]))


def osm_case(tmp_path,features=None):
    source = write_config(tmp_path)
    source.write_text(source.read_text().replace('[geodata]', '[geodata]\nland_cover = "osm"')+'''
[geodata.osm]
source = "cover.geojson"
directory = "polygons"
snapshot_date = "2026-12-16"
citation = "Synthetic polygons; not real OpenStreetMap data"
''')
    (tmp_path/"cover.geojson").write_text(json.dumps(dict(type="FeatureCollection",features=features or [
        feature(4.99,51.99,5.0,52.01,dict(landuse="residential"))])))
    return load_config(source)


def fixture_grid(path):
    with netCDF4.Dataset(path,"w") as data:
        for dim,size in (("Time",1),("land_cat",21),("south_north",1),("west_east",2),("south_north_stag",2),("west_east_stag",3)):
            data.createDimension(dim,size)
        data.MMINLU = "MODIFIED_IGBP_MODIS_NOAH"
        for name,values in (("XLONG_C",[[4.99,5.01,5.03],[4.99,5.01,5.03]]),
                            ("XLAT_C",[[51.99]*3,[52.01]*3])):
            data.createVariable(name,"f8",("Time","south_north_stag","west_east_stag"))[0] = values
        data.createVariable("LANDUSEF","f4",("Time","land_cat","south_north","west_east"))[0] = np.eye(21)[[9,9]].T[:,None,:]
        for name,values in (("LU_INDEX",[[10,10]]),("LANDMASK",[[1,1]]),("HGT_M",[[7,8]])):
            data.createVariable(name,"f4",("Time","south_north","west_east"))[0] = values


def test_cache_provenance_namelist_and_default_unchanged(tmp_path):
    config = osm_case(tmp_path)
    metadata = osm.build(config)
    assert metadata == osm.prepared(config) == osm.build(config)
    outputs = configure_case(config,build_requests(config))
    default = replace(config,land_cover="default",osm=None,case_directory=tmp_path/"default")
    ordinary = configure_case(default,build_requests(default))
    assert outputs["namelist_input"].read_bytes() == ordinary["namelist_input"].read_bytes()
    assert outputs["namelist_wps"].read_bytes() == ordinary["namelist_wps"].read_bytes()
    assert metadata["attribution"].startswith("© OpenStreetMap")
    (Path(metadata["geogrid_directory"])/"polygons.geojson").write_bytes(b"corrupt")
    with pytest.raises(RuntimeError,match="changed"):
        osm.build(config)


def test_fractional_overlay_keeps_unmapped_fraction_and_other_fields(tmp_path):
    config = osm_case(tmp_path)
    osm.build(config)
    work = tmp_path/"wps";work.mkdir()
    path = work/"geo_em.d01.nc";fixture_grid(path)
    before = osm.sha256(path)
    result = osm.apply(config,work)
    assert result == osm.apply(config,work)
    assert osm.sha256(work/"osm-baseline"/path.name) == before
    with netCDF4.Dataset(path) as data:
        fractions = np.asarray(data["LANDUSEF"][0])
        # Half of one cell is urban: never turn that whole cell urban.
        assert fractions[12,0,0] == pytest.approx(.5,abs=1e-4)
        assert fractions[9,0,0] == pytest.approx(.5,abs=1e-4)
        assert fractions[9,0,1] == 1
        assert np.allclose(fractions.sum(axis=0),1)
        assert np.array_equal(data["HGT_M"][0],[[7,8]])
        assert data["OSM_COVERAGE"][0,0,1] == 0
        assert data["OSM_COVERAGE"].MemoryOrder == "XY "
        assert data["OSM_CONFLICT"].FieldType == 104
    with netCDF4.Dataset(path,"r+") as data:
        data["HGT_M"][0,0,0] = 9
    with pytest.raises(RuntimeError,match="changed"):
        osm.apply(config,work)


def test_priority_conflicts_and_holes_independent_of_order():
    cell = box(0,0,10,10)
    records = [(10,12,cell),(20,5,box(0,0,5,10)),(20,10,box(3,0,7,10)),(40,21,box(8,0,10,10))]
    first,conflict = osm.fractions(cell,records,STRtree([r[2] for r in records]))
    records.reverse()
    second,_ = osm.fractions(cell,records,STRtree([r[2] for r in records]))
    assert np.array_equal(first,second)
    assert conflict == pytest.approx(.2)
    assert first[4] == pytest.approx(.3)
    assert first[9] == pytest.approx(.2)
    assert first[11] == pytest.approx(.1)
    assert first[20] == pytest.approx(.2)
    hole = cell.difference(box(2,2,8,8))
    result,_ = osm.fractions(cell,[(20,5,hole)],STRtree([hole]))
    assert result[4] == pytest.approx(.64)


def test_nested_tags_multipolygons_and_unmapped_coastline(tmp_path):
    f = feature(4.8,51.8,5.2,52.2,dict(tags=dict(natural="wood")))
    f["geometry"] = dict(type="MultiPolygon",coordinates=[f["geometry"]["coordinates"]])
    coast = dict(type="Feature",properties=dict(natural="coastline"),geometry=dict(type="LineString",coordinates=[[5,52],[5.1,52.1]]))
    config = osm_case(tmp_path,[f,coast])
    metadata = osm.build(config)
    assert metadata["feature_counts"]["mapped_polygon_features"] == 1
    assert metadata["feature_counts"]["unmapped_features"] == 1


def test_area_accounting_discards_only_zero_area_boundary_remnants():
    from shapely.geometry import GeometryCollection,LineString,MultiPolygon,Point
    cell = box(0,0,10,10)
    forest = MultiPolygon([box(1,1,3,3),box(-1,5,0,6)])
    assert forest.intersection(cell).geom_type == "GeometryCollection"
    mixed = GeometryCollection([box(1,1,3,3),LineString([(0,5),(0,6)]),Point(0,0)])
    assert osm._area_only(mixed).equals(box(1,1,3,3))
    assert osm._area_only(LineString([(0,5),(0,6)])).is_empty
    records = [(20,5,forest),(20,10,box(3,1,5,3)),(40,21,box(-1,0,0,10))]
    values,conflict = osm.fractions(cell,records,STRtree([r[2] for r in records]))
    assert values[4] == pytest.approx(.04)
    assert values[9] == pytest.approx(.04)
    assert values[20] == 0
    assert conflict == 0


def test_invalid_polygon_crs_and_disjoint_sources_rejected(tmp_path):
    bad = feature(4.9,51.9,5.1,52.1,dict(natural="water"))
    bad["geometry"]["coordinates"] = [[[4.9,51.9],[5.1,52.1],[4.9,52.1],[5.1,51.9],[4.9,51.9]]]
    config = osm_case(tmp_path,[bad])
    with pytest.raises(ValueError,match="Invalid OSM"):
        osm.build(config)
    config.osm.source.write_text(json.dumps(dict(type="FeatureCollection",crs={"name":"EPSG:3035"},features=[])))
    with pytest.raises(ValueError,match="crs"):
        osm.build(config)
    config.osm.source.write_text(json.dumps(dict(type="FeatureCollection",features=[feature(-80,10,-79,11,dict(natural="water"))])))
    with pytest.raises(ValueError,match="intersect"):
        osm.build(config)


def test_invalid_config_and_mapping(tmp_path):
    config = osm_case(tmp_path)
    config.source.write_text(config.source.read_text().replace('snapshot_date = "2026-12-16"','snapshot_date = "invalid"'))
    with pytest.raises(ConfigurationError):
        load_config(config.source)
    path = tmp_path/"bad.csv";path.write_text("key,value,modis_class,priority,basis\nlanduse,forest,99,1,invalid\n")
    with pytest.raises(ValueError,match="Invalid"):
        osm.load_mapping(path)


def test_cli_mismatched_converter_is_rejected(tmp_path):
    from wrf_era5_case.cli import _parser, _run
    config = osm_case(tmp_path)
    with pytest.raises(ValueError,match="Select"):
        _run(_parser().parse_args(["corine","build",str(config.source)]))


@pytest.mark.parametrize("water,lake,grass,crop,old_mask,expected",[
    (.44,0.,.30,.26,0,10),  # Largest single class is water, but most area is land.
    (.05,.40,.30,.25,0,10),
    (.30,.25,.25,.20,1,17), # Combine lake and ocean before the 50% decision.
    (.20,.35,.25,.20,1,21),
    (.50,0.,.50,0.,0,17),  # WRF preserves the prior mask on an exact 50/50 tie.
    (.50,0.,.50,0.,1,10),
    (.50,0.,.30,.20,1,17),
])
def test_surface_categories_match_real_water_threshold(water,lake,grass,crop,old_mask,expected):
    values = np.zeros((21,1,1),dtype="float32")
    values[[16,20,9,11],0,0] = [water,lake,grass,crop]
    dominant,mask = osm.surface_categories(values,np.array([[old_mask]]))
    assert dominant[0,0] == expected
    assert mask[0,0] == (expected not in (17,21))


def test_surface_threshold_uses_the_float32_values_written_to_wps():
    values = np.zeros((21,1,1),dtype="float64")
    values[16,0,0] = .500000005
    values[9,0,0] = 1-values[16,0,0]
    # Both round to .5 in the geogrid file: preserve the prior land mask.
    dominant,mask = osm.surface_categories(values,np.ones((1,1)))
    assert dominant[0,0] == 10
    assert mask[0,0] == 1


@pytest.mark.parametrize("temperature",[268.15,0.,147.,401.,float("nan")])
def test_initialization_guard_accepts_freezing_celsius_not_invalid_kelvin(tmp_path,temperature):
    config = osm_case(tmp_path)
    work = tmp_path/"wrf";work.mkdir()
    with netCDF4.Dataset(work/"wrfinput_d01","w") as data:
        for dim,size in (("Time",1),("soil_layers_stag",4),("south_north",1),("west_east",2)):
            data.createDimension(dim,size)
        data.createVariable("LANDMASK","f4",("Time","south_north","west_east"))[0] = [[0,1]]
        soil = data.createVariable("TSLB","f4",("Time","soil_layers_stag","south_north","west_east"))
        soil.units = "K"
        soil[0] = np.full((4,1,2),temperature)
        soil[0,:,0,0] = 0. # Unused water-soil placeholders are allowed.
    if temperature == 268.15:
        assert osm.check_initialization(config,work)["d01"]["land_columns"] == 1
    else:
        with pytest.raises(ValueError,match="land-soil"):
            osm.check_initialization(config,work)


def test_initialization_guard_rejects_wrong_units_and_masked_land_soil(tmp_path):
    config = osm_case(tmp_path)
    work = tmp_path/"wrf";work.mkdir()
    path = work/"wrfinput_d01"
    with netCDF4.Dataset(path,"w") as data:
        for dim,size in (("Time",1),("soil_layers_stag",4),("south_north",1),("west_east",1)):
            data.createDimension(dim,size)
        data.createVariable("LANDMASK","f4",("Time","south_north","west_east"))[:] = 1
        soil = data.createVariable("TSLB","f4",("Time","soil_layers_stag","south_north","west_east"),fill_value=-9999.)
        soil.units = "degC"
        soil[:] = 268.15
    with pytest.raises(ValueError,match="units must be Kelvin"):
        osm.check_initialization(config,work)
    with netCDF4.Dataset(path,"r+") as data:
        data["TSLB"].units = "K"
        data["TSLB"][0,3,0,0] = -9999.
    with pytest.raises(ValueError,match="land-soil"):
        osm.check_initialization(config,work)
