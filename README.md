# WRF ERA5 Case

Current version: **v0.2.2**.

`wrf-era5-case` prepares transparent, reproducible single-domain or stationary
one-way nested WRF cases
initialized and forced by ERA5 reanalysis pressure-level and surface data. It
downloads or reuses mandatory WPS geographical data, preserves the exact CDS
requests, and generates normal human-editable `namelist.wps` and
`namelist.input` files.

**Optional CORINE land cover:** set `geodata.land_cover="corine"` to convert a
local categorical raster into existing WRF MODIS/Noah categories for WPS.
Default land cover is unchanged. Read the [mapping, setup and validation guide](docs/CORINE.md)
and [editable two-domain example](examples/netherlands-corine.toml).
This is reclassification, not new 44-class surface physics.

**Optional OSM land cover:** set `geodata.land_cover="osm"` with a saved tagged
GeoJSON extract. A polygon-area overlay preserves baseline fractions over
unmapped/conflicting areas. The separate optional building review reports
footprint/height metrics without pretending to supply complete urban physics.
See the [OSM guide](docs/OSM.md) and [editable example](examples/netherlands-osm.toml).
No online scraping or urban-model activation is implicit.
The custom single-layer TEB selector (`sf_urban_physics=4`) is recognized only
with Noah or Noah-MP and YSU/MYNN/native SGS, using revised-MM5 exchange.
It needs a separately TEB-enabled WRF-Research v2 build for the new couplings
and `URBPARM_TEB.TBL`; this preparer does not add TEB to stock WRF or supply
calibrated urban materials/building geometry. Forge can build that dependency
chain automatically. The selector-4 checks describe current adapter coverage,
not a scientific incompatibility of Noah with SMS/VKI or of OSM with MYNN.
Ordinary non-TEB choices remain independent. Multi-TEB is not implemented.
The experimental OSM route's original real-case test exposed invalid soil
initialization. The v2 mask now matches WRF's combined-water classification;
the read-only soil check rejects invalid initialization before integration.
Old v1 results remain invalid. See the OSM guide; solver completion and soil
sanity alone do not validate the mapping or establish improved weather accuracy.
The guide also provides an opt-in bounded download helper and a reproducible
land-cover-only WPS test; see the [current acceptance boundary](docs/VALIDATION.md).

Version 0.2 supports **ERA5 reanalysis forcing only**. The result is a WRF
limited-area simulation (dynamical downscaling of ERA5), not a newly generated
reanalysis product. Forecast forcing, ERA5 ensemble products, operational
analysis/forecast data and data-assimilation workflows are outside its scope.

This package prepares inputs. It does not compile WRF, run WPS, submit a
simulation, select scientifically optimal physics, or analyse `wrfout` files.

## Prerequisite: configure CDS yourself

Before using ERA5 downloads, create your own Climate Data Store account,
accept the terms for both ERA5 datasets, and configure `~/.cdsapirc` following:

https://cds.climate.copernicus.eu/how-to-api

The package does not create, copy, display or store CDS credentials. A missing
`~/.cdsapirc` produces a direct error.

## Install without root access

```bash
./install_local.sh
. .venv/bin/activate
```

## Start safely

Copy and edit the example:

```bash
cp examples/netherlands-demo.toml my-case.toml
editor my-case.toml
```

Keep `era5.forcing_mode = "reanalysis"`; other forcing modes are rejected.

All case dates are interpreted as UTC. Explicit timezone offsets are converted
to UTC before requests and namelists are generated.

Inspect everything before downloading:

```bash
wrf-era5-case check my-case.toml
wrf-era5-case plan my-case.toml
wrf-era5-case requests my-case.toml
```

`plan` is read-only. `requests` writes the exact CDS requests as JSON but does
not contact CDS.

Prepare all inputs:

```bash
wrf-era5-case prepare my-case.toml
```

The first geodata download can be large. The `low` profile is intended for
workflow testing; use `high` as a normal research starting point.

## Individual operations

```bash
wrf-era5-case geodata status my-case.toml
wrf-era5-case geodata download my-case.toml
wrf-era5-case download-era5 my-case.toml
wrf-era5-case configure my-case.toml
```

ERA5 reuse checks actual GRIB message headers with ecCodes: requested area,
UTC hours, variables and pressure levels must all be covered. Filenames include
a request fingerprint. Older date-only files can still supply compatible
records, but a GRIB prefix or matching date alone is never enough. Missing
records are requested from CDS, verified, and assembled into a case bundle;
existing source files remain intact. Spatially insufficient records are
downloaded for the requested rectangle, never borrowed from another location.
This supports the CDS 0.25-degree regular latitude/longitude grid; it does not splice spatial
tiles or regrid an incompatible cache. Request/provenance sidecars accompany
new bundles. `plan` checks coverage without downloading or writing files.

