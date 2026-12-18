# Changelog

## Unreleased - 2026-12-17 (OSM mask correction)

- Match WRF real's combined ocean/lake threshold and 50/50 ties when deriving
  OSM surface categories; retain fractional coverage and untouched gaps.
- Version the handoff/cache as v2, preventing silent reuse of the faulty mask.
- Add `osm check-initialization`: read-only all-layer Kelvin soil sanity checks,
  allowing frozen soil and excluding unused water-column placeholders.

## Unreleased - 2026-12-16

- Make the synthetic executable OSM check land-cover-only by default; building
  review requires an explicit flag. Recheck both nested geogrid/metgrid branches.
- Add a separate, opt-in bounded historical OSM download/conversion example,
  preserving query/receipt/raw hashes, attribution and failures. No implicit
  downloads, retries, geometry repair or successful real-data claim.
- Add local Geofabrik PBF-to-tagged-GeoJSON conversion for actual land-cover
  tests, with source timestamps/hashes, deduplication and explicit quarantine
  of invalid assembled areas. Optional pyosmium stays outside the core runtime.
- Keep zero-area line/point remnants out of polygon area accounting. A real-data
  overlay exposed a mixed-dimension GEOS failure; no area repair/snap or WRF
  physics changes are introduced. Add a boundary-touching regression fixture.
- Add opt-in OSM GeoJSON land-cover overlay using projected polygon–cell
  intersection areas, retaining baseline class fractions on unmapped/conflicting
  areas. Preserve baseline geography and source/mapping/output hashes.
- Add a separate optional building-height/footprint review (not WRF urban input),
  explicit missing heights and prescribed-level-height labelling, and documented
  BEP/BEM compatibility checks. No research closure/urban coupling is added.
- Document `[osm]` dependencies, editable TOML and reproducible nested synthetic
  geogrid example. No online extraction or real-data/weather skill is claimed.
- Add opt-in `geodata.land_cover="corine"`: a local integer classification
  raster is reprojected in windows and mapped into existing MODIS/Noah classes.
  Default generated case content is unchanged, apart from creation timestamps.
- Ship the editable 44-row crosswalk with published-example versus engineering
  assumptions labelled. Preserve missing data as missing and use default MODIS
  outside valid coverage; do not introduce new surface-physics parameters.
- Add the optional `[corine]` dependencies, hash-verified tile cache, source
  citation/year/grid metadata, standalone table handoff and readable NL example.
- Verify two-domain actual WPS ingestion/fractions/masks/fallback using synthetic
  classes. Real CORINE data and meteorological improvement are not validated.

## 0.2.2 - 2026-11-10

- Generate `ordered_by_date = .false.` for ungrib: content-assembled caches
  and separate pressure/surface inputs can revisit earlier timestamps. Preserve
  all fields rather than relying on chronological GRIB message order.
- Include a regression assertion and generated WPS instructions. The corrected
  route completed a two-domain offshore integration run; this is preprocessing
  and workflow evidence, not scientific validation of the modeled atmosphere.

## 0.2.1 - 2026-11-06

- Verify actual ERA5 GRIB area, 0.25-degree resolution, UTC hours, variables
  and pressure levels with ecCodes before reusing cached records.
- Fingerprint requests in bundle filenames, preserve compatible legacy cache
  files and request only missing records. Never substitute another location.
- Verify downloaded and assembled bundles before atomic publication and retain
  request/source provenance. Reject unsupported grids instead of regridding.
- Make read-only plan/check output report verified coverage; add real-GRIB
  regression fixtures and document the new ecCodes dependency/cache behaviour.

## 0.2.0 - 2026-09-22

- Add human-readable TOML case configuration.
- Add prerequisite checks and a read-only case plan.
- Generate exact daily ERA5 pressure-level and single-level CDS requests.
- Add atomic ERA5 downloads and completed-file reuse.
- Add cached official WPS mandatory geodata downloads.
- Generate synchronized WPS/WRF namelists, physics notes and provenance.
- Add an offline test suite and GitHub Actions checks.
- Reuse matching generated case files and detect configuration conflicts before
  starting an ERA5 download.
- Separate configuration replacement from explicit ERA5 redownloads.
- Avoid initializing the CDS network client when every requested GRIB file is
  already available locally.
- Select WPS `lowres` interpolation names when the low-resolution mandatory
  geodata profile is configured.
- Validate the Netherlands demonstration case with downloaded ERA5 data through
  WPS 4.6.0 and WRF 4.7.1 `real.exe`.
- Make the ERA5-reanalysis-only scope explicit and reject other forcing modes.
- Align future history files to requested output times with WRF's
  `adjust_output_times` option.
- Replace the legacy split preprocessing path with one combined ERA5
  `ungrib.exe` pass using the WPS-provided `Vtable.ECMWF`.
- Validate the combined preprocessing route through WPS, `real.exe`, `wrf.exe`
  and WRF_tools report generation with the Netherlands reference case.
- Add strict TOML-controlled WRF physics, dynamics, time-control and domain
  options, effective-configuration planning, and manifest provenance.
- Add backward-compatible stationary one-way nested-domain configuration,
  geometry validation and synchronized WPS/WRF namelist arrays.
- Validate the two-domain Netherlands example through WPS, `real.exe`, the
  complete nested forecast and a `d02` WRF_tools PDF report.
- Add projection-aware ERA5 bounds, configurable restart checkpoints and
  validated optional eta-level grids.

## 0.1.0
