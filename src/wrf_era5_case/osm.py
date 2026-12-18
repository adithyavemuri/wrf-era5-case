"""Offline OSM polygon overlay, retaining baseline fractions in unmapped areas."""
from __future__ import annotations

from collections import Counter, defaultdict
import csv
import hashlib
from importlib.resources import files
import json
import math
from pathlib import Path
import shutil
import tempfile

from .corine import sha256
from .domain import era5_area


def mapping_path(config):
    return config.osm.mapping_file or Path(str(files("wrf_era5_case").joinpath("data", "osm-modis.csv")))


def load_mapping(path):
    rules = {}
    with path.open(newline="") as stream:
        reader = csv.DictReader(stream)
        if not {"key", "value", "modis_class", "priority", "basis"}.issubset(reader.fieldnames or []):
            raise ValueError("OSM mapping CSV needs key, value, modis_class, priority and basis columns")
        for row in reader:
            selector = (row["key"].strip(), row["value"].strip())
            target, priority = int(row["modis_class"]), int(row["priority"])
            if not all(selector) or selector in rules or target not in {*range(1,18), 21} or not row["basis"].strip():
                raise ValueError(f"Invalid or duplicate OSM mapping rule: {selector}")
            rules[selector] = (priority,target)
    if not rules:
        raise ValueError("OSM mapping has no rules")
    return rules


def read_features(path):
    data = json.loads(path.read_text())
    if not isinstance(data,dict) or data.get("type") != "FeatureCollection" or not isinstance(data.get("features"),list):
        raise ValueError("OSM source must be a GeoJSON FeatureCollection with longitude/latitude coordinates")
    if data.get("crs") is not None:
        raise ValueError("Export RFC 7946 longitude/latitude GeoJSON without a legacy crs member")
    if any(not isinstance(f,dict) or f.get("type") != "Feature" for f in data["features"]):
        raise ValueError("Every GeoJSON feature must be a Feature object")
    return data["features"]


def tags(feature):
    properties = feature.get("properties") or {}
    if not isinstance(properties,dict) or not isinstance(properties.get("tags",{}),dict):
        raise ValueError("OSM properties and properties.tags must be objects")
    nested = properties.get("tags",{})
    if any(properties[key] != nested[key] for key in nested.keys() & properties.keys()):
        raise ValueError("Conflicting flat/nested OSM tags")
    return dict(properties,**nested)


def polygon(feature):
    from shapely.geometry import shape
    geometry = feature.get("geometry") or {}
    if geometry.get("type") not in {"Polygon","MultiPolygon"}:
        return None
    obj = shape(geometry)
    if obj.is_empty or not obj.is_valid or not all(math.isfinite(v) for v in obj.bounds):
        raise ValueError(f"Invalid OSM polygon {feature.get('id','')}; review the source, not automatically repaired")
    west,south,east,north = obj.bounds
    if not (-180 <= west <= east <= 180 and -90 <= south <= north <= 90) or east-west > 180:
        raise ValueError("OSM geometry must be regional longitude/latitude; reproject/split the source")
    return obj


def _request(config):
    if config.land_cover != "osm" or config.osm is None:
        raise ValueError("Select geodata.land_cover='osm' first")
    option = config.osm
    return dict(schema_version=1,mode="osm",handoff="fractional-geogrid-overlay-v2",
                source=dict(path=str(option.source),sha256=sha256(option.source)),
                mapping=dict(path=str(mapping_path(config)),sha256=sha256(mapping_path(config))),
                settings=dict(area_nwse=list(era5_area(config)),snapshot_date=option.snapshot_date,citation=option.citation))


def _identity(request):
    return hashlib.sha256(json.dumps(request,sort_keys=True).encode()).hexdigest()


def prepared(config):
    request = _request(config)
    root = config.osm.directory/_identity(request)
    marker = root/"osm-manifest.json"
    if not marker.is_file():
        raise RuntimeError("OSM polygons are not prepared; run 'wrf-era5-case osm build CASE.toml'")
    metadata = json.loads(marker.read_text())
    if any(metadata.get(key) != value for key,value in request.items()):
        raise RuntimeError("OSM cache metadata changed; preserve it and use a new directory")
    for name,expected in metadata["outputs"].items():
        if Path(name).name != name or sha256(root/name) != expected:
            raise RuntimeError(f"OSM cache file changed: {name}; use a new directory")
    return metadata


