# API reference

This reference describes the public Python APIs in the current source checkout.
Private names beginning with `_` are omitted, except constructors. `self` and
`cls` are implicit and are not listed as arguments. `required` means no default;
`Self` means the class on which the method is called. Types use Python 3.11 syntax.

For installation and waveform layout, see [Home](Home). Command-line entry points
are documented in the [CLI reference](CLI-Reference).

## RSAM processor

Import with `from rsam import RSAM`.

| Function or property | Short description | Arguments: type and default | Returns |
| --- | --- | --- | --- |
| `RSAM(...)` | Configure one channel, inclusive UTC archive dates, metrics, and output. | See constructor table below. | `RSAM` |
| `RSAM.from_config(...)` | Restore saved constructor settings and an enabled bandpass filter. | `config: RsamConfig` — required | `Self` |
| `RSAM.filter(...)` | Configure a causal bandpass for subsequent calculations. | `lower_freq: float` — required; `higher_freq: float` — required; `corners: int = 4` | `Self` |
| `RSAM.calculate(...)` | Calculate one UTC day's statistics; optionally save a daily CSV. Does not update `df`, `files`, or `missing_files`. | `date: str \| datetime` — required; `output_file: str \| None = None` | `pd.DataFrame` |
| `RSAM.to_series(...)` | Static method: subtract the valid sample mean and take absolute values without modifying the trace. | `trace: obspy.Trace` — required | `pd.Series` |
| `RSAM.run()` | Process all scheduled days, collect results, and save combined CSV and configuration. | None | `Self` |
| `RSAM.plot(...)` | Plot the latest combined `mean` results and optionally save a figure. | See plot arguments below. | `PlotRsam` |
| `RSAM.config` | Property: independent snapshot of current constructor and filter settings. | None | `RsamConfig` |
| `RSAM.jobs` | Cached property: chronological daily jobs. | None | `list[tuple[int, pd.Timestamp]]` |

### Constructor arguments

| Argument | Type | Default | Description |
| --- | --- | --- | --- |
| `station` | `str` | required | Station code; converted to uppercase. |
| `channel` | `str` | required | Channel code; converted to uppercase. |
| `location` | `str` | required | Location code; use `""` for an empty location. |
| `start_date` | `str` | required | First UTC archive day, `YYYY-MM-DD`. |
| `end_date` | `str` | required | Last UTC archive day, inclusive; may equal `start_date`. |
| `sds_dir` | `str` | required | Archive root above the year directories. |
| `channel_type` | `str` | `"D"` | SDS directory and filename type. |
| `network` | `str` | `"VG"` | Network code; converted to uppercase. |
| `window` | `str` | `"10min"` | Pandas resampling interval; normalized to lowercase. |
| `metrics` | `str \| list[str] \| None` | `None` | One or more supported names; `None` selects all. Duplicates are removed. |
| `minimum_completion_ratio` | `float` | `0.5` | Required fraction of finite, unmasked samples in a full day, in `[0, 1]`. |
| `output_dir` | `str \| None` | `None` | Output root; `None` selects `output` under the anchor directory. |
| `root_dir` | `str \| None` | `None` | Anchor for relative output paths; `None` uses the working directory. |
| `overwrite` | `bool` | `False` | Recalculate existing daily CSVs instead of reusing compatible caches. |
| `n_jobs` | `int` | `1` | Nonzero joblib worker request; negative values follow joblib conventions. |
| `verbose` | `bool` | `False` | Log detailed processing progress. |

`n_jobs` controls concurrent daily jobs in `run()`. The default `1` runs
sequentially; positive values request that many worker processes. Negative values
follow joblib conventions: `-1` requests all available CPUs, `-2` all but one,
and so on. `0` raises `ValueError`.

Workers are capped at `max(1, cpu_count() - 2)`, using joblib's available CPU
count, even for negative requests. On eight available CPUs, `n_jobs=8` and
`n_jobs=-1` both resolve to six workers; on three or fewer CPUs, processing stays
sequential. `processor.n_jobs` holds the effective count. Parallel processing
uses joblib's `loky` processes with supported native thread pools limited to one
thread per worker. A single-day request has only one daily job to process.

Filtering is disabled until `filter()` is called. Frequencies must be finite and
satisfy `0 < lower_freq < higher_freq`; the upper bound must also be below the
waveform's Nyquist frequency when processing. `corners` must be a positive integer.

