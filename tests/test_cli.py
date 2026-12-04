"""Exercise the calculate command using temporary SDS archives."""

from unittest.mock import patch

import numpy as np
import pandas as pd
import pytest
from click.testing import CliRunner
from obspy import Trace, UTCDateTime

from rsam.cli.main import cli


def arguments(tmp_path):
    archive = tmp_path / "sds"
    archive.mkdir(exist_ok=True)
    return [
        "calculate",
        "--nslc",
        "VG.OJN..EHZ",
        "--sds-dir",
        str(archive),
        "--start-date",
        "2025-01-01",
        "--end-date",
        "2025-01-02",
        "--output-dir",
        str(tmp_path / "output"),
    ]


def test_help():
    result = CliRunner().invoke(cli, ["calculate", "--help"])
    assert result.exit_code == 0
    assert "--nslc" in result.output
    assert "--lower-freq" in result.output


def test_calculate_synthetic_archive(tmp_path):
    args = arguments(tmp_path)
    source = tmp_path / "sds/2025/VG/OJN/EHZ.D/VG.OJN..EHZ.D.2025.001"
    source.parent.mkdir(parents=True)
    Trace(
        data=np.array([-2, 2, -2, 2], dtype=np.int32),
        header={
            "network": "VG",
            "station": "OJN",
            "location": "",
            "channel": "EHZ",
            "starttime": UTCDateTime("2025-01-01T00:09:58"),
            "sampling_rate": 1.0,
        },
    ).write(str(source), format="MSEED")
    original = source.read_bytes()
    result = CliRunner().invoke(
        cli, args + ["--minimum-completion-ratio", "0", "--metric", "mean"]
    )
    assert result.exit_code == 0, result.output
    csv = next((tmp_path / "output").rglob("VG.OJN..EHZ_*.csv"))
    frame = pd.read_csv(csv)
    assert frame.columns.tolist() == ["datetime", "mean"]
    assert frame["mean"].tolist() == [2.0, 2.0]
    assert "Combined CSV:" in result.output
    assert source.read_bytes() == original


def test_empty_archive(tmp_path):
    result = CliRunner().invoke(cli, arguments(tmp_path) + ["--plot"])
    assert result.exit_code == 0, result.output
    assert "header-only CSV" in result.output
    assert not list((tmp_path / "output").rglob("*.png"))


@pytest.mark.parametrize(
    "extra",
    [
        ["--nslc", "VG.OJN.EHZ"],
        ["--nslc", ".OJN..EHZ"],
        ["--nslc", "VG.OJN../EHZ"],
        ["--end-date", "2025-01-01"],
        ["--start-date", "invalid"],
        ["--n-jobs", "0"],
        ["--lower-freq", "1"],
        ["--higher-freq", "10"],
        ["--lower-freq", "10", "--higher-freq", "1"],
        ["--lower-freq", "nan", "--higher-freq", "10"],
        ["--minimum-completion-ratio", "nan"],
        ["--minimum-completion-ratio", "1.1"],
        ["--window", "invalid"],
        ["--window", "0min"],
        ["--window", "-10min"],
        ["--plot", "--metric", "max"],
        ["--metric", "invalid"],
    ],
)
def test_invalid_options_fail_before_processing(tmp_path, extra):
    with patch("rsam.cli.commands.calculate.RSAM") as processor:
        result = CliRunner().invoke(cli, arguments(tmp_path) + extra)
    assert result.exit_code == 2, result.output
    processor.assert_not_called()
    assert not (tmp_path / "output").exists()


def test_options_and_filter_forwarding(tmp_path):
    with patch("rsam.cli.commands.calculate.RSAM") as constructor:
        processor = constructor.return_value
        processor.df = pd.DataFrame({"mean": [2.0]})
        processor.output_file = "combined.csv"
        result = CliRunner().invoke(
            cli,
            arguments(tmp_path)
            + [
                "--lower-freq",
                "5",
                "--higher-freq",
                "16",
                "--corners",
                "2",
                "--n-jobs",
                "-1",
                "--overwrite",
                "--verbose",
                "--window",
                "5min",
                "--metric",
                "mean",
                "--metric",
                "max",
                "--plot",
            ],
        )
    assert result.exit_code == 0, result.output
    kwargs = constructor.call_args.kwargs
    assert (
        kwargs["network"],
        kwargs["station"],
        kwargs["location"],
        kwargs["channel"],
    ) == ("VG", "OJN", "", "EHZ")
    assert kwargs["metrics"] == ["mean", "max"]
    assert kwargs["window"] == "5min"
    assert kwargs["n_jobs"] == -1
    assert kwargs["overwrite"] and kwargs["verbose"]
    processor.filter.assert_called_once_with(5.0, 16.0, corners=2)
    processor.run.assert_called_once_with()
    processor.plot.assert_called_once_with(show=False)


def test_processing_error_is_reported(tmp_path):
    with patch("rsam.cli.commands.calculate.RSAM") as constructor:
        constructor.return_value.run.side_effect = ValueError("Below Nyquist required")
        result = CliRunner().invoke(cli, arguments(tmp_path))
    assert result.exit_code == 1
    assert "Error: Below Nyquist required" in result.output