For an older prepared case, `download-era5` creates the new bundles; use
`configure --force` only when you intend to update that case's configuration.
Completed run snapshots are not automatically rewritten.

Installed geodata are reused. Existing
generated files are reused when they match. Human-edited or stale case files
are not overwritten unless `configure --force` or `prepare --force-config` is
explicitly used. Forcing configuration never redownloads ERA5; that requires
the separate `prepare --force-era5` option.
The standalone `configure` command requires the configured geodata to be
installed so it can write the exact extracted `geog_data_path`.

## Control WRF from TOML

Physics, dynamics and selected runtime settings can be changed with exact WRF
namelist keys. Users do not need to edit the generated `namelist.input`:

```toml
[namelist.physics]
bl_pbl_physics = 1
sf_sfclay_physics = 1
sf_surface_physics = 2

[namelist.dynamics]
diff_opt = 2
km_opt = 5

[namelist.time_control]
history_interval = 60

[namelist.domains]
time_step = 54
```

Run `wrf-era5-case plan CASE.toml` to inspect all effective namelist values.
Only documented keys exposed by the package are accepted; misspelled keys and
incorrect TOML types fail before downloads or generated files are changed. See
`examples/netherlands-km5.toml` for a complete workflow configuration and
`docs/NAMELIST_CONFIGURATION.md` for the supported-key table and validation
boundary.

## Vertical grid

If `[vertical_grid]` is omitted, WRF calculates its normal default eta-level
distribution using each domain's `vertical_levels` value. An explicit
terrain-following grid can instead be supplied:

```toml
[vertical_grid]
eta_levels = [1.0, 0.98, 0.95, 0.90, 0.80, 0.65, 0.50, 0.30, 0.10, 0.05, 0.0]
```

Values must start at 1.0, end at 0.0 and decrease strictly. The number of
values must equal `vertical_levels` for every configured domain. The package
validates these structural constraints but the scientific suitability and
layer spacing remain the user's responsibility.

## Restart checkpoints

Fresh runs write restart checkpoints by default. The automatic interval follows
the finest configured grid: 60 minutes at 500 m or finer, 120 minutes above
500 m through 1 km, and 180 minutes above 1 km. Override or disable it in TOML:

```toml
[restart]
enabled = true
interval_minutes = 60
retain = 2       # used by wrf-hindcast-workflow
resume = "auto" # used by wrf-hindcast-workflow
```

This package writes `restart_interval` into `namelist.input`; automatic restart
selection and resumption belong to the separate workflow orchestrator.

## One-way nested domains

Repeat `[[domain]]` to define stationary child domains. The package validates
their parent relationships and geometry, then generates synchronized WPS/WRF
arrays. See `examples/netherlands-nested.toml` and
`docs/NESTED_DOMAINS.md`. Existing single `[domain]` configurations remain
supported.

## Projection and ERA5 coverage

Set `domain.map_projection` to `lambert` (default) or `mercator`. The package
projects the four outer-domain corners, converts them back to latitude and
longitude, constructs the enclosing ERA5 rectangle and then applies
`era5.margin_degrees`. The exact requested rectangle is always shown by
`plan` before downloading.

## Generated case

```text
cases/netherlands_demo/
├── case.toml
├── namelist.wps
├── namelist.input
├── PHYSICS_PROFILE.md
├── WPS_STEPS.md
├── case-manifest.json
└── requests/
```

ERA5 and geodata live in shared directories configured in `case.toml`, rather
than being copied into each case.

The generated WPS namelist sets `ordered_by_date = .false.` for ungrib. Keep
this setting: assembled cache records and separate pressure/surface GRIB files
can revisit earlier hours. Assuming chronological message order can silently
omit required fields. See the generated `WPS_STEPS.md` before running WPS.

## Important scientific boundary

The included `demonstration` physics profile is a visible technical starting
point. It is not automatically valid for every location, resolution, season or
research question. Inspect the generated namelist and document any changes.

The ERA5 rectangle encloses the projected outer-domain corners and adds the
configured safety margin. Inspect the printed north/west/south/east bounds
before submitting a large CDS request.

See [CAPABILITIES_AND_LIMITATIONS.md](docs/CAPABILITIES_AND_LIMITATIONS.md) for
the precise version 0.2 boundary.

The included single- and two-domain Netherlands examples have been exercised
through WPS, `real.exe`, `wrf.exe`, validation and report generation. See
[VALIDATION.md](docs/VALIDATION.md) for the exact boundary.

## Tests

```bash
python -m pytest
```

Tests never download ERA5 or WPS geodata.

## License

Released under the [MIT License](LICENSE). ERA5, WRF, WPS and downloaded data
remain subject to their respective upstream terms.
