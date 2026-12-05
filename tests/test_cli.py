"""Exercise the calculate command using temporary SDS archives."""

from unittest.mock import patch

import numpy as np
import pandas as pd
import pytest
from obspy import Trace, UTCDateTime
from click.testing import CliRunner

from rsam.config import RsamConfig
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
    assert "--from-config" in result.output


@pytest.mark.parametrize("from_config", [False, True])
def test_calculate_synthetic_archive(tmp_path, from_config):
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
    if from_config:
        config = write_config(tmp_path, minimum_completion_ratio=0, metrics="mean")
        args = ["calculate", "--from-config", str(config)]
    else:
        args += ["--minimum-completion-ratio", "0", "--metric", "mean"]
    result = CliRunner().invoke(cli, args)
    assert result.exit_code == 0, result.output
    csv = next((tmp_path / "output").rglob("VG.OJN..EHZ_*.csv"))
    frame = pd.read_csv(csv)
    assert frame.columns.tolist() == ["datetime", "mean"]
    assert frame["mean"].tolist() == [2.0, 2.0]
    assert "Combined CSV:" in result.output
    assert source.read_bytes() == original


@pytest.mark.parametrize("metrics", [[], ["--metric", "max"]])
def test_empty_archive(tmp_path, metrics):
    result = CliRunner().invoke(cli, arguments(tmp_path) + ["--plot", *metrics])
    assert result.exit_code == 0, result.output
    assert "header-only CSV" in result.output
    assert not list((tmp_path / "output").rglob("*.png"))
    csv = next((tmp_path / "output").rglob("VG.OJN..EHZ_*.csv"))
    assert "mean" in pd.read_csv(csv).columns


