# Acceptance validation

## OSM initialization correction — 17 December 2026

The failure below was traced to two separate defects, not subzero Celsius soil:

1. The original overlay used the largest single category for its mask, while
   WRF combines lake/ocean fractions and applies a 50% water rule. Real could
   initialize a column as water and later activate it as land.
2. At water points with zero SST, this populated unused soil slots with zero.
   WRF's subsequent fallback subtracted its deep-temperature contribution.
   All 10 d01 and 53 d02 nonpositive profiles matched that expression exactly.

The v2 overlay now matches WRF's threshold/tie rules using the float32 fractions
actually written. Its new identity prevents v1 cache reuse. A separate
WRF-Research correction fixes both fallback signs; no PBL/WFP equation changed.
Forge checks Kelvin units and every active land-soil layer against finite
170–400 K bounds after real and before WRF, including input reuse. No values are
filled or clipped; frozen soil passes. Invalid/missing land-soil values stop
preparation with file/cell/temperature diagnostics.

Regression coverage includes water-as-largest-but-not-majority, combined
lake/ocean coverage, exact ties, float32 threshold rounding, frozen soil, masked
values, wrong units and invalid deeper layers. Both actual Fortran fallback
assignments are compiled and tested for endpoints, constant profiles and
opposite temperature gradients. The old failed files are rejected by the new
CLI guard. The original failed runs remain evidence; they are not relabelled.

Passing these checks is initialization acceptance, not validation of the OSM
crosswalk, unchanged soil/vegetation climatologies or meteorological skill.

In the fresh fixed-rank SMS/NCAR rerun, both OSM cases have **zero** invalid
active-land soil columns and **zero** metgrid-to-real landmask disagreements on
both domains. All overlaid `LANDUSEF` arrays are bitwise identical to the
original overlays: the corrected classification does not alter area fractions.
The rebuilt default controls reproduce their previous final U10/V10/T2/PBLH and
native TKE fields bit-for-bit on both domains. At the previously worst d02 cell,
initial soil temperatures are now [276.11, 277.02, 279.00, 280.79] K rather than
the faulty fallback profile ending at 0 K. No stored temperatures were edited.
All four WPS/real/WRF/report chains and Forge completion validations passed;
the corrected 16-page comparison report includes both domains and soil evidence.

Checks: 76 case-package tests; 242 Forge tests with 8 optional skips; 2 optional
comparison-audit tests; 40 compiled fallback arithmetic checks. Existing
Rasterio deprecation and scientific-environment NumPy compatibility warnings
remain; the inherited metgrid and NCAR physics warnings are separate issues.

## Real OSM/default NL experiment — 17 December 2026: scientific FAIL

Four fresh two-hour ERA5-driven real cases completed through WPS, real, WRF and
WRF_tools reporting: SMS/default, SMS/OSM, NCAR/default and NCAR/OSM. They use the
same verified research binary, four MPI ranks, 9/3-km one-way domains and
18/6-second steps, with 13 saved times per domain. Buildings and turbines are off.
Paired namelists, selected initial atmospheric fields and every boundary field
are identical. Both fresh default controls reproduce their previously accepted
final U10/V10/T2/PBLH/native-energy arrays bit-for-bit on both domains.

Actual Geofabrik Noord-/Zuid-Holland PBF headers give 2025-01-01T21:21:00Z,
roughly eight days before the case. Local conversion retained 510,812 unique
valid crosswalk-mapped areas, removed 1,902 duplicate regional copies and
quarantined two emitted invalid areas without repair. This is not a completeness
audit: unassemblable geometries may be omitted by the area assembler. Raw PBFs,
source IDs, timestamps, hashes, mapping, attribution and rejected IDs are saved.

| Geography change | d01 | d02 |
| --- | ---: | ---: |
| Mapped cells | 168 | 1,049 |
| Dominant category changed | 75 | 628 |
| Land/water mask changed | 18 | 131 |
| Conflicting area retaining baseline (km²) | 21.97 | 21.36 |

The full input exposed a GEOS mixed-dimension overlay failure. The bounded fix
keeps polygon interiors and excludes zero-area line/point remnants; no snapping,
buffering or input geometry repair. The repeated synthetic nested WPS check
preserves dominant categories, masks and coverage exactly; stored fraction
differences from its earlier result are below 2e-16. Real overlays then complete,
match across both closures and preserve unmapped cells. Stored fraction sums are
within about 2.4e-7 of one.

**Numerical completion is not scientific acceptance.** The active-land soil
audit finds 10 invalid initial columns on d01 and 53 on d02 in each OSM run,
versus zero in both default controls. Invalid means a nonfinite or nonpositive
Kelvin soil-layer temperature. Of those columns, 1 on d01 and 12 on d02 are
newly land; already-land columns are affected too. Inactive water soil
placeholders are excluded. At 52.73034 N, 5.27927 E, classification changes from
water to grassland and initial soil temperatures include [267.58, 230.67, 147.63,
0.0] K. Final d02 T2 is about 10.9 °C colder than control at that point.

