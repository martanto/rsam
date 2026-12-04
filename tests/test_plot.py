"""Plotting contracts tested with synthetic RSAM data and real exports."""

import os
import sys
import struct
import subprocess
from pathlib import Path

os.environ["MPLBACKEND"] = "Agg"

import numpy as np
import pandas as pd
import pytest
from matplotlib import pyplot as plt
from bokeh.models import Span, HoverTool, FixedTicker, GlyphRenderer
from obspy import Trace, Stream, UTCDateTime

from rsam import RSAM
from rsam.plot import PlotStatic, PlotInteractive


@pytest.fixture(params=[PlotStatic, PlotInteractive])
def plot_class(request):
    yield request.param
    plt.close("all")


@pytest.fixture
def frame():
    return pd.DataFrame(
        {"mean": [0.0, 2.0, np.nan, 10.0, 14.0],
         "median": [1.0, 3.0, np.nan, 9.0, 13.0]},
        index=pd.date_range("2025-01-01", periods=5, freq="10min", name="datetime"),
    )


@pytest.fixture
def processor(tmp_path, monkeypatch):
    monkeypatch.setenv("DISABLE_LOGGING", "1")
    return RSAM(
        station="OJN", channel="EHZ", location="00",
        start_date="2025-01-01", end_date="2025-01-02",
        sds_dir=str(tmp_path), output_dir=str(tmp_path / "output"),
        minimum_completion_ratio=3 / 86400,
    )


def write_waveform(processor):
    trace = Trace(
        data=np.array([-2, 2, -2, 2], dtype=np.int32),
        header={
            "network": processor.network, "station": processor.station,
            "location": processor.location, "channel": processor.channel,
            "starttime": UTCDateTime("2025-01-01T00:09:58"), "sampling_rate": 1.0,
        },
    )
    path = Path(processor._get_filepath(pd.Timestamp("2025-01-01")))
    path.parent.mkdir(parents=True, exist_ok=True)
    Stream([trace]).write(str(path), format="MSEED")


def series_values(plotter):
    if isinstance(plotter, PlotStatic):
        return [np.asarray(line.get_ydata(), dtype=float) for line in plotter.axes.lines
                if not line.get_label().startswith("_")]
    return [np.asarray(renderer.data_source.data["value"], dtype=float)
            for renderer in plotter.figure.renderers
            if isinstance(renderer, GlyphRenderer) and renderer.glyph.__class__.__name__ == "Line"]


def test_raw_and_rolling_values_preserve_gaps_and_source(plot_class, frame, tmp_path):
    original = frame.copy(deep=True)
    plotter = plot_class(frame, output_dir=tmp_path)
    assert plotter.plot("mean", rolling_window="1h") is plotter
    raw, rolling = series_values(plotter)
    np.testing.assert_allclose(raw, [0, 2, np.nan, 10, 14], equal_nan=True)
    np.testing.assert_allclose(rolling, [0, 1, np.nan, 10, 12], equal_nan=True)
    pd.testing.assert_frame_equal(frame, original)


def test_selected_series_sorting_and_no_inserted_timestamps(plot_class, frame):
    subset = frame.iloc[[4, 0, 1]]
    plotter = plot_class(subset).plot(["median", "mean", "mean"])
    assert len(plotter.df) == 3
    median, mean = series_values(plotter)
    np.testing.assert_allclose(median, [1, 3, 13])
    np.testing.assert_allclose(mean, [0, 2, 14])


def test_timezone_conversion(plot_class, frame):
    local = frame.copy()
    local.index = local.index.tz_localize("Asia/Jakarta")
    plotter = plot_class(local).plot()
    assert str(plotter.df.index.tz) == "UTC"
    assert plotter.df.index[0] == pd.Timestamp("2024-12-31T17:00:00Z")
    pd.testing.assert_index_equal(local.index, frame.index.tz_localize("Asia/Jakarta"))


def test_log_masks_nonpositive_and_infinities(plot_class, frame):
    frame["mean"] = [0, -1, np.inf, 2, 4]
    with pytest.warns(UserWarning, match="nonpositive"):
        plotter = plot_class(frame).plot(as_log=True)
    np.testing.assert_allclose(series_values(plotter)[0], [np.nan, np.nan, np.nan, 2, 4],
                               equal_nan=True)
    if isinstance(plotter, PlotStatic):
        assert plotter.axes.get_yscale() == "log"
    else:
        assert plotter.figure.y_scale.__class__.__name__ == "LogScale"


