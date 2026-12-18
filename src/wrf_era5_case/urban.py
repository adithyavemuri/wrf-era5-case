"""Building-geometry review products only; never inject incomplete urban inputs."""
import csv
import json
import math
from pathlib import Path
import re

from .corine import sha256
from .osm import polygon, projected_grid, read_features, tags


def height(properties,level_height_m=None):
    value = properties.get("height")
    if value is not None:
        match = re.fullmatch(r"\s*([0-9]+(?:\.[0-9]+)?)\s*(m|ft)?\s*",str(value))
        if not match:
            return None,"invalid_height"
        result = float(match[1])*(0.3048 if match[2] == "ft" else 1)
        return (result,"height_tag") if math.isfinite(result) and result > 0 else (None,"invalid_height")
    if level_height_m is not None and properties.get("building:levels") is not None:
        try:
            result = float(properties["building:levels"])*level_height_m
        except (ValueError,TypeError):
            return None,"invalid_levels"
        if math.isfinite(result) and result > 0:
            return result,"prescribed_level_height"
    return None,"missing_height"


def summarize(cell,records,tree):
    """Mapped footprint fraction is NOT total urban/impervious fraction."""
    from shapely.ops import unary_union
    areas,heights,inferred = [],[],0
    footprints = []
    for index in tree.query(cell):
        obj,h,kind = records[index]
        part = obj.intersection(cell)
        if part.area <= 0:
            continue
        footprints.append(part)
        if h is not None:
            areas.append(part.area);heights.append(h)
            inferred += kind == "prescribed_level_height"
    area = sum(p.area for p in footprints)
    if area-unary_union(footprints).area > max(1e-6,cell.area*1e-9):
        raise ValueError("Overlapping building footprints/parts would double-count area; review/deduplicate the input")
    known = sum(areas)
    mean = sum(a*h for a,h in zip(areas,heights))/known if known else None
    std = math.sqrt(sum(a*(h-mean)**2 for a,h in zip(areas,heights))/known) if known else None
    return dict(mapped_buildings=len(footprints),mapped_footprint_fraction=area/cell.area,
        height_known_footprint_fraction=known/area if area else None,
        footprint_area_weighted_height_m=mean,footprint_area_weighted_height_std_m=std,
        minimum_height_m=min(heights) if heights else None,maximum_height_m=max(heights) if heights else None,
        buildings_with_prescribed_level_height=inferred)


def prepare(config,directory):
    """Export metrics against real geogrid cells; leave all NetCDF inputs alone."""
    from shapely.strtree import STRtree
    option = config.urban_morphology
    if option is None:
        raise ValueError("Select urban_morphology.enabled=true first")
    directory = Path(directory)
    output = directory/"urban-morphology"
    if output.exists():
        raise RuntimeError("Urban morphology output already exists; preserve it and use a new directory")
    buildings,counts = [],{}
    for feature in read_features(option.source):
        properties = tags(feature)
        if properties.get("building", "no") == "no" or properties.get("building:part", "no") != "no":
            continue
        obj = polygon(feature)
        if obj is None:
            continue
        h,kind = height(properties,option.level_height_m)
        counts[kind] = counts.get(kind,0)+1
        buildings.append((feature["geometry"],h,kind))
    if not buildings:
        raise ValueError("No valid whole-building footprints found; building parts are not automatically merged")
    paths = sorted(directory.glob("geo_em.d??.nc"))
    if {p.name for p in paths} != {f"geo_em.{d.name}.nc" for d in config.domains}:
        raise ValueError("Urban morphology needs geogrid outputs for exactly the configured domains")
    rows = []
    for path in paths:
        cells,project,crs = projected_grid(path)
        records = [(project(g),h,kind) for g,h,kind in buildings]
        tree = STRtree([r[0] for r in records])
        for j,i,cell in cells:
            result = summarize(cell,records,tree)
            if result["mapped_buildings"]:
                rows.append(dict(domain=path.name.split(".")[1],j=j+1,i=i+1,cell_area_m2=cell.area,**result))
    if not rows:
        raise ValueError("No building footprints overlap the configured domains")
    output.mkdir()
    with (output/"building-metrics.csv").open("w",newline="") as stream:
        writer = csv.DictWriter(stream,fieldnames=list(rows[0]));writer.writeheader();writer.writerows(rows)
    record = dict(status="REVIEW_ONLY_NOT_WRF_URBAN_INPUT",source=dict(path=str(option.source),sha256=sha256(option.source)),
        snapshot_date=option.snapshot_date,citation=option.citation,prescribed_level_height_m=option.level_height_m,
        configuration_sha256=sha256(config.source),height_sources=counts,
        geography_sha256={p.name:sha256(p) for p in paths},output_sha256=sha256(output/"building-metrics.csv"),
        attribution="© OpenStreetMap contributors; https://www.openstreetmap.org/copyright",
        limitations=["Counts and area represent mapped buildings, not verified completeness or survey accuracy.",
            "Mapped footprint fraction is not FRC_URB2D; roofs alone omit streets and other impervious surfaces.",
            "Height tags are reported, not independently measured; levels conversion is optional and explicitly prescribed.",
            "Street widths/orientations, frontal-area conventions, height-bin definitions, materials and energy parameters still need a reviewed urban-model adapter.",
            "No URB_PARAM, roughness/displacement, WRF equations or namelist switches were modified."])
    (output/"review.json").write_text(json.dumps(record,indent=2)+"\n")
    return record