def build(config):
    request = _request(config)
    root = config.osm.directory/_identity(request)
    if root.exists():
        return prepared(config)
    try:
        from shapely.geometry import box
    except ImportError as error:
        raise RuntimeError("Install optional dependencies: python -m pip install -e '.[osm]'") from error
    rules = load_mapping(mapping_path(config))
    features = read_features(config.osm.source)
    north,west,south,east = request["settings"]["area_nwse"]
    area = box(west,south,east,north)
    selected,counts = [],Counter(input_features=len(features))
    for feature in features:
        properties = tags(feature)
        candidates = [rule for (key,value),rule in rules.items() if properties.get(key) == value]
        if not candidates:
            counts["unmapped_features"] += 1
            continue
        priority = max(p for p,_ in candidates)
        targets = {v for p,v in candidates if p == priority}
        if len(targets) != 1:
            counts["ambiguous_tag_features"] += 1
            continue
        obj = polygon(feature)
        if obj is None:
            counts["non_polygon_features"] += 1
            continue
        if not obj.intersects(area):
            counts["outside_area_features"] += 1
            continue
        selected.append(dict(type="Feature",geometry=feature["geometry"],
                             properties=dict(priority=priority,modis_class=targets.pop())))
    if not selected:
        raise ValueError("No mapped OSM polygons intersect the requested area; missing data are not ocean")
    config.osm.directory.mkdir(parents=True,exist_ok=True)
    staging = Path(tempfile.mkdtemp(prefix=".osm-",dir=config.osm.directory))
    try:
        output = staging/"polygons.geojson"
        output.write_text(json.dumps(dict(type="FeatureCollection",features=selected),sort_keys=True)+"\n")
        counts["mapped_polygon_features"] = len(selected)
        metadata = dict(request,request_sha256=_identity(request),geogrid_directory=str(root),feature_counts=dict(counts),
                        attribution="© OpenStreetMap contributors; https://www.openstreetmap.org/copyright",
                        data_license="ODbL-1.0; https://opendatacommons.org/licenses/odbl/1-0/",
                        missing_policy="Unmapped or conflicting areas retain baseline MODIS fractions; no ocean inferred from coastline lines",
                        outputs={output.name:sha256(output)})
        (staging/"osm-manifest.json").write_text(json.dumps(metadata,indent=2,sort_keys=True)+"\n")
        staging.rename(root)
    except Exception:
        shutil.rmtree(staging)
        raise
    return metadata


def _area_only(obj):
    """Keep polygon interiors for area accounting; boundary lines have no area.

    Clipping a valid multipolygon can yield a heterogeneous collection when
    another part only touches the cell. Do not feed those zero-area remnants
    into subsequent polygon overlays. This is not geometry repair or snapping.
    """
    from shapely.geometry import Polygon
    from shapely.ops import unary_union
    if obj.geom_type in {"Polygon","MultiPolygon"}:
        return obj
    if obj.geom_type == "GeometryCollection":
        return unary_union([_area_only(part) for part in obj.geoms if part.area>0])
    return Polygon()


def fractions(cell, records, tree):
    """Area in each class, resolving higher priority first; conflicts stay gaps."""
    import numpy as np
    from shapely.ops import unary_union
    groups = defaultdict(lambda: defaultdict(list))
    for index in tree.query(cell):
        priority,target,obj = records[index]
        clipped = _area_only(obj.intersection(cell))
        if not clipped.is_empty:
            groups[priority][target].append(clipped)
    covered = cell.difference(cell)
    result = np.zeros(21)
    conflict_area = 0.0
    for priority in sorted(groups,reverse=True):
        layers = {k:_area_only(unary_union(v).difference(covered)) for k,v in groups[priority].items()}
        conflict = cell.difference(cell)
        values = list(layers.values())
        for index,a in enumerate(values):
            for b in values[index+1:]:
                conflict = conflict.union(_area_only(a.intersection(b)))
        conflict_area += conflict.area
        for target,obj in layers.items():
            result[target-1] += (obj.area if conflict.is_empty else obj.difference(conflict).area)/cell.area
        covered = covered.union(unary_union(values))
    return result,conflict_area/cell.area


