# Optional OpenStreetMap land cover and building review

**Experimental; the original real-case acceptance failed.** The first NL test
had 10 d01 and 53 d02 invalid active-land soil columns per closure. Its results
remain failure evidence, not physical OSM sensitivity. The cause was a mismatch
between this overlay's category-argmax mask and WRF's combined-water threshold,
followed by a sign error in the upstream WRF soil fallback. Version 2 corrects
the overlay mask; the separate WRF-Research fix corrects the fallback arithmetic.
Neither change fills, clips or substitutes arbitrary soil temperatures.

The v2 overlay combines ocean/lake fractions for the 50% water decision and
matches `process_percent_cat_new`'s exact-tie rules. It selects the largest land
class for land cells and preserves lake/ocean identity for water cells. The
fractional input itself is unchanged. Old v1 caches/runs must not be reused:
prepare a new case and run ID. See [the acceptance record](VALIDATION.md).

Before integrating an OSM case, check every active soil layer:

```bash
wrf-era5-case osm check-initialization CASE.toml /path/to/run/wrf
```

This read-only check requires Kelvin units and finite 170–400 K values on land,
using WRF's broad initialization sanity bounds, not a local climatological
threshold. −5 °C (268.15 K) passes. Inactive water-soil placeholders are excluded.
WRF-Forge invokes it after real.exe and before wrf.exe, including reused inputs.
Passing it is not validation of the crosswalk, vegetation, soils or weather.

Default cases are unchanged. `geodata.land_cover="osm"` uses a **saved local
GeoJSON extract** to refine existing MODIS/Noah land-cover fractions. CORINE is
an independent alternative; stacking OSM on CORINE is not implemented. Neither
option changes WRF source or requires recompilation.

## What you need

Install only in your project virtual environment:

```bash
.venv/bin/python -m pip install -e '.[osm]'
```