@pytest.mark.parametrize("values", [[np.nan] * 5, [np.inf] * 5])
def test_all_missing_metric_rejected(plot_class, frame, values):
    frame["mean"] = values
    with pytest.raises(ValueError, match="no finite"):
        plot_class(frame).plot()


def test_all_nonpositive_log_rejected(plot_class, frame):
    frame["mean"] = 0.0
    with pytest.warns(UserWarning), pytest.raises(ValueError, match="no positive"):
        plot_class(frame).plot(as_log=True)


@pytest.mark.parametrize("metric", [[], "unknown", ["mean", "unknown"]])
def test_invalid_metric_selection(plot_class, frame, metric):
    with pytest.raises(ValueError, match="metrics"):
        plot_class(frame).plot(metric)


@pytest.mark.parametrize("values", [["x"] * 5, [True] * 5, [1 + 2j] * 5])
def test_non_real_metric_rejected(plot_class, frame, values):
    frame["mean"] = values
    with pytest.raises(ValueError, match="real numeric"):
        plot_class(frame).plot()


@pytest.mark.parametrize("options", [
    {"rolling_window": "0min"}, {"rolling_window": "-1h"},
    {"rolling_window": "garbage"}, {"day_interval": 0},
    {"eruption_dates": ["bad-date"]}, {"eruption_dates": ["NaT"]},
])
def test_invalid_options(plot_class, frame, options):
    with pytest.raises(ValueError):
        plot_class(frame).plot(**options)


def test_invalid_timestamp_values(plot_class, frame):
    duplicated = pd.concat([frame, frame.iloc[:1]])
    with pytest.raises(ValueError, match="unique"):
        plot_class(duplicated)
    missing = frame.copy()
    missing.index = pd.DatetimeIndex([pd.NaT, *frame.index[1:]])
    with pytest.raises(ValueError, match="NaT"):
        plot_class(missing)


def test_csv_from_actual_combined_result(plot_class, processor, tmp_path):
    write_waveform(processor)
    processor.run()
    plotter = plot_class.from_csv(
        processor.output_file, title="Loaded RSAM", output_dir="figures", root_dir=tmp_path,
        units="counts", verbose=True,
    )
    direct = plot_class(processor.df)
    pd.testing.assert_frame_equal(plotter.df, direct.df, check_freq=False)
    assert plotter.title == "Loaded RSAM"
    assert plotter.units == "counts"
    assert plotter.output_dir == str(tmp_path / "figures")
    assert plotter.figure is None
    assert not (tmp_path / "figures").exists()
    plotter.plot("mean")
    np.testing.assert_allclose(series_values(plotter)[0], [2, 2])


def test_header_only_combined_csv_loads_but_cannot_plot(plot_class, processor):
    processor.run()
    plotter = plot_class.from_csv(processor.output_file)
    assert plotter.df.empty
    with pytest.raises(ValueError, match="empty"):
        plotter.plot()


@pytest.mark.parametrize("contents", ["mean\n1\n", "datetime,mean\nbad,1\n",
                                        "datetime,mean\n,1\n"])
def test_invalid_csv(plot_class, tmp_path, contents):
    path = tmp_path / "combined.csv"
    path.write_text(contents)
    with pytest.raises(ValueError):
        plot_class.from_csv(path)


def test_missing_csv(plot_class, tmp_path):
    with pytest.raises(FileNotFoundError):
        plot_class.from_csv(tmp_path / "missing.csv")


