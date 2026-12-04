"""CSV construction for the mean amplitude plotter."""

import pandas as pd
import pytest

from rsam.plot.plot_rsam import PlotRsam


def test_from_csv_loads_sorts_and_preserves_missing_amplitudes(tmp_path):
    frame = pd.DataFrame(
        {"mean": [2.0, float("nan"), 0.0], "median": [1.0, 3.0, 0.0]},
        index=pd.DatetimeIndex(
            ["2025-01-02", "2025-01-01T00:10:00", "2025-01-01"],
            name="datetime",
        ),
    )
    csv_file = tmp_path / "rsam.csv"
    frame.to_csv(csv_file)

    plotter = PlotRsam.from_csv(csv_file)

    pd.testing.assert_frame_equal(plotter.df, frame.sort_index())
    assert plotter.figure is None


def test_from_csv_forwards_constructor_options_and_preserves_subclass(tmp_path):
    class CustomPlot(PlotRsam):
        pass

    frame = pd.DataFrame(
        {"mean": [1.0, 2.0, 3.0]},
        index=pd.DatetimeIndex(
            ["2025-01-01", "2025-01-02", "2025-01-03"], name="datetime"
        ),
    )
    csv_file = tmp_path / "rsam.csv"
    frame.to_csv(csv_file)

    plotter = CustomPlot.from_csv(
        str(csv_file),
        start_date="2025-01-02",
        end_date="2025-01-02",
        overwrite=False,
        verbose=True,
    )

    assert isinstance(plotter, CustomPlot)
    pd.testing.assert_frame_equal(plotter.df, frame.iloc[1:2])
    assert plotter.start_date_str == "2025-01-02"
    assert plotter.end_date_str == "2025-01-02"
    assert plotter.overwrite is False
    assert plotter.verbose is True


def test_from_csv_requires_mean_column(tmp_path):
    csv_file = tmp_path / "rsam.csv"
    csv_file.write_text("datetime,median\n2025-01-01,1\n")

    with pytest.raises(ValueError, match="'mean' column"):
        PlotRsam.from_csv(csv_file)


def test_from_csv_requires_datetime_column(tmp_path):
    csv_file = tmp_path / "rsam.csv"
    csv_file.write_text("time,mean\n2025-01-01,1\n")

    with pytest.raises(ValueError, match="'datetime' column must exist in CSV") as exc:
        PlotRsam.from_csv(csv_file)

    assert "['time', 'mean']" in str(exc.value)


def test_from_csv_missing_file(tmp_path):
    with pytest.raises(FileNotFoundError):
        PlotRsam.from_csv(tmp_path / "missing.csv")
