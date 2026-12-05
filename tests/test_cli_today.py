"""Exercise today's UTC calculation independently of the wall clock."""

from datetime import UTC, datetime
from unittest.mock import patch

import numpy as np
import pandas as pd
import pytest
from obspy import Trace, UTCDateTime
from click.testing import CliRunner

from rsam import RSAM
from rsam.utils import validate_date_ranges
from rsam.config import RsamConfig
from rsam.cli.main import cli


NOW = datetime(2025, 12, 31, 23, 45, tzinfo=UTC)


def today_arguments(tmp_path):
    archive = tmp_path / "sds"
    archive.mkdir(exist_ok=True)
    return [
        "calculate",
        "today",
        "--nslc",
        "VG.OJN..EHZ",
        "--sds-dir",
        str(archive),
        "--output-dir",
        str(tmp_path / "output"),
    ]


def test_today_help_has_no_dates_or_plotting():
    runner = CliRunner()
    result = runner.invoke(cli, ["calculate", "today", "--help"])
    assert result.exit_code == 0, result.output
    assert "UTC" in result.output
    assert "--from-config" in result.output
    assert "--start-date" not in result.output
    assert "--end-date" not in result.output
    assert "--plot" not in result.output
    assert "today" in runner.invoke(cli, ["calculate", "--help"]).output


@pytest.mark.parametrize("from_config", [False, True])
def test_today_forwards_options_and_never_plots(tmp_path, from_config):
    args = today_arguments(tmp_path)
    if from_config:
        config = RsamConfig(
            station="OJN",
            location="",
            channel="EHZ",
            sds_dir=str(tmp_path / "sds"),
            output_dir=str(tmp_path / "output"),
            # Saved dates must not influence today's command, even if invalid.
            start_date="not-a-date",
            end_date="also-invalid",
            metrics="max",
            filter_enabled=True,
            lower_freq=5,
            higher_freq=16,
            corners=2,
            n_jobs=4,
            window="30min",
        )
        path = config.save(str(tmp_path / "config.yaml"))
        args = ["calculate", "today", "--from-config", path]
    else:
        args += [
            "--lower-freq",
            "5",
            "--higher-freq",
            "16",
            "--corners",
            "2",
            "--metric",
            "max",
        ]
    args += ["--window", "5min", "--n-jobs", "2", "--overwrite", "--verbose"]
    with (
        patch("rsam.cli.commands.calculate.datetime") as clock,
        patch("rsam.cli.commands.calculate.RSAM") as constructor,
    ):
        clock.now.return_value = NOW
        processor = constructor.return_value
        processor.df = pd.DataFrame({"max": [2.0]})
        result = CliRunner().invoke(cli, args)
    assert result.exit_code == 0, result.output
    clock.now.assert_called_once_with(UTC)
    kwargs = constructor.call_args.kwargs
    assert kwargs["start_date"] == kwargs["end_date"] == "2025-12-31"
    assert kwargs["metrics"] == ["max"]
    assert kwargs["window"] == "5min"
    assert kwargs["n_jobs"] == 2
    assert kwargs["overwrite"] and kwargs["verbose"]
    processor.filter.assert_called_once_with(5.0, 16.0, corners=2)
    processor.run.assert_called_once_with()
    processor.plot.assert_not_called()


def test_today_processes_only_one_utc_day_and_preserves_sources(tmp_path):
    args = today_arguments(tmp_path)
    originals = {}
    # Include adjacent days across the year boundary to detect extra jobs.
    for day in ("2025-12-30", "2025-12-31", "2026-01-01"):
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
        clock.now.return_value = NOW
        result = CliRunner().invoke(
            cli, args + ["--minimum-completion-ratio", "0", "--metric", "mean"]
        )
    assert result.exit_code == 0, result.output
    output = tmp_path / "output"
    combined = list(output.rglob("VG.OJN..EHZ_*.csv"))
    assert [path.name for path in combined] == ["VG.OJN..EHZ_2025-12-31_2025-12-31.csv"]
    frame = pd.read_csv(combined[0])
    assert frame["mean"].tolist() == [2.0, 2.0]
    assert frame["datetime"].tolist() == ["2025-12-31 00:00:00", "2025-12-31 00:10:00"]
    assert [path.name for path in output.rglob("daily/*.csv")] == ["2025-12-31.csv"]
    assert not list(output.rglob("*.png"))
    assert not list(output.rglob("*.pdf"))
    config = RsamConfig.load(str(next(output.rglob("config.yaml"))))
    restored = RSAM.from_config(config)
    assert restored.start_date_str == restored.end_date_str == "2025-12-31"
    assert len(restored.jobs) == 1
    assert all(path.read_bytes() == data for path, data in originals.items())


def test_today_empty_archive_writes_header_only_csv(tmp_path):
    with patch("rsam.cli.commands.calculate.datetime") as clock:
        clock.now.return_value = NOW
        result = CliRunner().invoke(cli, today_arguments(tmp_path))
    assert result.exit_code == 0, result.output
    assert "header-only CSV" in result.output
    assert not list((tmp_path / "output").rglob("*.png"))


@pytest.mark.parametrize(
    "extra",
    [
        ["--plot"],
        ["--start-date", "2025-01-01"],
        ["--end-date", "2025-01-02"],
        ["--lower-freq", "1"],
        ["--n-jobs", "0"],
        ["--metric", "unknown"],
    ],
)
def test_today_invalid_options_do_not_process(tmp_path, extra):
    with patch("rsam.cli.commands.calculate.RSAM") as constructor:
        result = CliRunner().invoke(cli, today_arguments(tmp_path) + extra)
    assert result.exit_code == 2, result.output
    constructor.assert_not_called()


@pytest.mark.parametrize(
    "args",
    [
        ["calculate"],
        ["calculate", "today"],
        ["calculate", "today", "--nslc", "VG.OJN..EHZ"],
    ],
)
def test_required_options_still_apply(args):
    with patch("rsam.cli.commands.calculate.RSAM") as constructor:
        result = CliRunner().invoke(cli, args)
    assert result.exit_code == 2, result.output
    assert "Missing option" in result.output
    constructor.assert_not_called()


def test_range_can_replay_a_single_day_config(tmp_path):
    today_arguments(tmp_path)
    path = RsamConfig(
        station="OJN",
        channel="EHZ",
        sds_dir=str(tmp_path / "sds"),
        output_dir=str(tmp_path / "output"),
        start_date="2025-12-31",
        end_date="2025-12-31",
    ).save(str(tmp_path / "config.yaml"))
    result = CliRunner().invoke(cli, ["calculate", "--from-config", path])
    assert result.exit_code == 0, result.output
    assert "header-only CSV" in result.output


def test_date_validation_preserves_reversed_range_rejection():
    start, end, days = validate_date_ranges("2025-12-31", "2025-12-31")
    assert start == end and days == 0
    with pytest.raises(ValueError, match="must not be later"):
        validate_date_ranges("2026-01-01", "2025-12-31")
