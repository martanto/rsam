# CLI reference

Run commands with `uv run rsam ...` in a uv project or source checkout. With a
pip or uv tool installation, use `rsam ...` directly. See
[Home](Home#installation) for installation instructions.

All automatically selected dates use **UTC**, including `today` and `previous`.
Source waveforms are read from a local SDS archive and preserved. Input amplitude
units are retained; instrument response is not removed.

## Commands

| Command | Description | Date selection | Plotting |
| --- | --- | --- | --- |
| `uv run rsam --help` | Show root options and available commands. | None | No |
| `uv run rsam --version` | Print the installed package version. | None | No |
| `uv run rsam calculate ...` | Calculate daily and combined statistics for one channel. | Explicit inclusive dates, or dates from config | Optional `--plot` |
| `uv run rsam calculate today ...` | Calculate today's archive day only. | Today, regardless of saved dates | No plotting option |
| `uv run rsam calculate previous --days N ...` | Calculate `N` days total, including today. | Today minus `N - 1` days through today | No plotting option |

Every calculation command supports `--help`:

```shell
uv run rsam calculate --help
uv run rsam calculate today --help
uv run rsam calculate previous --help
```

## Calculate a date range

```shell
uv run rsam calculate --nslc VG.OJN..EHZ --sds-dir data/sds --start-date 2025-01-01 --end-date 2025-01-03 --metric mean
```

Both endpoint archive days are included. Equal dates process one day; an end
before the start is rejected. Without a config file, `--nslc`, `--sds-dir`,
`--start-date`, and `--end-date` are required.

| Additional option | Type | Default | Description |
| --- | --- | --- | --- |
| `--start-date` | `YYYY-MM-DD` | Required unless supplied by config | Inclusive first UTC archive day. |
| `--end-date` | `YYYY-MM-DD` | Required unless supplied by config | Inclusive last UTC archive day; must be on or after the start. |
| `--plot` | Flag | `False` | Save a PNG after calculation when data qualifies. Selected metrics must include `mean`. |

Filter the waveform and save a plot:

```shell
uv run rsam calculate --nslc VG.OJN..EHZ --sds-dir data/sds --start-date 2025-01-01 --end-date 2025-01-03 --metric mean --lower-freq 1 --higher-freq 10 --corners 4 --plot
```

Filtering is disabled unless both frequency bounds are supplied, or an enabled
filter is restored from configuration. Bounds are in Hz and must satisfy
`0 < lower < higher`; the upper bound must be below half the waveform sample rate.

## Calculate today

```shell
uv run rsam calculate today --nslc VG.OJN..EHZ --sds-dir data/sds --metric mean
uv run rsam calculate today --from-config config.yaml --overwrite
```

Place calculation options **after `today`**. The command selects today's UTC
archive day once per invocation. It ignores saved `start_date` and `end_date`
values and does not accept date options or `--plot`.
It uses the same calculation path as `calculate previous --days 1`.

The default completeness threshold still requires half of a full UTC day of
finite, unmasked observations. Early runs can produce header-only results.
Use `--minimum-completion-ratio` to select the coverage policy appropriate for
your workflow. Add `--overwrite` to refresh an existing daily CSV with new data.

## Calculate recent days

```shell
uv run rsam calculate previous --days 3 --nslc VG.OJN..EHZ --sds-dir data/sds --metric mean
uv run rsam calculate previous --days 3 --from-config config.yaml --overwrite
```

Place calculation options **after `previous`** in `rsam calculate previous`.

| Additional option | Type | Default | Description |
| --- | --- | --- | --- |
| `--days` | Positive integer | Required | Total UTC archive days, including today. |

If today is December 4, `--days 3` processes December 2, 3, and 4. `--days 1`
processes only today. Zero, negative, fractional, and out-of-range values are
rejected. Month boundaries, year boundaries, and leap days follow calendar dates.

Saved date bounds are ignored. This command calculates without plotting and
does not accept `--plot`, `--start-date`, or `--end-date`.

## Shared options

These options apply to `calculate`, `calculate today`, and `calculate previous`.
Defaults below apply when the option is absent from both the CLI and config.

| Option | Type | Default | Description |
| --- | --- | --- | --- |
| `--from-config` | Existing readable file path | None | Load `.yaml`, `.yml`, or `.json` settings. Explicit CLI values override file values. |
| `--nslc` | String | Required unless supplied by config | `NET.STA.LOC.CHA`; codes must be alphanumeric and only the location may be empty. |
| `--sds-dir` | Existing readable directory | Required unless supplied by config | SDS archive root above the year directories. |
| `--window` | Pandas interval string | `10min` | Positive aggregation interval, for example `5min`, `10min`, or `1h`. |
| `--metric` | Choice: `min`, `max`, `mean`, `median`, `std` | All metrics | Repeat for multiple statistics. Explicit values replace the saved metric selection. |
| `--channel-type` | String | `D` | SDS directory and filename type. |
| `--minimum-completion-ratio` | Finite float in `[0, 1]` | `0.5` | Required fraction of valid observations in a full 24-hour day. |
| `--output-dir` | Directory path | `output` under the anchor directory | Output root; created by processing. |
| `--root-dir` | Directory path | Current working directory | Anchor for relative output paths. Does not anchor the input SDS directory. |
| `--overwrite` | Flag | `False` | Recompute daily CSVs that would otherwise be reused. |
| `--n-jobs` | Nonzero integer | `1` | Worker request; negative values follow joblib conventions, subject to the processor's CPU cap. |
| `--verbose` | Flag | `False` | Log detailed progress. |
| `--lower-freq` | Float, Hz | None | Lower bandpass bound; requires `--higher-freq`. |
| `--higher-freq` | Float, Hz | None | Upper bandpass bound; requires `--lower-freq`. |
| `--corners` | Positive integer | `4` | Bandpass filter order. |
| `--help` | Flag | `False` | Show help and exit without processing. |

For several metrics and parallel processing:

```shell
uv run rsam calculate previous --days 3 --nslc VG.OJN.00.EHZ --sds-dir "D:\Seismic Data\sds" --metric mean --metric max --n-jobs 4 --verbose
```

`--n-jobs 1` (the default) runs sequentially. Positive values request that many
worker processes for daily jobs. Negative values follow joblib conventions:
`--n-jobs -1` requests all available CPUs, `--n-jobs -2` all but one, and so on.
`--n-jobs 0` is invalid.

All requests are capped at `max(1, cpu_count() - 2)`, using joblib's available
CPU count. This reserves two CPUs when possible, including for `-1`. On eight
available CPUs, `--n-jobs 8` and `--n-jobs -1` both use six workers; on three or
fewer CPUs, processing stays sequential. Parallel processing operates across
days, so a single-day request has only one daily job to process.

## Configuration files

Use the `config.yaml` saved by a previous run or create a file with these keys:

```yaml
network: VG
station: OJN
location: ""
channel: EHZ
sds_dir: data/sds
start_date: "2025-01-01"
end_date: "2025-01-03"
window: 10min
metrics: [mean, max]
channel_type: D
minimum_completion_ratio: 0.5
output_dir: output
root_dir: null
overwrite: false
n_jobs: 1
verbose: false
filter_enabled: true
lower_freq: 1.0
higher_freq: 10.0
corners: 4
```

The YAML schema uses separate `network`, `station`, `location`, and `channel`
fields, rather than `nslc`. Use `metrics`, rather than the CLI spelling `metric`.
Quote location codes such as `"00"`. Dates may be quoted or unquoted YAML dates.
`metrics` accepts a single string, a list of strings, or `null` for all metrics.
Filter bounds are restored only when `filter_enabled: true`; an enabled saved
filter must have both frequency bounds. Metadata fields `version` and `saved_at`
are accepted and do not become processing arguments. Unknown fields are ignored.

```shell
uv run rsam calculate --from-config config.yaml --window 5min --metric mean --n-jobs 2
uv run rsam calculate today --from-config config.yaml --overwrite
uv run rsam calculate previous --days 3 --from-config config.yaml --overwrite
```

Explicit options take precedence regardless of their order within a command.
Boolean flags set their values to true; edit the config to disable a saved true
setting. Omitted settings use the configuration defaults. `--days` is a CLI
option and must still be supplied to `previous`.

Relative input paths resolve from the **working directory**, not the config
file's directory. Relative output paths use `root_dir` when supplied, otherwise
the working directory. An absolute `output_dir` is used directly.

For the full Python configuration API and field types, see
[Configuration](API-Reference#configuration).

## Outputs and exit codes

| Output | Behavior |
| --- | --- |
| Daily CSVs | `<output_dir>/<NSLC>/<processing-settings>/daily/YYYY-MM-DD.csv`; compatible existing files are reused unless `--overwrite` is set. |
| Combined CSV | `<output_dir>/<NSLC>/<processing-settings>/<NSLC>_<start>_<end>.csv`; rewritten for each invocation. |
| Configuration | `config.yaml` beside the combined CSV records current settings, including automatically selected dates. |
| Plot | With `calculate --plot` and nonempty data, a PNG is saved in the processing-settings directory. |
| Console | Prints `Combined CSV: <path>` and reports header-only results when nothing qualifies. Logs are written to stderr. |
| Missing data | No zero filling; missing or insufficient days do not generate new daily CSVs. A header-only combined CSV is still written when the result is empty. |

Unfiltered settings directories are named `not-filtered_<window>`. Filtered
settings directories are named
`filtered_<lower>-<higher>_corners-<corners>_window-<window>`.
See [Home](Home#sds-archive) for the required input archive paths.

| Exit code | Meaning |
| --- | --- |
| `0` | Calculation completed, including header-only results; also help/version output. |
| `1` | Reported processing or filesystem error during processor construction, filtering, running, or plotting. |
| `2` | Invalid usage, option value, or configuration input caught by CLI validation. |

With [PR #1](https://github.com/martanto/rsam/pull/1) (pending merge), CLI plots
use the default centered `6h` and `1d` median curves. To customize
median intervals, colors, axis settings, markers, or the legend, use
`RSAM.plot(...)` or load the combined CSV with `PlotRsam.from_csv(...)` in Python.
These appearance settings have no CLI options and are not saved in
`config.yaml`. See the [plotting API](API-Reference#plotting).