### RSAM.plot arguments

| Argument | Type | Default | Description |
| --- | --- | --- | --- |
| `title` | `str \| None` | `None` | Figure title; `None` derives it from the channel and dates. |
| `y_min` | `float` | `0` | Lower amplitude-axis bound. |
| `y_max` | `float \| None` | `None` | Upper bound; `None` uses 1.05 times the maximum mean. |
| `width` | `int` | `12` | Figure width in inches. |
| `height` | `int` | `3` | Figure height in inches. |
| `x_days_interval` | `int` | `2` | Days between major date ticks. |
| `eruption_dates` | `list[str] \| None` | `None` | Eruption markers as `YYYY-MM-DD` dates. |
| `show` | `bool` | `True` | Call the plotter's figure accessor; does not open a window. |
| `save` | `bool` | `True` | Save under the current processing-settings directory. |
| `dpi` | `int` | `300` | Saved figure resolution. |
| `file_type` | `Literal["pdf", "png"]` | `"png"` | Saved format. |

`plot()` requires nonempty `df` and a `mean` column. `run()` itself does not plot
and accepts no plotting arguments.

### Results and processing behavior

| Attribute or behavior | Type or value | Description |
| --- | --- | --- |
| `df` | `pd.DataFrame` | Latest combined results; columns are the selected metrics, indexed by `datetime`. |
| `output_file` | `str \| None` | Combined CSV path after `run()`; `None` before a run. |
| `output_dir` | `str` | Resolved absolute output root. |
| `station_dir` | `str` | Output root plus `NET.STA.LOC.CHA`. |
| `filtered_dir` | `str` | Current processing-settings directory for combined CSV, config, and processor plots. |
| `daily_dir` | `str` | `daily` subdirectory for daily CSVs. |
| `files` | `list[str]` | Saved or reused daily CSV paths; accumulates across runs. |
| `missing_files` | `list[str]` | Missing waveform paths; accumulates across runs. |
| `dates` | `pd.DatetimeIndex` | Inclusive UTC archive days scheduled at construction. |
| `n_days` | `int` | End minus start in days; `0` for a single day. Use `len(jobs)` for the inclusive job count. |
| Metrics | `min`, `max`, `mean`, `median`, `std` | Applied to absolute amplitudes after daily demeaning; `std` is sample standard deviation. |
| Preprocessing | Trim, merge, completeness check, optional filter, daily demean, absolute value | Source files and source traces are preserved. |
| Fixed resampling windows | Left-closed and left-labeled, anchored at UTC midnight | A sample at `00:10:00` starts the next `10min` window. |
| Missing data | Gaps, masks, conflicting overlaps, NaNs, and infinities | Excluded from observations; never filled as measured zeros. Filter state restarts at gaps. |
| Completeness | Daily fraction; no per-window threshold | Sparse windows can still produce statistics if the day meets the threshold. |
| Units and timestamps | Input units; timezone-naive UTC | No instrument response removal or unit calibration. |
| Empty result | Header-only combined CSV plus `config.yaml` from `run()` | Missing or insufficient days do not produce new daily CSVs. |
| Numeric output | Metrics rounded to 3 decimal places | Daily CSVs use three fractional digits; combined CSV formatting may omit trailing zeros. |

For `calculate(date, output_file=...)`, the destination's parent directory must
already exist. With `output_file=None`, only the DataFrame is returned.

## Configuration

Import with `from rsam.config import BaseConfig, RsamConfig`.