@pytest.mark.parametrize(
    "extra",
    [
        ["--nslc", "VG.OJN.EHZ"],
        ["--nslc", ".OJN..EHZ"],
        ["--nslc", "VG.OJN../EHZ"],
        ["--end-date", "2024-12-31"],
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


def write_config(tmp_path, extension="yaml", **settings):
    archive = tmp_path / "sds"
    archive.mkdir(exist_ok=True)
    config = RsamConfig.from_dict(
        {
            "network": "VG",
            "station": "OJN",
            "location": "",
            "channel": "EHZ",
            "sds_dir": str(archive),
            "start_date": "2025-01-01",
            "end_date": "2025-01-02",
            "output_dir": str(tmp_path / "output"),
        }
        | settings
    )
    path = tmp_path / f"config.{extension}"
    config.save(str(path))
    return path


@pytest.mark.parametrize("extension", ["yaml", "yml", "json"])
def test_config_settings_and_filter_forwarding(tmp_path, extension):
    path = write_config(
        tmp_path,
        extension,
        filter_enabled=True,
        lower_freq=5,
        higher_freq=16,
        corners=2,
        metrics=["mean", "max"],
        window="5min",
        n_jobs=-1,
        overwrite=True,
        verbose=True,
        channel_type="R",
        minimum_completion_ratio=0.75,
        root_dir=str(tmp_path),
    )
    expected = RsamConfig.load(str(path)).to_init_kwargs()
    with patch("rsam.cli.commands.calculate.RSAM") as constructor:
        processor = constructor.return_value
        processor.df = pd.DataFrame({"mean": [2.0]})
        processor.output_file = "combined.csv"
        result = CliRunner().invoke(
            cli, ["calculate", "--from-config", str(path), "--plot"]
        )
    assert result.exit_code == 0, result.output
    constructor.assert_called_once_with(**expected)
    processor.filter.assert_called_once_with(5.0, 16.0, corners=2)
    processor.run.assert_called_once_with()
    processor.plot.assert_called_once_with(show=False)
    assert "Combined CSV: combined.csv" in result.output


@pytest.mark.parametrize("config_first", [False, True])
def test_explicit_options_override_config_regardless_of_order(tmp_path, config_first):
    path = write_config(
        tmp_path,
        metrics="max",
        window="30min",
        n_jobs=4,
        filter_enabled=False,
        lower_freq=5,
        higher_freq=16,
    )
    config_args = ["--from-config", str(path)]
    overrides = [
        "--nslc",
        "XX.NEW.00.HHZ",
        "--window",
        "5min",
        "--metric",
        "mean",
        "--n-jobs",
        "2",
        "--overwrite",
        "--verbose",
        "--plot",
    ]
    args = config_args + overrides if config_first else overrides + config_args
    with patch("rsam.cli.commands.calculate.RSAM") as constructor:
        result = CliRunner().invoke(cli, ["calculate"] + args)
    assert result.exit_code == 0, result.output
    kwargs = constructor.call_args.kwargs
    assert (
        kwargs["network"],
        kwargs["station"],
        kwargs["location"],
        kwargs["channel"],
    ) == (
        "XX",
        "NEW",
        "00",
        "HHZ",
    )
    assert kwargs["window"] == "5min"
    assert kwargs["metrics"] == ["mean"]
    assert kwargs["n_jobs"] == 2
    assert kwargs["overwrite"] and kwargs["verbose"]
    constructor.return_value.filter.assert_not_called()


def test_yaml_accepts_unquoted_dates(tmp_path):
    path = write_config(tmp_path)
    text = path.read_text(encoding="utf-8")
    path.write_text(
        text.replace("'2025-01-01'", "2025-01-01").replace(
            "'2025-01-02'", "2025-01-02"
        ),
        encoding="utf-8",
    )
    with patch("rsam.cli.commands.calculate.RSAM") as constructor:
        result = CliRunner().invoke(cli, ["calculate", "--from-config", str(path)])
    assert result.exit_code == 0, result.output
    assert constructor.call_args.kwargs["start_date"] == "2025-01-01"
    assert constructor.call_args.kwargs["end_date"] == "2025-01-02"


@pytest.mark.parametrize(
    "settings",
    [
        {"station": ""},
        {"sds_dir": "nonexistent-archive"},
        {"start_date": "invalid"},
        {"end_date": "2024-12-31"},
        {"window": "0min"},
        {"metrics": ["unknown"]},
        {"metrics": 3},
        {"n_jobs": 0},
        {"minimum_completion_ratio": 1.1},
        {"minimum_completion_ratio": float("nan")},
        {"filter_enabled": True},
        {"filter_enabled": "false"},
        {"filter_enabled": True, "lower_freq": 10, "higher_freq": 1},
        {"corners": 0},
    ],
)
def test_invalid_config_settings_fail_before_processing(tmp_path, settings):
    path = write_config(tmp_path, **settings)
    with patch("rsam.cli.commands.calculate.RSAM") as constructor:
        result = CliRunner().invoke(cli, ["calculate", "--from-config", str(path)])
    assert result.exit_code == 2, result.output
    constructor.assert_not_called()
    assert not (tmp_path / "output").exists()


@pytest.mark.parametrize("content", ["[", "[]", "false", "{}", "", "station: OJN"])
def test_malformed_or_incomplete_yaml_reports_cli_error(tmp_path, content):
    path = tmp_path / "config.yaml"
    path.write_text(content, encoding="utf-8")
    with patch("rsam.cli.commands.calculate.RSAM") as constructor:
        result = CliRunner().invoke(cli, ["calculate", "--from-config", str(path)])
    assert result.exit_code == 2, result.output
    assert "Error:" in result.output
    constructor.assert_not_called()


def test_missing_config_reports_cli_error(tmp_path):
    with patch("rsam.cli.commands.calculate.RSAM") as constructor:
        result = CliRunner().invoke(
            cli, ["calculate", "--from-config", str(tmp_path / "missing.yaml")]
        )
    assert result.exit_code == 2, result.output
    assert "--from-config" in result.output
    constructor.assert_not_called()
