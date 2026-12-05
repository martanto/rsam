"""Exercise recent UTC day ranges, configuration replay, and CSV-only output."""

from datetime import UTC, datetime
from unittest.mock import patch

import numpy as np
import pandas as pd
import pytest
from obspy import Trace, UTCDateTime
from click.testing import CliRunner

from rsam import RSAM
from rsam.config import RsamConfig
from rsam.cli.main import cli


def previous_arguments(tmp_path):
    archive = tmp_path / "sds"
    archive.mkdir(exist_ok=True)
    return [
        "calculate",
        "previous",
        "--days",
        "3",
        "--nslc",
        "VG.OJN..EHZ",
        "--sds-dir",
        str(archive),
        "--output-dir",
        str(tmp_path / "output"),
    ]


def test_previous_help_describes_inclusive_days_and_no_plotting():
    runner = CliRunner()
    result = runner.invoke(cli, ["calculate", "previous", "--help"])
    assert result.exit_code == 0, result.output
    assert "including today" in result.output
    assert "--days" in result.output
    assert "--from-config" in result.output
    assert "--start-date" not in result.output
    assert "--end-date" not in result.output
    assert "--plot" not in result.output
    assert "previous" in runner.invoke(cli, ["calculate", "--help"]).output
    assert "previous" not in runner.invoke(cli, ["--help"]).output


@pytest.mark.parametrize(
    "now,days,start,end",
    [
        (datetime(2026, 12, 4, 23, 45, tzinfo=UTC), 3, "2026-12-02", "2026-12-04"),
        (datetime(2026, 1, 1, 0, 5, tzinfo=UTC), 3, "2025-12-30", "2026-01-01"),
        (datetime(2024, 3, 1, 12, tzinfo=UTC), 3, "2024-02-28", "2024-03-01"),
        (datetime(2026, 12, 4, 12, tzinfo=UTC), 1, "2026-12-04", "2026-12-04"),
    ],
)
def test_previous_uses_exact_inclusive_utc_range(tmp_path, now, days, start, end):
    with (
        patch("rsam.cli.commands.calculate.datetime") as clock,
        patch("rsam.cli.commands.calculate.RSAM") as constructor,
    ):
        clock.now.return_value = now
        constructor.return_value.df = pd.DataFrame({"max": [2.0]})
        result = CliRunner().invoke(
            cli, previous_arguments(tmp_path) + ["--days", str(days), "--metric", "max"]
        )
    assert result.exit_code == 0, result.output
    clock.now.assert_called_once_with(UTC)
    kwargs = constructor.call_args.kwargs
    assert kwargs["start_date"] == start
    assert kwargs["end_date"] == end
    assert kwargs["metrics"] == ["max"]
    constructor.return_value.run.assert_called_once_with()
    constructor.return_value.plot.assert_not_called()


@pytest.mark.parametrize("config_first", [False, True])
def test_previous_ignores_config_dates_and_preserves_cli_overrides(
    tmp_path, config_first
):
    previous_arguments(tmp_path)
    path = RsamConfig(
        station="OJN",
        location="",
        channel="EHZ",
        sds_dir=str(tmp_path / "sds"),
        output_dir=str(tmp_path / "output"),
        start_date="invalid",
        end_date="invalid",
        metrics="max",
        filter_enabled=True,
        lower_freq=5,
        higher_freq=16,
        corners=2,
        window="30min",
        n_jobs=4,
    ).save(str(tmp_path / "config.yaml"))
    config_args = ["--from-config", path]
    overrides = ["--days", "3", "--window", "5min", "--n-jobs", "2", "--overwrite"]
    args = config_args + overrides if config_first else overrides + config_args
    with (
        patch("rsam.cli.commands.calculate.datetime") as clock,
        patch("rsam.cli.commands.calculate.RSAM") as constructor,
    ):
        clock.now.return_value = datetime(2026, 12, 4, 12, tzinfo=UTC)
        constructor.return_value.df = pd.DataFrame({"max": [2.0]})
        result = CliRunner().invoke(cli, ["calculate", "previous"] + args)
    assert result.exit_code == 0, result.output
    kwargs = constructor.call_args.kwargs
    assert kwargs["start_date"] == "2026-12-02"
    assert kwargs["end_date"] == "2026-12-04"
    assert kwargs["window"] == "5min"
    assert kwargs["n_jobs"] == 2
    assert kwargs["overwrite"]
    assert kwargs["metrics"] == ["max"]
    constructor.return_value.filter.assert_called_once_with(5.0, 16.0, corners=2)
    constructor.return_value.run.assert_called_once_with()
    constructor.return_value.plot.assert_not_called()