def projected_grid(path):
    """Use actual geogrid corners and local equal-area metres, not lon/lat area."""
    import numpy as np
    from netCDF4 import Dataset
    from rasterio.warp import transform_geom
    from shapely.geometry import shape
    with Dataset(path) as data:
        lon,lat = np.asarray(data["XLONG_C"][0]),np.asarray(data["XLAT_C"][0])
    if not np.isfinite(lon).all() or not np.isfinite(lat).all() or np.ptp(lon) > 180:
        raise ValueError("Invalid or dateline-spanning geogrid corners")
    crs = f"+proj=laea +lat_0={float(lat.mean())} +lon_0={float(lon.mean())} +datum=WGS84 +units=m +no_defs"
    def project(geometry):
        return shape(transform_geom("EPSG:4326",crs,geometry))
    cells = []
    for j in range(lat.shape[0]-1):
        for i in range(lat.shape[1]-1):
            points = [[float(lon[y,x]),float(lat[y,x])] for y,x in ((j,i),(j,i+1),(j+1,i+1),(j+1,i),(j,i))]
            cell = project(dict(type="Polygon",coordinates=[points]))
            if not cell.is_valid or cell.area <= 0:
                raise ValueError("Invalid geogrid cell polygon")
            cells.append((j,i,cell))
    return cells,project,crs


def surface_categories(fractions,previous_mask):
    """WRF real's combined water threshold and 50/50 ties, not category argmax.

    See module_initialize_real.F (lake merging) and module_soil_pre.F,
    process_percent_cat_new. Retain the larger water component's lake/ocean
    identity in geogrid; real combines those components before classification.
    Use the float32 fractions written to geogrid, including at the threshold.
    """
    import numpy as np
    values = np.asarray(fractions,dtype="float32")
    water = values[16]+values[20]
    land = values.copy()
    land[[16,20]] = 0
    dominant = land.argmax(axis=0)+1
    wet = (water>.5) | ((water==.5) & ((land.max(axis=0)<.5) | (previous_mask<.5)))
    dominant[wet] = np.where(values[20]>values[16],21,17)[wet]
    return dominant,(~wet).astype("float32")


def check_initialization(config,directory):
    """Reject invalid active-land soil before WRF; never fill or clip inputs.

    Apply real.exe's broad 170–400 K sanity bounds to every soil layer, rather
    than just its upper layer. Frozen soil, e.g. 268 K, passes. Water-column
    placeholders are inactive and excluded. This is not weather validation.
    """
    import numpy as np
    from netCDF4 import Dataset
    result = {}
    for domain in config.domains:
        path = Path(directory)/f"wrfinput_{domain.name}"
        with Dataset(path) as data:
            if getattr(data["TSLB"],"units","").strip().lower() not in {"k","kelvin"}:
                raise ValueError(f"{path.name}: land-soil temperature units must be Kelvin")
            soil = np.ma.filled(data["TSLB"][0],np.nan)
            mask = np.ma.filled(data["LANDMASK"][0],np.nan)
            if not np.isfinite(mask).all():
                raise ValueError(f"{path.name}: invalid land-soil mask")
            land = mask>.5
            bad = land & ((~np.isfinite(soil)) | (soil<170) | (soil>400)).any(axis=0)
            if bad.any():
                y,x = np.argwhere(bad)[0]
                raise ValueError(f"{path.name}: invalid land-soil initialization in {int(bad.sum())} columns; "
                                 f"first zero-based y={y}, x={x}, TSLB={soil[:,y,x].tolist()} K; "
                                 "require finite 170–400 K in every active soil layer; no automatic repair")
            result[domain.name] = dict(land_columns=int(land.sum()),status="PASS_SOIL_SANITY")
    return result


