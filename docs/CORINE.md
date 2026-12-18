# Optional CORINE land cover in WPS

## What this changes — and what it does not

`geodata.land_cover = "default"` is the unchanged default. It uses the official
mandatory WPS geographical package selected by `geodata.profile`.

`geodata.land_cover = "corine"` converts a **local categorical CORINE raster**
into WPS binary tiles, reclassified into the existing 21-category
`MODIFIED_IGBP_MODIS_NOAH` scheme. WPS uses these at higher priority for
`LANDUSEF`; its existing logic derives land-use fractions, `LU_INDEX` and
`LANDMASK`. Missing CORINE coverage falls back to default MODIS, not an invented
ocean or vegetation class. This is a WPS preprocessing option: it works with
official WRF and does not require WRF-Research or a new WRF compilation.

This is **not native 44-class CORINE physics**. No Noah/Noah-MP constants,
roughness tables, soil data, elevation, LAI, green fraction, albedo climatology,
urban canopy geometry or turbulence equations are replaced. Existing surface
tables determine parameters from the reclassified categories. Monthly and
other static inputs can therefore remain inconsistent with the updated cover;
inspect them before scientific use. [OSM is a separate opt-in path](OSM.md);
the two sources are alternatives, not an automatically stacked combination.

## 1. Obtain and inspect the source once

