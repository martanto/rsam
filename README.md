# rsam

[![Version](https://img.shields.io/pypi/v/rsam?label=version)](https://pypi.org/project/rsam/)
[![Python](https://img.shields.io/pypi/pyversions/rsam?label=python)](https://pypi.org/project/rsam/)
[![License](https://img.shields.io/pypi/l/rsam?label=license)](https://pypi.org/project/rsam/)
[![Status](https://img.shields.io/badge/status-active%20development-orange)](https://github.com/martanto/rsam)
[![Downloads](https://static.pepy.tech/personalized-badge/rsam?period=total&units=INTERNATIONAL_SYSTEM&left_color=BLUE&right_color=GREEN&left_text=downloads)](https://pepy.tech/projects/rsam)

Calculate Real-time Seismic Amplitude Measurement (RSAM) and related amplitude
statistics from daily seismic waveforms in an SDS archive. Use Python or the
command line to process a date range, today's data, or recent days.

The default window is 10 minutes. Select `mean` for the mean absolute amplitude;
other supported statistics are `min`, `max`, `median`, and `std`. Filtering is
optional. Input amplitude units are preserved: instrument counts remain counts,
and the package does not remove instrument response or calibrate ground velocity.

## Requirements

- Python **3.11 or newer**.
- pip or [uv](https://docs.astral.sh/uv/getting-started/installation/) for package
  installation; uv for the source-checkout workflow.
- An SDS archive containing daily miniSEED files for the requested channel.
- Read access to the archive and write access to the output directory.
- Git when cloning the source repository.

Dependencies, including ObsPy, NumPy, pandas, Matplotlib, and PyYAML, are installed
automatically. Dependency requirements are defined in [pyproject.toml](pyproject.toml).

## Installation

For the uv workflows below, install uv using the
[official installation guide](https://docs.astral.sh/uv/getting-started/installation/),
which includes instructions for Windows, macOS, and Linux.

### From PyPI

The package is available on [PyPI](https://pypi.org/project/rsam/).
Install it with pip in your activated Python environment (a virtual environment
is recommended):

```shell
pip install rsam
rsam --help
```

Or add it to a uv-managed project:

```shell
uv add rsam
uv run rsam --help
```

For standalone command-line use, install it as a uv tool:

```shell
uv tool install rsam
rsam --help
```

`uv tool install rsam` creates an isolated environment for the command-line tool.
`pip install rsam` installs into the active Python environment, making both the
command and Python imports available there.

Use `uv run rsam ...` in a uv project or source checkout. With a pip or uv tool
installation, use `rsam ...` directly. For Python imports, use `pip install rsam`
in your Python environment or `uv add rsam` in your project.

### From source

```shell
git clone https://github.com/martanto/rsam.git
cd rsam
uv sync
uv run rsam --help
```

Development tools and tests are included by default:

```shell
uv sync
```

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

### Python

Save this as `example.py` and run `uv run example.py`. Replace `data/sds` with
your archive root and choose dates covered by your data.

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
    window="10min",
    metrics=["mean"],
    output_dir="output",
    n_jobs=2,
)

# Optional: both bounds are in Hz; the upper bound must be below Nyquist.
processor.filter(lower_freq=1.0, higher_freq=10.0, corners=4)
processor.run()

print(processor.df.head())
print(processor.output_file)

# Optional: save a PNG when there are qualifying observations.
if not processor.df.empty:
    processor.plot(show=False)
```

Date bounds are inclusive UTC archive days and may be equal for a single day.
Output timestamps represent UTC and have no timezone suffix. The default daily
completion threshold is `0.5`; windows use the available valid samples without
a separate per-window completion threshold. Gaps are not filled with zeros.

### Command line

Calculate a date range with an optional bandpass filter:

```shell
uv run rsam calculate --nslc VG.OJN..EHZ --sds-dir data/sds --start-date 2025-01-01 --end-date 2025-01-03 --metric mean --lower-freq 1 --higher-freq 10 --n-jobs 2
```

Calculate today, or three days total including today, without plotting:

```shell
uv run rsam calculate today --nslc VG.OJN..EHZ --sds-dir data/sds
uv run rsam calculate previous --days 3 --nslc VG.OJN..EHZ --sds-dir data/sds
```

Load a saved YAML configuration:

```shell
uv run rsam calculate --from-config config.yaml
uv run rsam calculate today --from-config config.yaml --overwrite
uv run rsam calculate previous --days 3 --from-config config.yaml --overwrite
```

Explicit CLI options override file settings. `today` and `previous` ignore
saved date bounds. `--days 3` includes today and the two preceding UTC days.
Existing daily CSVs are reused by default; add `--overwrite` to incorporate new
samples when repeating a calculation. Today's data can fall below the full-day
completion threshold, especially early in the day.

### Worker count (`n_jobs` / `--n-jobs`)

`n_jobs` controls how many daily jobs `run()` processes concurrently. It defaults
to `1`, which runs sequentially. A positive value such as `2` requests that many
worker processes. Negative values follow joblib conventions: `-1` requests all
available CPUs, `-2` requests all but one, and so on. `0` is invalid.

All requests are capped at `max(1, cpu_count() - 2)`, using the CPU count available
to joblib. This reserves two CPUs when possible; even `-1` obeys the cap. For
example, on eight available CPUs, both `n_jobs=8` and `n_jobs=-1` use six workers.
On machines with three or fewer available CPUs, processing stays sequential.
The effective worker count is available as `processor.n_jobs`.

Use `n_jobs=2` in Python, `--n-jobs 2` on the command line, or `n_jobs: 2` in a
YAML configuration. Parallel processing operates across days, so a single-day
request has only one daily job to process. Each worker limits supported native
thread pools to one thread.

## SDS directory

`sds_dir` / `--sds-dir` is the archive root **above the year directories**. The
processor expects one daily miniSEED file at:

```text
<sds_dir>/<YEAR>/<NET>/<STA>/<CHA>.<TYPE>/<NET>.<STA>.<LOC>.<CHA>.<TYPE>.<YEAR>.<DDD>
```

For `VG.OJN..EHZ`, January 1, 2025, and the default type `D`:

```text
data/sds/
└── 2025/
    └── VG/
        └── OJN/
            └── EHZ.D/
                └── VG.OJN..EHZ.D.2025.001
```

| Part   | Meaning                                                     | Example        |
| ------ | ----------------------------------------------------------- | -------------- |
| `NET`  | Network code                                                | `VG`           |
| `STA`  | Station code                                                | `OJN`          |
| `LOC`  | Location code; may be empty                                 | `""` or `"00"` |
| `CHA`  | Channel code                                                | `EHZ`          |
| `TYPE` | SDS type, configured with `channel_type` / `--channel-type` | `D`            |
| `YEAR` | Four-digit UTC year                                         | `2025`         |
| `DDD`  | Three-digit day of year, from `001` to `366`                | `001`          |

An empty location preserves the double dot in `VG.OJN..EHZ`; location `00`
uses `VG.OJN.00.EHZ`. Quote paths with spaces, for example
`--sds-dir "D:\Seismic Data\sds"`. Source waveform files are preserved.

## Output and plotting

`run()` saves daily CSVs, a combined CSV, and `config.yaml` under
`<output_dir>/<NET.STA.LOC.CHA>/<processing-settings>/`. The settings directory
records the filter and window. If no data qualifies, the combined CSV contains
column headers only.

Restore these settings, including the optional filter, directly from the saved
file with `processor = RSAM.from_config("path/to/config.yaml")`. This also accepts
a `pathlib.Path` or an existing `RsamConfig` instance. Call `processor.run()` to
process the configured dates again.

Plot the `mean` column from an existing combined CSV:

```python
from rsam.plot.plot_rsam import PlotRsam

plotter = PlotRsam.from_csv("combined.csv").set_config(title="OJN RSAM").plot()
png_path = plotter.save(output_dir="output/figures", filename="ojn_rsam")
pdf_path = plotter.save(
    output_dir="output/figures", filename="ojn_rsam", file_type="pdf"
)
```

The current plotter shows mean amplitudes with centered 6-hour and 24-hour
medians and labels the amplitude axis as counts. `show()` returns a Matplotlib
figure without opening a window. `run()` calculates and saves data; plotting
is a separate call. Only `calculate` accepts the CLI `--plot` option.

## Documentation

| Document                               | Contents                                                        |
| -------------------------------------- | --------------------------------------------------------------- |
| [Wiki home](wiki/Home.md)              | Requirements, installation, workflow, SDS layout, and outputs   |
| [API reference](wiki/API-Reference.md) | Public Python APIs, argument types, defaults, and return values |
| [CLI reference](wiki/CLI-Reference.md) | All commands, options, configuration files, and examples        |

These pages are also available on the [GitHub Wiki](https://github.com/martanto/rsam/wiki).

## License

Released under the [MIT license](LICENSE).