The overlay and coastal soil/surface initialization are not consistent. These
weather differences must not be interpreted as a physical OSM benefit. No soil
temperatures or WRF physics were patched to pass the test. Consistent land/sea
and soil preparation (or an explicitly reviewed mask-preserving policy) must be
resolved before a new sensitivity run and before building export proceeds.

The saved comparison contains a 16-page PDF, both-domain land-cover maps,
profiles, time series, final difference maps, soil audit and numerical JSON.
The analysis script now exits 2 after saving the diagnostic report when its soil
acceptance gate fails. Generic Forge completion validation alone still passes;
it is not a soil-validity gate. Both branches retain the inherited metgrid
overflow warning; NCAR negative diagnosed component variances remain visible.

Checks: 62 case-package tests; 239 Forge tests, 8 skipped in its minimal
environment. Two optional soil-audit tests pass in the scientific environment,
distinguishing inactive water placeholders from invalid active-land soil.
That optional run emits a NumPy binary-compatibility warning; the case suite
also retains 21 Rasterio/Affine deprecation warnings. Neither is hidden as a
clean environment claim. WRF and WRF_tools source were unchanged.

## Land-cover-only recheck — 17 December 2026

The case-preparation suite passes **61 tests** in the local environment, including
five mocked downloader checks. The converter helper is optional: these five
tests are skipped if `osm2geojson` is not installed. Forge separately passes
**238 tests, 7 skipped**. Download tests do not contact a provider or prove data
availability. The case suite emits 21 Rasterio/Affine deprecation warnings.

A fresh `examples/test_osm_geogrid.py` run with **building review disabled**
completed actual WPS 4.6.0 geogrid/metgrid on both domains, using synthetic
land-cover polygons and existing ERA5 intermediates. Each branch produced four
met_em files, preserved the corresponding LANDUSEF exactly and contained no
unmasked nonfinite float values. Results:

| Check | d01 (9 km) | d02 (3 km) |
| --- | ---: | ---: |
| Mapped cells | 48 | 292 |
| Unmapped cells preserved | 1,977 | 2,012 |
| Maximum fraction-sum error | 1.75e-7 | 1.80e-7 |
| Equal-priority conflicting cells in this fixture | 0 | 0 |

Both baseline and overlay metgrid launches again log `IEEE_OVERFLOW_FLAG`;
its cause remains undiagnosed. The finiteness checks do not prove this flag
is harmless. The installed GEOGRID.TBL and unrelated geographical fields are
unchanged. Existing outputs were preserved; no WRF physics was changed.

The real-data acquisition gate did **not** pass: bounded historical Overpass
requests returned HTTP 502, an HTML internal database/socket error, and a GET
timeout after 55 seconds. Failed responses/query files are retained locally.
No valid real OSM extract was available. Consequently **real.exe/WRF SMS/NCAR
land-cover comparisons and their weather reports were not launched**, and no
building export was added. Next acceptance requires a valid dated tagged
GeoJSON extract, map/crosswalk review, then matched default/OSM runs with fixed
forcing, grid, source/binary and MPI ranks. A successful two-hour run would still
be a technical sensitivity test, not demonstrated weather improvement.

## Optional OSM overlay and building review — 16 December 2026

The case suite passes 56 tests, including analytical polygon area/priority/hole
checks, sparse-coverage blending, missing height/unit/area-weight checks,
provenance/tampering, supported urban-selector checks and unchanged default
namelists. OSM's CSV mapping is an explicit engineering proxy, not a calibrated
classification. CodeRabbit/Greptile service review was not run.

`examples/test_osm_geogrid.py` was exercised with WPS 4.6.0 and mandatory low
geography on nested 9/3-km domains. Synthetic polygons affect 48 d01 and 292 d02
cells; 1,977 and 2,012 cells respectively retain baseline fractions. Fractions
sum to one within about 1.8e-7. Subcell coverage is retained instead of replacing
entire cells. Other geogrid variables and the installed WPS table stay unchanged.
The separate building review is produced without modifying geography or
activating urban physics. These are fixture counts, not real OSM coverage.

The optional downstream check also runs actual metgrid with existing accepted
ERA5 intermediates, for both baseline and overlaid geography. Four met_em files
per branch retain their input fractions and contain no unmasked nonfinite float
values. Both branches log `IEEE_OVERFLOW_FLAG` on this installed build; its cause
is not diagnosed here and is not unique to the OSM overlay. The initial QA fields
lacked WPS-required attributes; the executable test caught that and the writer
now supplies FieldType, MemoryOrder, staggering and subgrid attributes.

