"""Exercise the Matplotlib plotting API and real figure exports."""

import os
import struct
from pathlib import Path


os.environ["MPLBACKEND"] = "Agg"

import numpy as np
import pandas as pd
import pytest
from matplotlib import pyplot as plt

from rsam import RSAM
from rsam.plot.plot_rsam import PlotRsam


@pytest.fixture
def frame():
    return pd.DataFrame(
        {"mean": [1.0, 2.0, np.nan, 10.0, 14.0]},
        index=pd.date_range("2025-01-01", periods=5, freq="10min", name="datetime"),
    )


@pytest.fixture(autouse=True)
def close_figures():
    plt.switch_backend("Agg")
    yield
    plt.close("all")


def test_csv_plot_preserves_source_and_missing_observations(frame, tmp_path):
    original = frame.copy(deep=True)
    csv = tmp_path / "combined.csv"
    frame.to_csv(csv)
    plotter = PlotRsam.from_csv(csv).plot()
    pd.testing.assert_frame_equal(plotter.df, original, check_freq=False)
    pd.testing.assert_frame_equal(frame, original)
    offsets = plotter.show().axes[0].collections[0].get_offsets()
    np.testing.assert_allclose(offsets[[0, 1, 3, 4], 1], [1, 2, 10, 14])
    assert np.ma.getmaskarray(offsets)[2].all()


@pytest.mark.parametrize(
    "file_type,signature", [("png", b"\x89PNG"), ("pdf", b"%PDF-")]
)
def test_real_exports(frame, tmp_path, file_type, signature):
    plotter = PlotRsam(frame).set_config(width=8, height=4).plot()
    path = Path(
        plotter.save(
            output_dir=str(tmp_path / "figures"),
            filename="station_rsam",
            dpi=80,
            file_type=file_type,
        )
    )
    assert path == tmp_path / "figures" / f"station_rsam.{file_type}"
    data = path.read_bytes()
    assert data.startswith(signature)
    if file_type == "png":
        assert struct.unpack(">II", data[16:24]) == (640, 320)


def test_eruption_markers_skip_dates_outside_data(frame):
    plotter = PlotRsam(frame).add_eruptions(["2024-01-01", "2025-01-01"]).plot()
    axes = plotter.show().axes[0]
    assert [text.get_text() for text in axes.texts] == ["2025-01-01"]


def test_save_and_show_require_plot(frame, tmp_path):
    plotter = PlotRsam(frame)
    with pytest.raises(ValueError, match="plot"):
        plotter.show()
    with pytest.raises(ValueError, match="plot"):
        plotter.save(output_dir=str(tmp_path))
    assert not list(tmp_path.iterdir())


def test_csv_requires_datetime_column(tmp_path):
    csv = tmp_path / "invalid.csv"
    csv.write_text("mean\n1\n", encoding="utf-8")
    with pytest.raises(ValueError, match="datetime"):
        PlotRsam.from_csv(csv)


def test_processor_plot_exports_to_processing_directory(frame, tmp_path, monkeypatch):
    monkeypatch.setenv("DISABLE_LOGGING", "1")
    processor = RSAM(
        station="OJN",
        channel="EHZ",
        location="00",
        start_date="2025-01-01",
        end_date="2025-01-02",
        sds_dir=str(tmp_path / "sds"),
        output_dir=str(tmp_path / "output"),
    )
    processor.df = frame
    plotter = processor.plot(show=False, dpi=80)
    assert isinstance(plotter, PlotRsam)
    exported = list(Path(processor.filtered_dir).glob("*.png"))
    assert len(exported) == 1
    assert exported[0].read_bytes().startswith(b"\x89PNG")