| Function | Short description | Arguments: type and default | Returns |
| --- | --- | --- | --- |
| `BaseConfig(...)` | Construct serialization metadata. | `version: str` — installed package version, falling back to `"0.0.0"`; `saved_at: str` — current local ISO timestamp to seconds | `BaseConfig` |
| `BaseConfig.to_dict()` | Serialize all fields recursively. | None | `dict[str, Any]` |
| `BaseConfig.to_init_kwargs()` | Serialize fields without `version` and `saved_at`. | None | `dict[str, Any]` |
| `BaseConfig.from_dict(...)` | Construct from recognized field names; unknown names are ignored. | `data: dict[str, Any]` — required | `Self` |
| `RsamConfig(...)` | Construct saved RSAM and filter settings. | See fields table below; also accepts the inherited metadata fields above. | `RsamConfig` |
| `RsamConfig.to_dict()` | Inherited: serialize metadata and all settings. | None | `dict[str, Any]` |
| `RsamConfig.from_dict(...)` | Inherited: construct recognized fields without validating processing settings. | `data: dict[str, Any]` — required | `Self` |
| `RsamConfig.to_init_kwargs()` | Exclude metadata and filter fields; use with `RSAM(**kwargs)`. | None | `dict[str, Any]` |
| `RsamConfig.save(...)` | Write YAML or JSON; create parent directories and refresh `saved_at`. | `path: str` — required; `fmt: Literal["yaml", "json"] \| None = None` | `str` — saved path |
| `RsamConfig.load(...)` | Load YAML or JSON with defaults for omitted fields. | `path: str` — required | `Self` |

### RsamConfig fields

| Argument | Type | Default | Description |
| --- | --- | --- | --- |
| `station` | `str` | `""` | Station code. |
| `channel` | `str` | `""` | Channel code. |
| `location` | `str` | `""` | Location code; quote `"00"` in YAML. |
| `sds_dir` | `str` | `""` | SDS archive root. |
| `start_date` | `str` | `""` | Inclusive first UTC day. |
| `end_date` | `str` | `""` | Inclusive last UTC day. |
| `channel_type` | `str` | `"D"` | SDS type. |
| `network` | `str` | `"VG"` | Network code. |
| `window` | `str` | `"10min"` | Aggregation interval. |
| `metrics` | `str \| list[str] \| None` | `None` | One statistic, a list, or all supported metrics. |
| `minimum_completion_ratio` | `float` | `0.5` | Full-day completeness threshold. |
| `output_dir` | `str \| None` | `None` | Output root. |
| `root_dir` | `str \| None` | `None` | Relative-output anchor. |
| `overwrite` | `bool` | `False` | Replace cached daily CSVs. |
| `n_jobs` | `int` | `1` | Worker request. |
| `verbose` | `bool` | `False` | Detailed logging. |
| `filter_enabled` | `bool` | `False` | Restore the saved filter through `RSAM.from_config()`. |
| `lower_freq` | `float \| None` | `None` | Lower frequency in Hz. |
| `higher_freq` | `float \| None` | `None` | Upper frequency in Hz. |
| `corners` | `int` | `4` | Filter order. |

`load()` and `save()` infer the format from `.yaml`, `.yml`, or `.json`, ignoring
extension case. An explicit `fmt` must match the suffix. Non-mapping content is
rejected; an empty document uses defaults. A config is a settings container;
processing still requires valid channel, archive, and date values.

`RSAM.from_config(config)` restores an enabled filter and rejects missing filter
bounds. `RSAM(**config.to_init_kwargs())` does not restore filtering. Relative
paths are interpreted from the working directory, with `root_dir` anchoring
relative output paths; loading a file does not change the working directory.

```python
from rsam import RSAM
from rsam.config import RsamConfig

config = RsamConfig.load("config.yaml")
processor = RSAM.from_config(config).run()
```

## Plotting

Import with `from rsam.plot.plot_rsam import PlotRsam`.

| Function | Short description | Arguments: type and default | Returns |
| --- | --- | --- | --- |
| `PlotRsam(...)` | Validate datetime-indexed data containing `mean`, optionally slice dates, and sort rows. | `df: pd.DataFrame` — required; `start_date: str \| None = None`; `end_date: str \| None = None`; `overwrite: bool = True`; `verbose: bool = False` | `PlotRsam` |
| `PlotRsam.from_csv(...)` | Read CSV with `datetime` and `mean` columns and initialize a plotter. | `csv_file: str \| os.PathLike[str]` — required; `start_date: str \| None = None`; `end_date: str \| None = None`; `overwrite: bool = True`; `verbose: bool = False` | `Self` |
| `PlotRsam.set_config(...)` | Replace figure appearance settings. | See settings table below. | `Self` |
| `PlotRsam.add_eruptions(...)` | Append valid eruption dates inside the selected data range; skip dates outside it. | `dates: list[str]` — required, in `YYYY-MM-DD` format | `Self` |
| `PlotRsam.plot()` | Create a mean-amplitude scatter plot and centered 6-hour and 24-hour median curves. | None | `Self` |
| `PlotRsam.save(...)` | Save the current figure, replacing the destination if it exists. | `output_dir: str \| None = None`; `filename: str \| None = None`; `dpi: int = 300`; `file_type: Literal["pdf", "png"] = "png"` | `str` — saved path |
| `PlotRsam.show()` | Return the current Matplotlib figure without opening a window. | None | `matplotlib.figure.Figure` |