Source-tool extraction of `module_initialize_real.F` and `module_sf_urban.F`
confirms that urban fraction and building plan density/height parameters have
different assignments. It is lexical source evidence, not proof of runtime
urban coupling. The review does not export incomplete `URB_PARAM` fields.

No real OSM audit, WRF urban weather test, BEP/BEM research-closure coupling or
weather improvement is established. See [the complete scope and next acceptance
step](OSM.md).

## Optional CORINE converter — 16 December 2026

The new land-cover route is opt-in. The four existing example cases generate
exactly the same WPS/WRF namelists, notes and manifest content as before this
change, excluding the manifest creation timestamp. Existing WRF physics and
the installed WPS table are unchanged.

The offline case-package suite passes, including 12 CORINE tests: complete
44-code mapping, both encodings, north/south binary orientation, projected
EPSG:3035 reprojection, missing data, unrelated-location rejection, invalid
classes, source/cache integrity and private-table handoff. The wheel contains
the CSV crosswalk and optional converter metadata.

`examples/test_corine_geogrid.py` was exercised with the existing WPS 4.6.0
build and mandatory low-resolution geodata on two 9/3-km nested domains.
It uses **synthetic categorical data, not a real CORINE raster**. Both default
and opt-in geogrid runs complete. The opt-in changes 1,050 dominant-category
cells on d01 and 1,513 on d02; 870/624 deliberately uncovered cells retain
the default dominant categories. Both retain 21 fractions summing to one
(maximum error about 2.4e-7), valid masks and the inland-water/ocean distinction.
These counts describe the fixture, not real NL land-cover changes.

The actual Forge bridge also consumes the converter's generated manifest and
stages a run-local table without altering the installed WPS table. Full WPS
integration caught duplicate dominant-category metadata and WPS's 128-character
source-path limit; the final adapter reuses the base metadata and a short alias.
Failed attempts are preserved with their logs in the local generated tree.

No real CORINE raster has been downloaded or scientifically reviewed here,
and no CORINE-forced weather run or accuracy improvement is claimed. Next is
real-data/map inspection, crosswalk review and a fixed-input paired weather
experiment. See [setup, mapping and limitations](CORINE.md).

The Netherlands demonstration cases were validated locally through
2026-09-22. These tests
test proves that the package's generated ERA5 requests and namelists can feed a
real WPS/WRF preprocessing chain. It does not establish scientific suitability
for a particular research question.

This is an ERA5-reanalysis-forced WRF simulation, not a newly generated
reanalysis product.

## Tested case

- Configuration: `examples/netherlands-demo.toml`
- Period: 2025-01-10 00:00 through 06:00 UTC
- Domain: one 100 x 100 Lambert grid at 9 km spacing
- ERA5: seven hourly states from the CDS pressure-level and single-level
  reanalysis datasets
- Pressure levels: all 37 configured ERA5 levels
- WPS geodata: official low-resolution mandatory package
- WPS: 4.6.0
- WRF: 4.7.1, GNU/MPICH `dmpar` build, `em_real`

## Verified chain

1. The authenticated CDS downloads produced one pressure-level and one
   single-level GRIB file.
2. The WPS GRIB reader found the intended pressure-level variables and all 37
   levels, plus the requested surface and soil fields, for every hour.
3. `geogrid.exe` completed using the `lowres` interpolation names required by
   the low-resolution geodata package.
4. A named-run acceptance test on 2026-09-21 combined both GRIB inputs in one
   `ungrib.exe` pass using WPS `Vtable.ECMWF` and produced seven hourly `ERA5:*`
   intermediate states.
5. `metgrid.exe` produced seven hourly `met_em.d01.*.nc` files.
6. `real.exe` ran with four MPI ranks. Every rank reported
   `SUCCESS COMPLETE REAL_EM INIT`.
7. WRF initialization produced non-empty `wrfinput_d01` and `wrfbdy_d01`
   files (approximately 34 MB and 36 MB respectively).

The generated validation products remain under the ignored `cases/` tree and
are not part of the source distribution. CDS credentials, downloaded ERA5 data
and generated WRF inputs are not tracked.

## Full two-domain acceptance

The `examples/netherlands-nested.toml` case completed a fresh named run as
`full-test-001`: WPS, `real.exe`, `wrf.exe`, all fourteen expected hourly
domain outputs, the compact scientific report, filename-only provenance,
configuration hash and build manifest passed `wrf-hindcast validate`.
Restart files were written at the configured 180-minute interval. Deliberate
interruption and automatic recovery have not yet been acceptance-tested.

## What remains

- This package deliberately stops at case preparation; execution and monitoring
  remain the responsibility of WRF itself or an external orchestrator.
- Obtain scientific review of the demonstration physics choices.
- Test the high-resolution geodata profile, another geography/date and more
  than two domains.
- Build and inspect release artifacts on the supported Python versions.
