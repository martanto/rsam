# rsam documentation

`rsam` calculates windowed absolute-amplitude statistics from daily seismic
miniSEED waveforms in an SDS archive. It supports a Python API and command-line
processing for explicit dates, today's UTC day, and recent days including today.

Choose `mean` for mean absolute amplitude; `min`, `max`, `median`, and `std` are
also available. The default aggregation interval is 10 minutes. Filtering is
optional, and the input amplitude units are preserved. Physical velocity requires
appropriately calibrated input; this package does not remove instrument response.

## Requirements

| Requirement | Details |
| --- | --- |
| Python | Version 3.11 or newer |
| Package installation | pip for an active Python environment, or uv for a project dependency or standalone CLI tool |
| Source installation | Git and uv |
| Waveforms | Daily miniSEED files in the SDS layout below |
| Filesystem access | Readable input archive and writable output directory |
| Dependencies | Installed automatically; see [pyproject.toml](https://github.com/martanto/rsam/blob/main/pyproject.toml) |

Computation reads local files and does not require an external waveform service.

## Installation

Install uv using the [official installation guide](https://docs.astral.sh/uv/getting-started/installation/).

### From PyPI

The package is available on [PyPI](https://pypi.org/project/rsam/).
Install it with pip in your activated Python environment (preferably a virtual
environment):

```shell
pip install rsam
rsam --version
```

Or add it to your uv-managed project:

```shell
uv add rsam
uv run rsam --version
```

For standalone command-line use, install it as a uv tool:

```shell
uv tool install rsam
rsam --version
```

`uv tool install rsam` creates an isolated environment for the command-line tool;
`pip install rsam` installs into the active Python environment.

Examples use `uv run rsam ...` in a uv project or source checkout. With a pip or
uv tool installation, use `rsam ...` directly. For Python imports, use
`pip install rsam` in your Python environment or `uv add rsam` in your project.

### Source checkout

```shell
git clone https://github.com/martanto/rsam.git
cd rsam
uv sync
uv run rsam --help
```

Development tools and tests are included by default with `uv sync`.

## Upgrading

Use the method that matches your installation. These commands install the latest
published release compatible with your Python version and dependency constraints.

### pip installation

In the Python environment where rsam is installed:

```shell
pip install --upgrade rsam
rsam --version
```

### uv project dependency

From the project that depends on rsam, update its lockfile and environment:

```shell
uv lock --upgrade-package rsam
uv sync
uv run rsam --version
```

If your dependency constraint excludes version `1.1.0`, update it once that
release is published:

```shell
uv add "rsam>=1.1.0" --upgrade-package rsam
```

### Standalone uv tool

If you installed the CLI with `uv tool install rsam`:

```shell
uv tool upgrade rsam
rsam --version
```

Tool upgrades respect the version constraint used at installation. To replace a
constraint that excludes `1.1.0`, run `uv tool install "rsam>=1.1.0"` once that
release is published.

See the [pip upgrade reference](https://pip.pypa.io/en/stable/cli/pip_install/#examples),
[uv project upgrade guide](https://docs.astral.sh/uv/concepts/projects/sync/#upgrading-locked-package-versions),
and [uv tool upgrade guide](https://docs.astral.sh/uv/guides/tools/#upgrading-tools)
for details.

## Quick use

### Python workflow

Save as `example.py`, set the archive path and available dates, and run
`uv run example.py`:

```python
from rsam import RSAM

processor = RSAM(
    network="VG",
    station="OJN",
    location="",
    channel="EHZ",
    sds_dir="data/sds",
    start_date="2025-01-01",
    end_date="2025-01-03",
    metrics=["mean"],
    window="10min",
    output_dir="output",
    n_jobs=2,
)

# Optional bandpass; the upper bound must be below half the sample rate.
processor.filter(1.0, 10.0, corners=4)
processor.run()

print(processor.df)
print(processor.output_file)
if not processor.df.empty:
    processor.plot(show=False)
```

`run()` returns the processor. `df` contains the combined statistics, and
`output_file` holds the combined CSV path. `plot()` returns a `PlotRsam` object.

Restore a saved run, including its optional filter, with
`RSAM.from_config("path/to/config.yaml").run()`. YAML and JSON paths,
`pathlib.Path` objects, and existing `RsamConfig` instances are accepted.

`n_jobs=2` requests two worker processes for daily jobs. The default `1` runs
sequentially; `-1` requests all available CPUs, and `0` is invalid. All requests
are capped at `max(1, cpu_count() - 2)`, so `-1` also reserves two CPUs when
possible. A single-day request has only one daily job to process. See the
[API reference](API-Reference#constructor-arguments) for other negative values.

### Command-line workflow

```shell
uv run rsam calculate --nslc VG.OJN..EHZ --sds-dir data/sds --start-date 2025-01-01 --end-date 2025-01-03 --metric mean --n-jobs 2
uv run rsam calculate today --nslc VG.OJN..EHZ --sds-dir data/sds
uv run rsam calculate previous --days 3 --nslc VG.OJN..EHZ --sds-dir data/sds
```

`calculate today` and `calculate previous` calculate without plotting.
`calculate previous --days 3`
includes today and the two preceding UTC days: on December 4, it processes
December 2–4. Both commands ignore date bounds loaded from a config file.

Replay saved settings or override selected values:

```shell
uv run rsam calculate --from-config config.yaml
uv run rsam calculate previous --days 3 --from-config config.yaml --n-jobs 2 --overwrite
```

Add `--overwrite` when refreshing cached days, especially today's incomplete
archive. Existing daily CSVs are otherwise reused when they contain all requested
metrics. See the [CLI reference](CLI-Reference) for the full configuration example.

## SDS archive

Pass the directory above the year folders as `sds_dir` or `--sds-dir`:

```text
<sds_dir>/<YEAR>/<NET>/<STA>/<CHA>.<TYPE>/<NET>.<STA>.<LOC>.<CHA>.<TYPE>.<YEAR>.<DDD>
```

Example for January 1, 2025, network `VG`, station `OJN`, empty location,
channel `EHZ`, and default SDS type `D`:

```text
data/sds/
└── 2025/
    └── VG/
        └── OJN/
            └── EHZ.D/
                └── VG.OJN..EHZ.D.2025.001
```

| Component | Meaning |
| --- | --- |
| `YEAR` | Four-digit UTC archive year |
| `NET` | Network code |
| `STA` | Station code |
| `LOC` | Location code; an empty code leaves two adjacent dots |
| `CHA` | Channel code |
| `TYPE` | SDS type, default `D`; set with `channel_type` or `--channel-type` |
| `DDD` | Zero-padded day of year, `001`–`366` |

`VG.OJN..EHZ` and `VG.OJN.00.EHZ` address different location codes. In YAML,
quote location values such as `"00"` so they remain strings. Use raw strings for
Windows paths in Python, for example `sds_dir=r"D:\Data\sds"`. Quote shell paths
that contain spaces. The processor preserves the source archive.

## Processing and outputs

Date bounds include both endpoint UTC archive days and can be equal. The
processor trims observations to each half-open day, merges matching traces,
checks daily completeness, optionally applies a causal bandpass to each continuous
segment, removes the daily mean of valid samples, takes absolute amplitudes, and
aggregates the selected statistics.

Gaps, masks, non-finite samples, and conflicting overlaps remain missing. Measured
zeros count as observations. Filtering restarts at gaps; no interpolation or zero
filling is performed. The default minimum daily completeness is `0.5`, measured
against a full 24-hour day. This policy also applies to today, so an early run
may produce no qualifying data. There is no separate per-window completion check.

For fixed intervals such as `10min`, resampling windows start at UTC midnight,
include their left boundary, exclude their right boundary, and carry the left
timestamp. The CSV `datetime` column represents UTC without a timezone suffix.
Statistics are rounded to three decimal places; `std` uses pandas' sample
standard deviation, so a window with only one valid observation has a missing
standard deviation.

With `metrics=["mean"]`, an unfiltered run produces:

```text
output/
└── VG.OJN..EHZ/
    └── not-filtered_10min/
        ├── daily/
        │   ├── 2025-01-01.csv
        │   ├── 2025-01-02.csv
        │   └── 2025-01-03.csv
        ├── VG.OJN..EHZ_2025-01-01_2025-01-03.csv
        └── config.yaml
```

Filtered directories use
`filtered_<lower>-<higher>_corners-<order>_window-<interval>`, for example
`filtered_1.0-10.0_corners-4_window-10min`. Missing or insufficient days do not
produce new daily CSVs. The combined CSV and `config.yaml` are still written when
no days qualify; the CSV then contains headers only.

Relative `output_dir` paths are anchored to `root_dir` or the current working
directory. An absolute `output_dir` is used directly. Relative `sds_dir` paths
are resolved from the working directory. Logging normally writes under `logs/`.

### Plotting saved results

The configurable plotting examples below use the version `1.1.0` API.
Earlier installations may still have the previous plotting interface.

```python
from rsam.plot.plot_rsam import PlotRsam

plotter = (
    PlotRsam.from_csv("combined.csv")
    .set_config(
        title="OJN RSAM",
        median_hour="12h",
        median_hour_color="red",
        median_day="2d",
        median_day_color="blue",
        x_days_interval=1,
        y_label_fontsize=8,
        marker_alpha=0.2,
    )
    .plot()
)
plotter.save(output_dir="output/figures", filename="ojn_rsam")
plotter.save(output_dir="output/figures", filename="ojn_rsam", file_type="pdf")
figure = plotter.show()
```

The plotting API requires a `mean` column and draws two centered rolling medians,
defaulting to `6h` and `1d`. Configure their intervals and colors independently.
The same appearance arguments are available through `processor.plot(...)`, along
with `show`, `save`, and export settings. Axis ticks, amplitude limits, markers,
and legend appearance are also configurable.

Centered medians can use future observations relative to their timestamps and
change as new samples arrive. They do not alter the calculation's aggregation
window. Plot appearance is not saved in the processing `config.yaml`.

The amplitude axis retains the label `Count`, and the scatter legend retains
`10min` even for other aggregation intervals. Input units are preserved without
calibration. `show()` returns a Matplotlib figure without opening a window.
See the [API reference](API-Reference#plotting) for all settings and migration
from the former `rolling_window` keyword and flat axis configuration fields.

## Documentation reference

| Page | Use it for |
| --- | --- |
| [API reference](API-Reference) | Python constructors, methods, properties, utilities, and defaults |
| [CLI reference](CLI-Reference) | All commands, options, configuration, and exit codes |
| [Repository README](https://github.com/martanto/rsam/blob/main/README.md) | Installation and a shorter introduction |
| [Source repository](https://github.com/martanto/rsam) | Implementation and tests |

## Development

From a source checkout with `uv sync`:

```shell
uv run ruff check .
uv run ruff format --check .
uv run ty check
uv run pytest tests/test_cli.py tests/test_cli_today.py tests/test_cli_previous.py tests/test_config.py
```

The project is under development. Use synthetic data and temporary output paths
when validating changes; an archive download is not required for these tests.
