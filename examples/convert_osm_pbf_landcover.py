#!/usr/bin/env python3
"""Convert local Geofabrik OSM PBF areas for the real land-cover test.

Install osmium==4.4.0 in this project's virtual environment. This example does
not download anything. Supply downloaded regional PBF files and a NEW output
directory. It assembles closed ways/multipolygons, preserves source IDs/tags,
and keeps only selectors recognized by the unchanged package crosswalk.
Invalid assembled geometries are quarantined, not repaired or rasterized.
Inspect conversion.json and rejected.json before using landcover.geojson.
"""
import argparse
from collections import Counter
from datetime import datetime, timezone
from importlib.metadata import version
import json
from pathlib import Path

import osmium
from shapely.geometry import shape

from wrf_era5_case.corine import sha256
from wrf_era5_case.osm import load_mapping


def convert(paths,output):
    output.mkdir(parents=True,exist_ok=False)
    crosswalk = Path(__file__).resolve().parents[1]/"src/wrf_era5_case/data/osm-modis.csv"
    rules = load_mapping(crosswalk)
    factory = osmium.geom.GeoJSONFactory()
    features, rejected, inputs = {},[],[]
    counts = Counter()
    for path in paths:
        reader = osmium.io.Reader(str(path),osmium.osm.NOTHING)
        timestamp = reader.header().get("osmosis_replication_timestamp")
        reader.close()
        if not timestamp:
            raise ValueError(f"Snapshot timestamp missing in {path}")
        inputs.append(dict(file=str(path),sha256=sha256(path),snapshot_utc=timestamp,
            url=f"https://download.geofabrik.de/europe/netherlands/{path.name}"))
        for area in osmium.FileProcessor(str(path)).with_areas().with_filter(osmium.filter.KeyFilter("landuse","natural","waterway")):
            if not area.is_area():
                continue
            tags = dict(area.tags)
            if not any((key,value) in rules for key,value in tags.items()):
                counts["unmapped_areas"] += 1
                continue
            identity = f"{'way' if area.from_way() else 'relation'}/{area.orig_id()}"
            try:
                geometry = json.loads(factory.create_multipolygon(area))
                polygon = shape(geometry)
                if polygon.is_empty or not polygon.is_valid:
                    raise ValueError("Invalid or empty assembled polygon")
            except (RuntimeError,ValueError) as error:
                rejected.append(dict(osm_id=identity,source=path.name,reason=str(error)))
                continue
            feature = dict(type="Feature",id=identity,properties=dict(osm_id=identity,tags=tags),geometry=geometry)
            if identity in features:
                previous = features[identity]
                if previous["properties"] != feature["properties"] or not shape(previous["geometry"]).equals(polygon):
                    raise ValueError(f"Conflicting regional versions of {identity}; review before merging")
                counts["duplicate_areas"] += 1
            else:
                features[identity] = feature
        print(f"Read {path.name}: {len(features)} unique mapped areas",flush=True)
    if not features:
        raise ValueError("No valid mapped land-cover polygons")
    target = output/"landcover.geojson"
    target.write_text(json.dumps(dict(type="FeatureCollection",features=list(features.values())))+"\n")
    (output/"rejected.json").write_text(json.dumps(rejected,indent=2)+"\n")
    record = dict(inputs=inputs,converted_utc=datetime.now(timezone.utc).isoformat(),
        converter=dict(name="osmium",version=version("osmium")),features=len(features),
        counts=dict(counts),quarantined=len(rejected),crosswalk_sha256=sha256(crosswalk),
        assembly_limit="Counts cover areas emitted by libosmium; unassemblable source geometries may be omitted by its area assembler. Not an exhaustive completeness audit.",
        geojson_sha256=sha256(target),attribution="© OpenStreetMap contributors; Geofabrik extract; https://www.openstreetmap.org/copyright",
        licence="ODbL-1.0; https://opendatacommons.org/licenses/odbl/1-0/",
        scope="Valid mapped areas in the supplied provincial extracts only; unmapped/missing/invalid areas retain baseline geography. No building or street export, no geometry repair, no claim of surveyed accuracy.")
    (output/"conversion.json").write_text(json.dumps(record,indent=2)+"\n")
    print(json.dumps(record,indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output",type=Path)
    parser.add_argument("pbf",nargs="+",type=Path)
    args = parser.parse_args()
    convert([p.resolve(strict=True) for p in args.pbf],args.output.resolve())