def test_output_resolution_and_real_exports(plot_class, frame, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    assert plot_class(frame).output_dir == str(tmp_path / "output")
    assert plot_class(frame, root_dir=tmp_path / "project").output_dir == str(
        tmp_path / "project" / "output"
    )
    plotter = plot_class(frame, output_dir="figures", root_dir=tmp_path / "project")
    extension = "png" if plot_class is PlotStatic else "html"
    assert plotter.plot().save(f"nested/rsam.{extension}") is plotter
    destination = tmp_path / "project" / "figures" / "nested" / f"rsam.{extension}"
    assert plotter.files[-1] == str(destination)
    assert destination.is_file()
    absolute = tmp_path / "elsewhere" / f"rsam.{extension}"
    plotter.save(absolute)
    assert plotter.files[-1] == str(absolute)
    if plot_class is PlotStatic:
        assert destination.read_bytes().startswith(b"\x89PNG")
        plotter.save("rsam.pdf")
        pdf = Path(plotter.files[-1]).read_bytes()
        assert pdf.startswith(b"%PDF-")
        assert b"/Subtype /Image" not in pdf
    else:
        html = destination.read_text(encoding="utf-8")
        assert "BokehJS" in html
        assert 'src="https://cdn.bokeh.org' not in html
        assert "HoverTool" in html
        assert "WheelZoomTool" in html


def test_eruption_marker_and_tick_configuration(plot_class, frame):
    plotter = plot_class(frame).plot(
        day_interval=2, eruption_dates=["2024-01-01", "2025-01-01T00:10:00Z"],
    )
    if plot_class is PlotStatic:
        assert len(plotter.axes.texts) == 1
        assert "Eruption 2025-01-01" == plotter.axes.texts[0].get_text()
    else:
        spans = list(plotter.figure.select(type=Span))
        assert len(spans) == 1
        assert spans[0].location == pd.Timestamp("2025-01-01T00:10:00Z").value / 1e6
        assert isinstance(plotter.figure.xaxis[0].ticker, FixedTicker)
        assert plotter.figure.select(type=HoverTool)
        assert plotter.figure.legend[0].click_policy == "hide"


def test_interactive_legend_is_inside_and_pairs_rolling_overlays(frame):
    plotter = PlotInteractive(frame).plot(["mean", "median"], rolling_window="1h")
    legend = plotter.figure.legend[0]
    assert legend in plotter.figure.center
    assert legend not in plotter.figure.below
    assert legend.location == "top_left"
    assert legend.ncols == 2
    assert len(legend.items) == 4
    assert legend.click_policy == "hide"


def test_static_legend_is_inside_axes(frame):
    plotter = PlotStatic(frame).plot(["mean", "median"], rolling_window="1h")
    try:
        plotter.figure.canvas.draw()
        legend_box = plotter.axes.get_legend().get_window_extent()
        axes_box = plotter.axes.get_window_extent()
        assert axes_box.contains(legend_box.x0, legend_box.y0)
        assert axes_box.contains(legend_box.x1, legend_box.y1)
    finally:
        plotter.close()


def test_default_canvas_is_16_by_9(plot_class, frame):
    plotter = plot_class(frame).plot()
    if plot_class is PlotStatic:
        np.testing.assert_allclose(plotter.figure.get_size_inches(), [16, 9])
    else:
        assert (plotter.figure.width, plotter.figure.height) == (1280, 720)


def test_custom_dimensions_from_csv(plot_class, frame, tmp_path):
    csv = tmp_path / "combined.csv"
    frame.to_csv(csv)
    width, height = (12, 6.75) if plot_class is PlotStatic else (1600, 900)
    plotter = plot_class.from_csv(csv, width=width, height=height).plot()
    if plot_class is PlotStatic:
        np.testing.assert_allclose(plotter.figure.get_size_inches(), [width, height])
    else:
        assert (plotter.figure.width, plotter.figure.height) == (width, height)


def test_static_png_preserves_canvas_ratio_even_with_tight_global_defaults(frame, tmp_path):
    plotter = PlotStatic(frame, output_dir=tmp_path).plot(
        ["mean", "median"], rolling_window="1h",
    )
    try:
        with plt.rc_context({"savefig.bbox": "tight"}):
            plotter.save("rsam.png", dpi=80)
            assert plt.rcParams["savefig.bbox"] == "tight"
        assert struct.unpack(">II", (tmp_path / "rsam.png").read_bytes()[16:24]) == (1280, 720)
    finally:
        plotter.close()


def test_lifecycle_and_save_guards(plot_class, frame, tmp_path, monkeypatch):
    plotter = plot_class(frame, output_dir=tmp_path)
    with pytest.raises(RuntimeError, match="plot"):
        plotter.save("rsam.png")
    with pytest.raises(RuntimeError, match="plot"):
        plotter.show()
    plotter.plot()
    previous = plotter.figure
    plotter.plot("median")
    assert plotter.figure is not previous
    with pytest.raises(ValueError, match="extension"):
        plotter.save("rsam.txt")
    if plot_class is PlotStatic:
        assert previous not in [plt.figure(number) for number in plt.get_fignums()]
        monkeypatch.setattr(plotter.figure, "show", lambda: None)
        assert plotter.show() is plotter
        assert plotter.close() is plotter
        assert plotter.figure is None
    else:
        opened = []
        monkeypatch.setattr("rsam.plot.bokeh.webbrowser.open", opened.append)
        assert plotter.show() is plotter
        assert opened == [(tmp_path / "rsam.html").as_uri()]


@pytest.mark.parametrize("backend,expected", [
    (None, set()), ("static", {"static"}), ("interactive", {"interactive"}),
    ("both", {"static", "interactive"}),
])
def test_run_backends_use_station_figures(processor, backend, expected, monkeypatch):
    write_waveform(processor)
    monkeypatch.setattr(PlotStatic, "show", lambda self: pytest.fail("Unexpected show"))
    monkeypatch.setattr(PlotInteractive, "show", lambda self: pytest.fail("Unexpected show"))
    try:
        assert processor.run(plot=backend, plot_metrics=["mean", "median"]) is processor
        assert set(processor.plots) == expected
        assert set(processor.plot_files) == expected
        for name, path in processor.plot_files.items():
            assert Path(path).parent == Path(processor.station_dir) / "figures"
            assert "not-filtered_10min" in Path(path).stem
            assert Path(path).exists()
            assert processor.plots[name].files[-1] == path
        if backend is None:
            assert not (Path(processor.station_dir) / "figures").exists()
    finally:
        plt.close("all")


def test_run_reset_and_distinct_processing_filenames(processor):
    write_waveform(processor)
    try:
        processor.run(plot="static", plot_metrics="mean")
        first = processor.plot_files["static"]
        previous = processor.plots["static"].figure
        processor.filter(0.05, 0.4).run(plot="static", plot_metrics="mean")
        assert processor.plot_files["static"] != first
        assert Path(first).exists()
        assert previous not in [plt.figure(number) for number in plt.get_fignums()]
        processor.run()
        assert processor.plots == {}
        assert processor.plot_files == {}
    finally:
        plt.close("all")


@pytest.mark.parametrize("options", [
    {"plot": "unknown"}, {"plot": "static", "plot_metrics": "unknown"},
    {"plot": "static", "plot_rolling_window": "0h"},
    {"plot": "both", "plot_eruption_dates": ["bad"]},
])
def test_run_validates_before_processing(processor, monkeypatch, options):
    monkeypatch.setattr(processor, "_run_job", lambda *args: pytest.fail("Ran a job"))
    with pytest.raises(ValueError):
        processor.run(**options)
    assert not Path(processor.filtered_dir).exists()


def test_empty_run_skips_figures(processor):
    processor.run(plot="both")
    assert processor.plots == {}
    assert processor.plot_files == {}
    assert Path(processor.output_file).exists()
    assert (Path(processor.filtered_dir) / "config.yaml").exists()
    assert not (Path(processor.station_dir) / "figures").exists()


def test_rendering_failure_preserves_calculation_outputs(processor, monkeypatch):
    write_waveform(processor)
    def fail(*args, **kwargs):
        raise OSError("Figure destination unavailable")
    monkeypatch.setattr(PlotStatic, "save", fail)
    with pytest.raises(OSError, match="unavailable"):
        processor.run(plot="static", plot_metrics="mean")
    assert Path(processor.output_file).exists()
    assert (Path(processor.filtered_dir) / "config.yaml").exists()
    assert processor.plot_files == {}


def test_regular_import_does_not_load_plotting_backends():
    result = subprocess.run(
        [sys.executable, "-c",
         "import rsam; import rsam.plot; import sys; "
         "assert 'bokeh' not in sys.modules; "
         "assert 'rsam.plot.matplotlib' not in sys.modules"],
        capture_output=True, text=True, check=False,
    )
    assert result.returncode == 0, result.stderr