def test_previous_calculates_only_requested_days_with_synthetic_waveforms(tmp_path):
    args = previous_arguments(tmp_path)
    originals = {}
    # Include days outside the range and a year boundary to detect extra jobs.
    for day in ("2025-12-29", "2025-12-30", "2025-12-31", "2026-01-01", "2026-01-02"):
        timestamp = UTCDateTime(f"{day}T00:09:58")
        source = (
            tmp_path
            / "sds"
            / str(timestamp.year)
            / "VG/OJN/EHZ.D"
            / f"VG.OJN..EHZ.D.{timestamp.year}.{timestamp.julday:03d}"
        )
        source.parent.mkdir(parents=True, exist_ok=True)
        Trace(
            data=np.array([-2, 2, -2, 2], dtype=np.int32),
            header={
                "network": "VG",
                "station": "OJN",
                "location": "",
                "channel": "EHZ",
                "starttime": timestamp,
                "sampling_rate": 1.0,
            },
        ).write(str(source), format="MSEED")
        originals[source] = source.read_bytes()
    with patch("rsam.cli.commands.calculate.datetime") as clock:
        clock.now.return_value = datetime(2026, 1, 1, 23, 45, tzinfo=UTC)
        result = CliRunner().invoke(
            cli, args + ["--minimum-completion-ratio", "0", "--metric", "mean"]
        )
    assert result.exit_code == 0, result.output
    output = tmp_path / "output"
    combined = list(output.rglob("VG.OJN..EHZ_*.csv"))
    assert [path.name for path in combined] == ["VG.OJN..EHZ_2025-12-30_2026-01-01.csv"]
    frame = pd.read_csv(combined[0])
    assert frame["mean"].tolist() == [2.0] * 6
    assert frame["datetime"].tolist() == [
        f"{day} {time}"
        for day in ("2025-12-30", "2025-12-31", "2026-01-01")
        for time in ("00:00:00", "00:10:00")
    ]
    assert sorted(path.name for path in output.rglob("daily/*.csv")) == [
        "2025-12-30.csv",
        "2025-12-31.csv",
        "2026-01-01.csv",
    ]
    assert not list(output.rglob("*.png"))
    assert not list(output.rglob("*.pdf"))
    config = RsamConfig.load(str(next(output.rglob("config.yaml"))))
    restored = RSAM.from_config(config)
    assert len(restored.jobs) == 3
    assert all(path.read_bytes() == data for path, data in originals.items())


def test_previous_empty_archive_writes_header_only_csv(tmp_path):
    result = CliRunner().invoke(cli, previous_arguments(tmp_path))
    assert result.exit_code == 0, result.output
    assert "header-only CSV" in result.output


@pytest.mark.parametrize(
    "extra",
    [
        ["--days", "0"],
        ["--days", "-1"],
        ["--days", "1.5"],
        ["--days", "invalid"],
        ["--days", "1000000000000"],
        ["--days", "999999999"],
        ["--plot"],
        ["--start-date", "2025-01-01"],
        ["--end-date", "2025-01-02"],
        ["--lower-freq", "1"],
        ["--n-jobs", "0"],
    ],
)
def test_previous_invalid_options_fail_before_processing(tmp_path, extra):
    with patch("rsam.cli.commands.calculate.RSAM") as constructor:
        result = CliRunner().invoke(cli, previous_arguments(tmp_path) + extra)
    assert result.exit_code == 2, result.output
    constructor.assert_not_called()
    assert not (tmp_path / "output").exists()


def test_previous_requires_days(tmp_path):
    args = previous_arguments(tmp_path)
    del args[2:4]
    with patch("rsam.cli.commands.calculate.RSAM") as constructor:
        result = CliRunner().invoke(cli, args)
    assert result.exit_code == 2, result.output
    assert "Missing option '--days'" in result.output
    constructor.assert_not_called()