### PlotRsam.set_config arguments

| Argument | Type | Default | Description |
| --- | --- | --- | --- |
| `title` | `str \| None` | `None` | `None` uses `"RSAM"`. |
| `width` | `float` | `12.0` | Figure width in inches. |
| `height` | `float` | `3.0` | Figure height in inches. |
| `rolling_window` | `str` | `"6h"` | Stored setting; current renderer uses fixed `6h` and `24h` median windows. |
| `x_days_interval` | `int` | `2` | Days between major date ticks. |
| `x_label_fontsize` | `int` | `6` | Date tick text size in points. |
| `x_label_rotation` | `int` | `-15` | Date tick rotation in degrees. |
| `y_min` | `float` | `0` | Lower amplitude limit. |
| `y_max` | `float \| None` | `None` | `None` uses 1.05 times the maximum mean. |
| `marker_symbol` | `str` | `"o"` | Matplotlib scatter symbol. |
| `marker_size` | `int` | `2` | Scatter marker area in points squared. |
| `marker_color` | `str` | `"black"` | Scatter color. |
| `marker_alpha` | `float` | `0.1` | Scatter opacity. |
| `legend_n_cols` | `int` | `4` | Legend columns. |
| `legend_fontsize` | `int` | `6` | Legend text size in points. |
| `legend_frameon` | `bool` | `False` | Draw the legend frame. |

### Plotting behavior

| Item | Current behavior |
| --- | --- |
| `figure` | `None` before `plot()`, then the current Matplotlib figure. Call `plot()` before `save()` or `show()`. |
| Date selection | `start_date` selects midnight and `end_date` selects 23:59:59. These bounds must lie inside the actual input time range; omitting them uses all rows. |
| Default save directory | `output/figures` under the working directory; directories are created when saving. |
| Default filename | `RSAM_<first-date>_<last-date>`, with the selected `file_type` appended. Supply `filename` without an extension. |
| Overwrite flag | Stored by the constructor; saving currently replaces existing files regardless of this flag. |
| Labels | Amplitude axis is `Count`; scatter legend is `10min` even for other input cadences. |
| Rolling curves | Centered `6h` and `24h` medians; `rolling_window` is stored but does not change them. |
| Calibration | No unit conversion or instrument calibration. |

## Data classes

Import plotting settings from `rsam.dataclass.config_plot` and worker results
from `rsam.dataclass.job_result`.

| Constructor | Short description | Arguments: type and default |
| --- | --- | --- |
| `Marker(...)` | Scatter-marker appearance. | `symbol: str = "o"`; `size: int = 2`; `color: str = "black"`; `alpha: float = 0.1` |
| `Legend(...)` | Legend appearance. | `n_cols: int = 4`; `fontsize: int = 6`; `frameon: bool = False` |
| `ConfigPlot(...)` | Complete plot settings; all constructor fields are listed below. | See fields table below. |
| `JobResult(...)` | Frozen daily-worker result container; field bindings cannot be reassigned. | `output_file: str \| None = None`; `missing_file: str \| None = None`; `dataframe: pd.DataFrame \| None = None` |

### ConfigPlot fields

| Argument | Type | Default | Description |
| --- | --- | --- | --- |
| `title` | `str \| None` | `None` | Figure title. |
| `width` | `float` | `12.0` | Width in inches. |
| `height` | `float` | `3.0` | Height in inches. |
| `rolling_window` | `str` | `"6h"` | Stored rolling interval; currently unused by the renderer. |
| `x_days_interval` | `int` | `2` | Days between ticks. |
| `x_label_fontsize` | `int` | `6` | Date text size. |
| `x_label_rotation` | `int` | `-15` | Date rotation in degrees. |
| `y_min` | `float` | `0` | Lower amplitude bound. |
| `y_max` | `float \| None` | `None` | Automatic upper bound when `None`. |
| `marker` | `Marker` | New `Marker()` per instance | Scatter appearance. |
| `legend` | `Legend` | New `Legend()` per instance | Legend appearance. |