Download the categorical raster from the [official CORINE catalogue](https://land.copernicus.eu/en/products/corine-land-cover/clc2018),
unpack it locally, and retain its citation and reference year. This package
does not manage Copernicus authentication, scrape maps or invent download URLs.
It does not redistribute the source dataset. Follow its source attribution
and use terms when sharing derived data.

CORINE 2018 has 44 classes, a 100 m raster, a 25 ha minimum mapping unit and a
100 m minimum feature width. Raster spacing is not independent feature accuracy.
Keep the reference year appropriate to your experiment.

Input must have one integer classification band, a declared CRS and correct
nodata metadata. Projected rasters, including the official EPSG:3035 grid,
are reprojected. An RGB legend/WMS screenshot is **not** classification data.
Select the actual encoding; it is never guessed:

- `encoding = "clc-index"`: values 1–44 in official class order, the default.
- `encoding = "clc-code"`: three-digit CLC codes such as 111, 312 and 523.

Zero and source-masked nodata become missing WPS pixels. Unexpected valid
values fail conversion instead of being assigned a plausible class.

## 2. Install only the optional converter dependencies

From the wrf-era5-case checkout, using its local virtual environment:

```bash
.venv/bin/python -m pip install -e '.[corine]'
```

Rasterio/NumPy are imported only during conversion, not for default cases.
No sudo, system GDAL installation or system-file modification is performed.

## 3. Edit a case TOML

Use [the complete two-domain example](../examples/netherlands-corine.toml),
or merge these entries into the existing tables in your own case:

```toml
[geodata]
profile = "high"                         # Still supplies all other static fields.
directory = "../data/WPS_GEOG"
land_cover = "corine"                    # Change to "default" to opt out.

[geodata.corine]
raster = "../data/CORINE/CLC2018.tif"      # Actual local classification file.
encoding = "clc-index"                   # Or clc-code: verify the source values.
year = 2018
citation = "https://doi.org/10.2909/960998c1-1870-4e82-8051-6485205ebbac"
# Optional; default is a CORINE cache under geodata.directory:
directory = "../data/CORINE_WPS"
resolution_arcseconds = 3
# Optional human-reviewed replacement CSV; otherwise use the bundled table:
# mapping_file = "my-corine-modis.csv"
```

Paths are relative to the TOML. `year` and `citation` are user-supplied
provenance, not facts inferred from a filename or independently certified by
the converter. Three arcseconds is an angular output grid, approximately
93 m north–south but smaller east–west at European latitudes, not 100 m square.
Nearest-neighbour reprojection preserves class identifiers. WPS then uses
`average_gcell(0.0)` to aggregate categorical samples into model-cell fractions.
This is not a custom conservative remapping algorithm.

## 4. Review the class mapping

The editable [44-row crosswalk](../src/wrf_era5_case/data/corine-modis.csv)
records every CLC code, target class and rationale. Some rows follow the
published Warsaw example; the remainder are **labelled engineering extensions**,
not an official universal CLC-to-MODIS standard or calibrated surface model.
For example, the published green-urban-area-to-broadleaf-forest proxy does not
mean every park is a forest. Mines, dumps, sports areas, irrigated crops,
peatlands, tidal flats and transitional vegetation need local review. CLC
alone does not distinguish evergreen from deciduous broadleaf/conifer cover.

To customise, copy the CSV, edit `modis_class`/`basis`, and set `mapping_file`.
Keep exactly the 44 CLC codes; accepted targets are 1–17 or 21. Native CORINE
parameters or new categories would require separate table/physics work.

References:

- [Siewert and Kroszczyński (2020)](https://doi.org/10.3390/rs12111881):
  a published CLC-to-MODIS application, not proof every mapping is suitable elsewhere.
- [A Method to Improve Land Use Representation for Weather Simulations](https://doi.org/10.1029/2021EA002123):
  aggregation/parameter choices matter; higher detail is not automatic improvement.
- [WRF WPS user guide](https://www2.mmm.ucar.edu/wrf/site/documentation/users_guide/wps.html):
  categorical geogrid formats, dataset priorities and table configuration.
- [Rasterio reprojection documentation](https://rasterio.readthedocs.io/en/stable/topics/reproject.html).

## 5. Prepare and run

```bash
.venv/bin/wrf-era5-case plan examples/netherlands-corine.toml
.venv/bin/wrf-era5-case check examples/netherlands-corine.toml
# Converter only: no CDS, WPS or WRF execution.
.venv/bin/wrf-era5-case corine build examples/netherlands-corine.toml
.venv/bin/wrf-era5-case corine status examples/netherlands-corine.toml
# Mandatory geodata + ERA5 + configuration, just as for ordinary cases:
.venv/bin/wrf-era5-case prepare examples/netherlands-corine.toml
```

With **WRF-Forge**, the ordinary `wrf-forge run CASE.toml --run-id NEW_ID`
automatically stages the run-local table and CORINE alias after preparation.
Install the extra in the **case preparer's** environment, not merely Forge's.
Use a new case directory when changing prepared geography and a new run ID;
do not continue a restart created with different land cover.

For **standalone WPS**, merge the installed table into the case, never edit it
in place:

```bash
.venv/bin/wrf-era5-case corine table examples/netherlands-corine.toml \
  /path/to/WPS/geogrid/GEOGRID.TBL
```

Run `geogrid.exe` from that generated case directory with the matching build
environment active. Its namelist sets `opt_geogrid_tbl_path='./'` and requests
`corine+lowres` or `corine+default` on every configured domain. Continue the
ordinary ungrib/metgrid/real/WRF chain. This package itself does not run it.

## Outputs and reuse

- The shared cache contains hash-addressed directories with binary tiles,
  `index` and `corine-manifest.json`.
- The manifest records source/mapping SHA256, citation/year, source CRS and
  pixel size, output grid, post-reprojection class counts, and each tile/index hash.
- Counts include cache extent and tile padding. They are **not** a measured
  fraction of WRF land cells using CORINE; WPS does not export that source flag.
- The case contains `GEOGRID.TBL.corine`, the normal namelists and provenance.
  Standalone `corine table` additionally writes `GEOGRID.TBL` and `corine_tiles`.
- A short `./corine_tiles/` alias avoids WPS's 128-character source-path limit.
  Forge copies tiles for isolated runs, otherwise links the verified cache.
- Changing a source, mapping or grid chooses another cache. A modified cached
  tile is rejected, not silently rebuilt over evidence. Preserve it and use
  a new cache directory if recovering manually edited/corrupt data.

## Verification boundary

Unit tests check both class encodings, north/south ordering, missing pixels,
invalid classes, cache hashes and unchanged WRF namelists. Forge tests cover
isolated staging, table/source changes, stale-WPS rejection and ensemble paths.
The [actual-geogrid example](../examples/test_corine_geogrid.py) runs two nested
domains with **synthetic classes**, checks 21-category fractions and water
masks, and verifies default fallback. It needs the converter extra plus
`netCDF4` and an existing WPS/geodata installation:

```bash
# Activate your matching WPS build environment first.
.venv/bin/python -m pip install netCDF4
.venv/bin/python examples/test_corine_geogrid.py \
  /path/to/WPS /path/to/WPS_GEOG_ROOT /path/to/NEW-verification
```

This is binary-format/integration evidence, not a real CORINE dataset audit
or a wind-accuracy claim. The next acceptance step is a reviewed real NL
raster, map inspection and a paired default/CORINE weather case with otherwise
fixed inputs. No weather simulation was added to the converter's tests.
