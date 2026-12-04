# rsam

Real-time Seismic Amplitude Measurement (RSAM) is a standard tremor metric in volcano monitoring. For each 10-minute sample, it is the mean of the absolute amplitude of the bandpass-filtered velocity signal in that interval. It rises whenever ground motion increases, whether driven by tremor, earthquake swarms, or sustained jetting, and falls when the volcano is quiet.

## Command line

Install the project with `uv sync`, then calculate statistics for one channel:

```powershell
uv run rsam calculate --nslc VG.OJN..EHZ --sds-dir "D:\Data\OJN" --start-date 2025-01-01 --end-date 2025-01-31 --lower-freq 5 --higher-freq 16 --n-jobs 4 --verbose
```

NSLC means `network.station.location.channel`. An empty location is preserved:
`VG.OJN..EHZ` selects an empty location, while `VG.OJN.00.EHZ` selects `00`.
Both date bounds are inclusive UTC archive days; the end must follow the start.
Filtering is optional and requires both frequency bounds in Hz. Amplitudes
retain the input units; instrument response is not removed.

Use `--window 10min` to select the aggregation interval, `--metric mean` to
select a statistic (repeat `--metric` for multiple), `--output-dir` to choose
the output root, and `--overwrite` to replace cached daily CSVs. By default,
all supported statistics are calculated and existing daily CSVs are reused.
`--minimum-completion-ratio` defaults to `0.5` of a full day.
The command prints the combined CSV path and reports when no data qualifies.
Add `--plot` to save a PNG figure; the selected metrics must include `mean`.
Run `uv run rsam calculate --help` for all options.

## Plotting

Install the project, including Matplotlib and Bokeh, with `uv sync`.
Use `PlotStatic` for PNG and vector PDF figures, or `PlotInteractive` for
browser-based figures with hover, zoom, pan, and clickable legends.
Both backends place the legend inside the upper-left corner of the plot area.

```python
from rsam.plot import PlotStatic, PlotInteractive

# Load the combined CSV produced by RSAM.run().
static = (
    PlotStatic.from_csv(
        "output/VG.OJN.00.EHZ/not-filtered_10min/"
        "VG.OJN.00.EHZ_2025-01-01_2025-01-07.csv",
        title="OJN RSAM",
        output_dir="output/figures",
    )
    .plot(
        ["mean", "median"],
        rolling_window="1h",
        eruption_dates=["2025-01-04"],
    )
    .save("ojn_rsam.png")
    .save("ojn_rsam.pdf")
)
static.close()

# A DataFrame from processor.df can also be passed directly.
interactive = (
    PlotInteractive.from_csv("combined.csv", title="OJN RSAM")
    .plot("mean", as_log=True, day_interval=2)
    .save("ojn_rsam.html")
)
# interactive.show()  # Explicitly save rsam.html and open a browser.
```

`from_csv()` reads the combined CSV's `datetime` column as its index and forwards
other options to the constructor. The input CSV's directory does not determine
where figures are saved. Both constructors accept `output_dir` and `root_dir`,
with the same resolution as `RSAM`: the default is `output` under `root_dir` or
the current directory. Relative save paths are placed in that directory;
absolute paths are used directly. Parent directories are created on save.
Both constructors accept `width` and `height`, defaulting to a 16:9 canvas:
Matplotlib uses `width=16, height=9` in inches; Bokeh uses
`width=1280, height=720` in pixels. Static `.save()` accepts `dpi=150` and
preserves the requested canvas size (2400 × 1350 pixels at the default settings).

```python
PlotStatic(df, width=12, height=6.75).plot("mean").save("rsam.png")
PlotInteractive.from_csv("combined.csv", width=1600, height=900).plot("mean")
```

For automatic export after processing:

```python
processor.run(
    plot="both",  # None (default), "static", "interactive", or "both"
    plot_metrics=["mean"],  # Defaults to processor.metrics.
    plot_rolling_window="1h",
    plot_as_log=False,
    plot_day_interval=2,
    plot_eruption_dates=["2025-01-04"],
)

# Files are written under processor.station_dir / "figures".
print(processor.plot_files)
processor.plots["static"].save("ojn_rsam.pdf")
```

`run()` saves PNG and/or standalone HTML without opening windows or browsers.
Filenames include channel, date range, and processing settings so different
passbands/windows do not collide. `plots` and `plot_files` describe only the
latest run; subsequent runs close old static figures. Empty results skip plotting.
CSV and configuration files remain available if plotting subsequently fails.
HTML files embed Bokeh resources and work offline without a Bokeh server.

Plots preserve the input values and label naive timestamps as UTC; timezone-aware
timestamps are converted to UTC. Pass `units="counts"` or known calibrated units
to customize the amplitude label. Plotting performs no calibration, filtering,
or resampling, and does not modify the source DataFrame.

NaNs break lines, infinities are treated as missing, and measured zeros remain
valid. Entirely omitted timestamps are connected: add explicit NaN rows when a
missing period should appear as a gap. No plotting window or cadence is inferred.
Trailing rolling means restart after missing values and overlay the raw series.
Log scale warns and masks nonpositive values; a selected series without finite
(or positive, on log scale) observations raises `ValueError`.
