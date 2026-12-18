#!/usr/bin/env python3
"""Explicit, single-request OSM acceptance-test download; never used by run.

Install osm2geojson into this checkout's virtual environment first.
  .venv/bin/python -m pip install osm2geojson==0.3.2
  .venv/bin/python examples/fetch_osm_test_extract.py NEW_OUTPUT --download

The saved query covers only a small Dutch rectangle at the test's historical
date. No retries, background scraper or building query. Retain the raw response,
converter log, provenance and ODbL attribution. This is not an all-NL inventory.
"""
import argparse
from collections import Counter
from datetime import datetime, timezone
from importlib.metadata import version
import json
from pathlib import Path
import urllib.parse
import urllib.request
import urllib.error

import osm2geojson
from shapely.geometry import box, mapping, shape

from wrf_era5_case.corine import sha256

ENDPOINT = "https://overpass-api.de/api/interpreter"
BBOX = (52.10,4.40,52.45,4.95)  # South, west, north, east; inside the nested NL grid.
SNAPSHOT = "2025-01-10T00:00:00Z"


def main(output,download,endpoint=ENDPOINT):
    query = f'''[out:json][timeout:45][maxsize:134217728][date:"{SNAPSHOT}"];
(
  way["landuse"]({','.join(map(str,BBOX))});
  relation["landuse"]["type"="multipolygon"]({','.join(map(str,BBOX))});
  way["natural"]({','.join(map(str,BBOX))});
  relation["natural"]["type"="multipolygon"]({','.join(map(str,BBOX))});
);
out geom;
'''
    raw = output/"overpass.json"
    receipt = output/"download-receipt.json"
    if not raw.exists():
        if not download:
            raise ValueError("No cached response: pass --download explicitly to make ONE bounded request")
        output.mkdir(parents=True,exist_ok=True)
        (output/"query.overpassql").write_text(query)
        request = urllib.request.Request(endpoint,data=urllib.parse.urlencode(dict(data=query)).encode(),
            headers={"User-Agent":"WRF-landcover-acceptance-test/1.0 (https://github.com/adithyavemuri/wrf-era5-case)"})
        try:
            with urllib.request.urlopen(request,timeout=55) as response:
                payload = response.read(64*1024*1024+1)
                status = response.status
        except urllib.error.HTTPError as error:
            payload = error.read(64*1024*1024+1)
            status = error.code
        if len(payload)>64*1024*1024:
            raise ValueError("Response exceeds the bounded test's 64 MiB limit")
        raw.write_bytes(payload)
        receipt.write_text(json.dumps(dict(endpoint=endpoint,http_status=status,
            retrieved_utc=datetime.now(timezone.utc).isoformat(),
            query_sha256=sha256(output/"query.overpassql"),raw_sha256=sha256(raw)),indent=2)+"\n")
    elif (output/"query.overpassql").read_text() != query:
        raise ValueError("Cached query differs; choose another output directory")
    if (output/"landcover.geojson").exists():
        raise FileExistsError("Converted output already exists; preserve the frozen extract")
    if not receipt.is_file():
        raise ValueError("Cached response has no download receipt; preserve it and choose a new output directory")
    download_record = json.loads(receipt.read_text())
    if (download_record["endpoint"] != endpoint or download_record["raw_sha256"] != sha256(raw)
            or download_record["query_sha256"] != sha256(output/"query.overpassql")):
        raise ValueError("Cached response endpoint or hashes differ; choose a new output directory")
    if download_record["http_status"] != 200:
        raise ValueError(f"Overpass HTTP {download_record['http_status']}; response preserved in {raw}; no retries")
    try:
        data = json.loads(raw.read_text())
    except (UnicodeDecodeError,json.JSONDecodeError) as error:
        raise ValueError(f"Overpass returned non-JSON data; inspect {raw}; no synthetic substitute or retries") from error
    if data.get("remark") or not data.get("elements"):
        raise ValueError(f"Incomplete/empty Overpass response: {data.get('remark','no elements')}")
    converted = osm2geojson.json2geojson(data,filter_used_refs=True,log_level="WARNING",raise_on_failure=True)
    south,west,north,east = BBOX
    area = box(west,south,east,north)
    features,counts = [],Counter()
    for feature in converted["features"]:
        geometry = shape(feature["geometry"])
        if geometry.geom_type not in ("Polygon","MultiPolygon"):
            counts["non_polygon"] += 1
            continue
        if not geometry.is_valid:
            raise ValueError(f"Invalid source geometry: {feature.get('properties')}")
        geometry = geometry.intersection(area)
        if geometry.is_empty or geometry.area == 0:
            counts["outside_or_zero_area"] += 1
            continue
        if geometry.geom_type not in ("Polygon","MultiPolygon"):
            raise ValueError("Clipping produced mixed geometry; review rather than silently drop polygon pieces")
        feature["geometry"] = mapping(geometry)
        features.append(feature)
    if not features:
        raise ValueError("No valid polygons were converted")
    target = output/"landcover.geojson"
    target.write_text(json.dumps(dict(type="FeatureCollection",features=features),ensure_ascii=False)+"\n")
    record = dict(endpoint=endpoint,requested_snapshot_utc=SNAPSHOT,bbox_snwe=BBOX,
        retrieved_utc=download_record["retrieved_utc"],osm_base_timestamp=data.get("osm3s",{}).get("timestamp_osm_base"),
        raw_elements=len(data["elements"]),polygons=len(features),excluded=dict(counts),
        converter=dict(name="osm2geojson",version=version("osm2geojson")),
        attribution="© OpenStreetMap contributors; https://www.openstreetmap.org/copyright",
        licence="ODbL-1.0; https://opendatacommons.org/licenses/odbl/1-0/",
        query_sha256=sha256(output/"query.overpassql"),raw_sha256=sha256(raw),geojson_sha256=sha256(target),
        limitation="Bounded historical extract with explicit clipping, not complete NL coverage or independently verified land cover")
    (output/"extract-provenance.json").write_text(json.dumps(record,indent=2)+"\n")
    print(json.dumps(record,indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output",type=Path)
    parser.add_argument("--download",action="store_true",help="Explicitly authorize one bounded Overpass request if no raw cache exists")
    parser.add_argument("--endpoint",default=ENDPOINT,help="Explicit Overpass endpoint; no automatic mirror retries")
    args = parser.parse_args()
    main(args.output.resolve(),args.download,args.endpoint)