Obtain a regional land-cover extract from OpenStreetMap or an identified
provider, then export **RFC 7946 longitude/latitude GeoJSON** with original tags.
[Overpass Turbo](https://overpass-turbo.eu/) offers GeoJSON export for bounded
queries; [Geofabrik](https://download.geofabrik.de/europe.html) offers larger
regional extracts, which need GIS conversion first. Normal case preparation
does not download either, issue background queries or run agent-reach. Respect provider
usage limits; do not request all European buildings from a public Overpass
instance. Preserve the extract date, provider URL, query/selection and licence.

For saved regional Geofabrik PBF files, a separate local conversion example is
available; the main `osm build` input remains GeoJSON:

```bash
.venv/bin/python -m pip install osmium==4.4.0
.venv/bin/python examples/convert_osm_pbf_landcover.py generated/NEW-conversion \
  /path/to/region-250101.osm.pbf /path/to/other-region-250101.osm.pbf
```

The example assembles closed ways and multipolygon relations using pyosmium,
keeps unchanged crosswalk-recognized tags and original OSM IDs, and deduplicates
identical regional copies. Conflicting copies stop conversion. Invalid assembled
areas are listed in `rejected.json`, never repaired. They are excluded and their
unmapped portions retain baseline geography. Inspect that list before use.
Those counts concern emitted areas: the underlying assembler can also omit
unassemblable geometries. This is not an exhaustive audit of every source way.
`conversion.json` records PBF header snapshot timestamps, source URLs/hashes,
converter version, mapping hash and output hash. Provincial extracts are not a
complete land-cover inventory or proof of polygon accuracy. Retain ODbL attribution.

For the small historical NL acceptance-test rectangle only, there is an
**explicit, opt-in** downloader. This is separate from case preparation and
never runs automatically:

```bash
.venv/bin/python -m pip install osm2geojson==0.3.2
.venv/bin/python examples/fetch_osm_test_extract.py generated/NEW-osm-extract --download
```

Read the saved query: it requests landuse/natural ways and multipolygon relations
within 52.10–52.45 N, 4.40–4.95 E at 2025-01-10 00:00 UTC, not all NL.
It clips valid polygon geometries to this rectangle without repairing them.
The provider must support historical/attic queries. `--endpoint URL` selects a
provider explicitly; there is no automatic mirror loop or retry. Raw responses,
the query and a download receipt are preserved, including HTTP errors. HTML
error pages cannot become a successful extract. Valid conversions also retain
source IDs/tags, excluded-feature counts, hashes, converter version and ODbL
attribution. Existing converted outputs are never overwritten. Downloading and
conversion do not verify land-cover accuracy or completeness.

The first bounded requests attempted on 17 December 2026 failed (HTTP 502, an internal
Overpass database error, and a timed-out GET). **No usable real extract or paired
SMS/NCAR weather run resulted from Overpass.** The subsequent real-case test uses
archived Geofabrik provincial PBF extracts, not synthetic fixtures or observations.
See [the acceptance record](VALIDATION.md).

Input must be a `FeatureCollection` containing valid Polygon/MultiPolygon
geometries, including correctly assembled relation holes. Tags may be flat
properties or nested under `properties.tags`. Raw `.osm.pbf`, raw Overpass JSON,
projected GeoJSON, screenshots and RGB map tiles are **not accepted**. The
converter does not assemble relation member ways or repair invalid polygons.
Use regional files: GeoJSON is loaded into memory and spatially indexed.
Detailed provincial inputs can contain hundreds of thousands of polygons even
for a coarse WPS grid. Exact polygon overlays can take minutes per domain;
the shared cache stores prepared polygons, not a cross-run remapped-grid cache.
Completed overlays are reused only within their verified WPS run directory.

The [editable example](../examples/netherlands-osm.toml) contains the full case.
Merge these entries into existing tables, rather than duplicate TOML headers:

```toml
[geodata]
profile = "low"
directory = "../data/WPS_GEOG"
land_cover = "osm"

[geodata.osm]
source = "../data/OSM/landcover.geojson"
directory = "../data/OSM/prepared"
snapshot_date = "2026-12-16" # Replace with the actual date.
citation = "Provider URL, extract/query description; OpenStreetMap contributors"
# mapping_file = "my-reviewed-osm-modis.csv"
```

Paths are TOML-relative. Date/citation are declarations, not independently
verified data history. An OSM snapshot retrieved now is not automatically
representative of a historical hindcast. Compare epochs explicitly.

## Mapping and fractional overlay

Review the [tag crosswalk](../src/wrf_era5_case/data/osm-modis.csv). These are
**documented engineering proxies, not an official or validated universal
OSM-to-MODIS classification**. Forest/wood maps to mixed forest because those
tags alone do not establish leaf type. Residential/industrial/commercial areas
map to urban land use, not measured impervious fraction. Water polygons map to
the inland-water proxy; review coastal classification. Coastline lines do not
define an ocean polygon and are never interpreted as such. Building footprints
alone are not converted into urban land-cover patches.

1. Prepare validated, hash-addressed tagged polygons.
2. Run ordinary WPS geogrid using the selected mandatory geodata profile.
3. Before metgrid, intersect the mapped polygons with **actual geogrid cell
   corners**, in a domain-centred WGS84 Lambert azimuthal equal-area projection.
4. Blend the mapped area fractions with the remaining baseline fractions:

   `new_fraction[k] = mapped_area[k] / cell_area + (1 - mapped_fraction) * baseline_fraction[k]`

This assumes the baseline class mixture applies uniformly over the unmapped
remainder. It does not reconstruct the exact subcell locations of the original
MODIS classes. Areas use straight-edge polygon intersections in the local
equal-area projection, not a globe-spanning geodesic remapper.

Higher CSV priority wins overlaps. Same-class polygons are unioned, not counted
twice. Equal-priority disagreements retain the baseline over the conflicting
area, even if a lower-priority polygon covers it. Results do not depend on
feature order. Invalid geometry fails; unknown tags stay unmapped. No usable
polygons in the requested area fails instead of claiming OSM was applied.

Polygon intersections can also leave boundary-only lines or points. These have
zero area and are excluded from subsequent area-accounting overlays, including
equal-priority conflict construction; polygon interiors are retained. This is
not snapping, buffering or geometry repair. The real provincial input exposed
a GEOS mixed-dimension difference failure that the small fixture did not.
See Shapely's [set-theoretic methods](https://shapely.readthedocs.io/en/2.1.2/manual.html#set-theoretic-methods).

This **does not use WPS dataset priority as a subcell blender**: that could let
a small mapped patch replace an entire grid point's category mixture. There
is no OSM binary tile resolution setting; polygon intersections are used directly.

Only `LANDUSEF`, WRF-consistent `LU_INDEX` and corresponding `LANDMASK` are changed.
Terrain, soils, LAI, green fraction, albedo climatology and WRF parameter tables
are unchanged and can be inconsistent with changed cover. Model resolution is
unchanged. No urban canopy or building drag is automatically activated.

## Run it

From wrf-era5-case:

```bash
.venv/bin/wrf-era5-case plan examples/netherlands-osm.toml
.venv/bin/wrf-era5-case check examples/netherlands-osm.toml
.venv/bin/wrf-era5-case osm build examples/netherlands-osm.toml
.venv/bin/wrf-era5-case osm status examples/netherlands-osm.toml
.venv/bin/wrf-era5-case prepare examples/netherlands-osm.toml
```

With standalone WPS, run geogrid normally and then:

```bash
.venv/bin/wrf-era5-case osm apply examples/netherlands-osm.toml /path/to/NEW/WPS-run
# Now run ungrib/metgrid, real and WRF normally.
```

With WRF-Forge, `./bootstrap.sh --osm` installs this extra. Its ordinary
`wrf-forge run CASE.toml --run-id NEW_ID` applies the overlay automatically
between geogrid and metgrid. No manual agent step is required.

Each run keeps original geography in `wps/osm-baseline/`, the modified
`geo_em.d??.nc`, and `wps/osm-overlay.json` with source identity and output hashes.
`OSM_COVERAGE` and `OSM_CONFLICT` in geo_em record mapped and conflicting area
fractions. They are QA fields; not promised to propagate into wrfout. The shared
cache retains selected polygons, source/mapping hashes and attribution.
Tampered outputs or switching input modes cannot silently reuse old WPS files.
An interrupted overlay must be inspected and rerun in a new directory.

## Repeat the offline executable check

Activate your existing WPS build environment, then run from this checkout:

```bash
.venv/bin/python examples/test_osm_geogrid.py \
  /path/to/WPS /path/to/WPS_GEOG_ROOT generated/NEW-landcover-check \
  --intermediates /path/to/existing/WPS-run
```

This uses **synthetic, labelled polygons** with actual nested geogrid/metgrid
executables. The optional intermediates directory must contain the existing
`ERA5:2025-01-10_00` and `_01` files. It checks mapped/unmapped cells, fractional
normalization, unchanged unrelated fields, metgrid propagation and finite data.
Building review is disabled by default; `--building-review` opts into that
separate fixture. Neither mode exports WRF urban parameters or runs real/WRF.

## Optional urban-morphology review: implemented boundary

Set `[urban_morphology] enabled=true` in the example and supply **whole-building
footprints** with tags. Run:

```bash
.venv/bin/wrf-era5-case urban-morphology CASE.toml /path/to/WPS-run
```

Forge generates the same review after geogrid when enabled. It writes
`urban-morphology/building-metrics.csv` and `review.json`, separately from model
inputs. Per-cell output includes mapped footprint fraction, fraction of mapped
footprint area with heights, area-weighted mean/standard deviation, min/max
height and counts. Grid indices are one-based. Building crossings are weighted
by their intersection area. Parent and nested counts overlap; do not add them.

For footprint areas `a_i` and known above-ground heights `h_i`:

- `mean = sum(a_i * h_i) / sum(a_i)` over known heights.
- `std = sqrt(sum(a_i * (h_i - mean)^2) / sum(a_i))`, a population spread.
- `mapped_footprint_fraction = union(footprints intersect cell).area / cell.area`.

Unknown height is missing, never zero. OSM `height` tags accept metres or
explicit `ft`. They are reported values, not independently surveyed heights.
`building:levels` is used **only if you explicitly prescribe `level_height_m`**;
such heights are labelled inferred. Invalid explicit heights are not silently
replaced by level estimates. Absolute `ele` is never treated as building height.
Building parts are excluded; overlapping whole footprints fail to avoid double
counting. Multiple building models need deliberate preprocessing, not automatic
merging. Mapped coverage does not demonstrate completeness of the building stock.

**These are review products, not a complete WRF urban morphology adapter.** Roof
coverage is not `FRC_URB2D`, which includes other urban surfaces. Frontal-area and
street conventions, height bins, materials and energy parameters still need
reviewed preparation for the selected scheme. No `URB_PARAM`, roughness or
displacement parameters are invented or injected. This tool does not enable
SLUCM, BEP or BEM. BEP/BEM selectors are checked against documented YSU/MYJ/BouLac
support; SMS/VKI/NCAR/MYNN multilayer-urban coupling is not implemented. Enabling
a supported selector alone is not model validation or proof input data are adequate.

## References, licensing and verification

- [WRF urban physics documentation](https://www2.mmm.ucar.edu/wrf/site/documentation/users_guide/physics.html): model options and supported combinations.
- [Chen et al. (2011)](https://doi.org/10.1002/joc.2158): integrated WRF/urban system.
- [Martilli, Clappier and Rotach (2002)](https://doi.org/10.1023/A:1016099921195): urban exchange parameterization.
- [OSM land-use tag documentation](https://wiki.openstreetmap.org/wiki/Key:landuse) and [natural features](https://wiki.openstreetmap.org/wiki/Key:natural): tag meanings, not proof our crosswalk is calibrated.
- [OpenStreetMap copyright](https://www.openstreetmap.org/copyright) and [attribution guidance](https://osmfoundation.org/wiki/Licence/Attribution_Guidelines): OSM data remain subject to ODbL; the package's code licence does not relicense data. Review applicable terms before redistributing derived databases; do not label them MIT by default.

Unit tests check exact analytical areas, holes, priorities/conflicts, fractional
blending, missing heights, geometry validation, hashes and unchanged default
namelists. The [runnable two-domain WPS example](../examples/test_osm_geogrid.py)
uses **synthetic polygons**, preserves baseline fields, checks normalized
fractions and produces a building review. It does not download OSM or run WRF:

```bash
# Activate your matching WPS build environment first.
.venv/bin/python examples/test_osm_geogrid.py /path/to/WPS /path/to/WPS_GEOG_ROOT /path/to/NEW-output
# Optional downstream metgrid check, reusing already decoded ERA5 fields:
.venv/bin/python examples/test_osm_geogrid.py /path/to/WPS /path/to/WPS_GEOG_ROOT /path/to/ANOTHER-NEW-output --intermediates /path/to/accepted-WPS-run
```

The optional directory must contain `ERA5:2025-01-10_00` and `_01` covering the
fixture's NL domains. It runs metgrid for both default and OSM geography and
checks fraction preservation and finite unmasked output values. It does not
download or newly validate the forcing source. WPS-format QA attributes are
required on the additional geo_em variables; the example checks actual ingestion.

Real OSM completeness, urban-model coupling and weather improvements remain
unvalidated. A supported urban weather test with reviewed real data is a later
acceptance step, not a result of these preprocessing checks.