def apply(config,directory):
    """Apply once between geogrid and metgrid; preserve baseline NetCDFs."""
    import numpy as np
    from netCDF4 import Dataset
    from shapely.strtree import STRtree
    metadata = prepared(config)
    directory = Path(directory)
    paths = sorted(directory.glob("geo_em.d??.nc"))
    expected = {f"geo_em.{d.name}.nc" for d in config.domains}
    if {p.name for p in paths} != expected:
        raise ValueError("OSM overlay needs geogrid output for exactly the configured domains")
    marker = directory/"osm-overlay.json"
    if marker.exists():
        record = json.loads(marker.read_text())
        if record["request_sha256"] != metadata["request_sha256"] or set(record["outputs"]) != expected or any(sha256(directory/n) != h for n,h in record["outputs"].items()):
            raise RuntimeError("OSM applied outputs/inputs changed; select a new run directory")
        return record
    record = dict(request_sha256=metadata["request_sha256"],domains={},outputs={},attribution=metadata["attribution"])
    features = read_features(Path(metadata["geogrid_directory"])/"polygons.geojson")
    baseline = directory/"osm-baseline"
    if baseline.exists():
        raise RuntimeError("OSM baseline already exists without a completed overlay; inspect interrupted work and use a new run directory")
    baseline.mkdir()
    for path in paths:
        cells,project,crs = projected_grid(path)
        records = [(f["properties"]["priority"],f["properties"]["modis_class"],project(f["geometry"])) for f in features]
        tree = STRtree([r[2] for r in records])
        with Dataset(path) as source:
            if source.MMINLU.strip() != "MODIFIED_IGBP_MODIS_NOAH" or source["LANDUSEF"].shape[1] != 21:
                raise ValueError("OSM overlay requires existing 21-category MODIS/Noah geography")
            original = np.asarray(source["LANDUSEF"][0],dtype="float64")
            old_dominant = np.asarray(source["LU_INDEX"][0]).copy()
            old_mask = np.asarray(source["LANDMASK"][0]).copy()
        if not np.isfinite(original).all() or original.min() < -1e-6 or np.max(np.abs(original.sum(axis=0)-1)) > 1e-5:
            raise ValueError("Baseline land-cover fractions are invalid")
        result = original.copy()
        coverage = np.zeros(original.shape[1:])
        conflicts = np.zeros_like(coverage)
        for j,i,cell in cells:
            mapped,conflict = fractions(cell,records,tree)
            fraction = float(mapped.sum())
            if fraction > 1+1e-8:
                raise ValueError("OSM polygon fractions exceed one")
            fraction = min(fraction,1.0)
            if fraction > 0:
                result[:,j,i] = mapped + (1-fraction)*original[:,j,i]
            coverage[j,i],conflicts[j,i] = fraction,conflict
        if np.max(np.abs(result.sum(axis=0)-1)) > 1e-5 or result.min() < -1e-6:
            raise ValueError("OSM overlay fractions are invalid")
        shutil.copy2(path,baseline/path.name)
        temporary = path.with_suffix(".osm-tmp.nc")
        shutil.copy2(path,temporary)
        with Dataset(temporary,"r+") as target:
            target["LANDUSEF"][0] = result
            dominant,mask = surface_categories(result,old_mask)
            mapped = coverage > 0
            old_dominant[mapped] = dominant[mapped]
            old_mask[mapped] = mask[mapped]
            target["LU_INDEX"][0] = old_dominant
            target["LANDMASK"][0] = old_mask
            for name,values in (("OSM_COVERAGE",coverage),("OSM_CONFLICT",conflicts)):
                item = target.createVariable(name,"f4",target["LU_INDEX"].dimensions)
                item[0] = values
                # WPS's NetCDF reader requires these, including on extra QA fields.
                item.FieldType = np.int32(104)
                item.MemoryOrder = "XY "
                item.stagger = "M"
                item.sr_x = np.int32(1)
                item.sr_y = np.int32(1)
                item.units = "1"
                item.description = "Mapped OSM area fraction" if name == "OSM_COVERAGE" else "Conflicting OSM area fraction retained from MODIS"
            target.OSM_REQUEST_SHA256 = metadata["request_sha256"]
            target.OSM_ATTRIBUTION = metadata["attribution"]
        temporary.replace(path)
        record["domains"][path.name] = dict(mapped_cells=int((coverage>0).sum()),conflict_cells=int((conflicts>0).sum()),
            unchanged_cells=int((coverage==0).sum()),max_mapped_fraction=float(coverage.max()),area_crs=crs,
            baseline_sha256=sha256(baseline/path.name),fractions_sum_max_error=float(np.max(np.abs(result.sum(axis=0)-1))))
        record["outputs"][path.name] = sha256(path)
    marker.write_text(json.dumps(record,indent=2,sort_keys=True)+"\n")
    return record