## Utilities

Import these functions from `rsam.utils`. Date helpers return Python `datetime`
objects; the processing convention is UTC archive dates.

| Function | Short description | Arguments: type and default | Returns |
| --- | --- | --- | --- |
| `ensure_dir(...)` | Create a directory and missing parents; an empty path does nothing. | `path: str` — required | `str` — input path |
| `to_datetime(...)` | Parse `YYYY-MM-DD` or return an existing datetime unchanged. | `date: str \| datetime` — required; `variable_name: str \| None = None` | `datetime` |
| `sort_dates(...)` | Sort dates chronologically and choose the output representation. | `dates: list[str] \| list[datetime]` — required; `as_datetime: bool = False` | `list[str]` when false, `list[datetime]` when true |
| `normalize_dates(...)` | Normalize the first day to 00:00:00 and the last to 23:59:59. | `start_date: str \| datetime` — required; `end_date: str \| datetime` — required | `tuple[datetime, datetime, str, str]` — start, end, formatted start, formatted end |
| `validate_date_ranges(...)` | Parse and validate a range, allowing equal endpoints and rejecting reversed dates. | `start_date: str \| datetime` — required; `end_date: str \| datetime` — required | `tuple[datetime, datetime, int]` — start, end, difference in days |
| `resolve_output_dir(...)` | Use an absolute output directly or resolve a relative output against its anchor. | `output_dir: str \| None` — required; `root_dir: str \| None` — required; `default_subpath: str` — required | `str` |
| `slugify(...)` | Lowercase text, replace whitespace/underscores, and remove unsupported characters. | `text: str` — required; `hyphen: str = "-"` | `str` |
| `get_completeness(...)` | Count finite, unmasked samples against a 24-hour day; measured zeros count as data. | `stream_or_trace: obspy.Stream \| obspy.Trace` — required | `float` in `[0, 1]` |

`get_completeness()` expects input already trimmed to the target day. It copies
streams before merging without gap filling and rejects multiple channels or
inconsistent sampling rates. It preserves source waveforms.

## Logging

Import from `rsam.logger`. The module configures a shared Loguru logger with
console and file handlers. Set `DISABLE_LOGGING=1` before import to suppress
handler setup; worker processes inherit the environment setting.

| Function | Short description | Arguments: type and default | Returns |
| --- | --- | --- | --- |
| `get_logger()` | Access the shared logger. | None | `loguru.Logger` |
| `get_category_logger(...)` | Bind a category to each emitted record. Register the category for a dedicated file. | `category: str` — required | `loguru.Logger` |
| `register_error_category(...)` | Register or update a category file and rebuild handlers. | `name: str` — required; `level: str = "WARNING"`; `retention: str = "90 days"` | `None` |
| `set_log_level(...)` | Rebuild handlers with a new console level; file levels are retained. | `level: str` — required | `None` |
| `set_log_directory(...)` | Set the log directory, create it, and rebuild handlers. | `log_dir: str` — required | `None` |
| `disable_logging()` | Remove all handlers and set the inherited environment flag. | None | `None` |
| `enable_logging()` | Restore handlers after logging was disabled. | None | `None` |

### Constants and metadata

| Name | Type or value | Description |
| --- | --- | --- |
| `rsam.constants.METRICS` | `list[str] = ["min", "max", "mean", "median", "std"]` | Supported statistics in their default order. |
| `rsam.constants.NATURE_COLORS` | `dict[str, str]` | Named plotting colors: blue, orange, red, green, purple, brown, pink, gray, olive, and cyan. |
| `rsam.logger.logger` | `loguru.Logger` | Shared configured logger instance. |
| `rsam.logger.DEFAULT_LOG_DIR` | `str` | Current file-log directory; initially `<working-directory>/logs`. |
| `rsam.__version__` | `str` | Installed distribution version. |
| `rsam.__author__` | `"Martanto"` | Package author. |
| `rsam.__author_email__` | `"martanto@live.com"` | Author contact. |
| `rsam.__license__` | `"MIT"` | Package license. |
| `rsam.__copyright__` | `"Copyright (c) 2026, Martanto"` | Copyright metadata. |
| `rsam.__url__` | `"https://github.com/martanto/rsam"` | Source repository. |
