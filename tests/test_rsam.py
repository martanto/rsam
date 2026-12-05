"""Regression tests for daily results and process-based execution."""

from pathlib import Path
from datetime import datetime

import numpy as np
import pandas as pd
import pytest
from obspy import Trace, Stream, UTCDateTime

from rsam import RSAM
from rsam.rsam import METRICS
from rsam.utils import get_completeness
from rsam.config import RsamConfig


@pytest.fixture
def processor(tmp_path, monkeypatch):
    # Children inherit this setting, avoiding log files in the project tree.
    monkeypatch.setenv("DISABLE_LOGGING", "1")
    monkeypatch.setenv("LOKY_MAX_CPU_COUNT", "2")
    # Exercise actual two-worker execution, independently of the test host.
    monkeypatch.setattr("rsam.rsam.cpu_count", lambda: 4)
    archive = tmp_path / "sds"
    archive.mkdir()
    return RSAM(
        station="OJN",
        channel="EHZ",
        location="00",
        start_date="2025-01-01",
        end_date="2025-01-04",
        sds_dir=str(archive),
        output_dir=str(tmp_path / "output"),
        minimum_completion_ratio=3 / 86400,
    )


def write_day(processor, date="2025-01-01", values=(-2, 2, -2, 2)):
    """Write a tiny miniSEED waveform straddling a ten-minute boundary."""
    trace = Trace(
        data=np.asarray(values, dtype=np.int32),
        header={
            "network": processor.network,
            "station": processor.station,
            "location": processor.location,
            "channel": processor.channel,
            "starttime": UTCDateTime(f"{date}T00:09:58"),
            "sampling_rate": 1.0,
        },
    )
    path = Path(processor._get_filepath(datetime.fromisoformat(date)))
    path.parent.mkdir(parents=True, exist_ok=True)
    Stream([trace]).write(str(path), format="MSEED")
    return path


def assert_daily_amplitudes(frame, date="2025-01-01"):
    expected = pd.DataFrame(
        {
            "min": [2.0, 2.0],
            "max": [2.0, 2.0],
            "mean": [2.0, 2.0],
            "median": [2.0, 2.0],
            "std": [0.0, 0.0],
        },
        index=pd.DatetimeIndex(
            [f"{date} 00:00:00", f"{date} 00:10:00"], name="datetime"
        ),
    )
    pd.testing.assert_frame_equal(frame, expected, check_freq=False)


def mock_waveforms(processor, monkeypatch, stream):
    """Supply raw traces while exercising the loader's preprocessing."""
    write_day(processor)
    monkeypatch.setattr("rsam.rsam.read", lambda path: stream.copy())


@pytest.mark.parametrize("outside_day", [False, True])
def test_loader_returns_empty_when_no_samples_in_day(
    processor, monkeypatch, outside_day
):
    stream = Stream()
    if outside_day:
        stream.append(synthetic_trace(processor, np.ones(4), start="2025-01-02"))
    mock_waveforms(processor, monkeypatch, stream)

    assert not processor._get_stream(datetime(2025, 1, 1))
    assert processor.calculate("2025-01-01").empty


def test_loader_merges_before_returning(processor, monkeypatch):
    stream = Stream(
        [
            synthetic_trace(processor, np.array([-2, 2], dtype=np.int32)),
            synthetic_trace(
                processor,
                np.array([-2, 2], dtype=np.int32),
                start="2025-01-01T00:00:04",
            ),
        ]
    )
    original = stream.copy()
    mock_waveforms(processor, monkeypatch, stream)

    loaded = processor._get_stream(datetime(2025, 1, 1, 12))

    assert len(loaded) == 1
    assert loaded[0].stats.npts == 6
    assert np.ma.getmaskarray(loaded[0].data).tolist() == [
        False,
        False,
        True,
        True,
        False,
        False,
    ]
    assert stream == original


def test_calculate_returns_frame_and_saves_csv(processor, tmp_path):
    source = write_day(processor)
    original = source.read_bytes()
    output = tmp_path / "daily.csv"

    frame = processor.calculate("2025-01-01", str(output))

    assert_daily_amplitudes(frame)
    assert_daily_amplitudes(pd.read_csv(output, index_col=0, parse_dates=True))
    assert processor.files == []
    assert processor.missing_files == []
    assert source.read_bytes() == original


@pytest.mark.parametrize("n_jobs", [1, 2, -1])
def test_run_collects_saved_cached_and_missing_paths(processor, n_jobs):
    processor.n_jobs = n_jobs
    write_day(processor, "2025-01-02")
    write_day(processor, "2025-01-04", values=(-2, 2))
    output_dir = Path(processor.filtered_dir)
    daily_dir = Path(processor.daily_dir)
    daily_dir.mkdir(parents=True)
    cached = daily_dir / "2025-01-01.csv"
    cached_df = pd.DataFrame(
        {metric: [9.0 if metric != "std" else 0.0] for metric in METRICS},
        index=pd.DatetimeIndex(["2025-01-01"], name="datetime"),
    )
    cached_df.to_csv(cached)
    cached_bytes = cached.read_bytes()
    generated = daily_dir / "2025-01-02.csv"
    missing = processor._get_filepath(datetime(2025, 1, 3))

    assert processor.run() is processor

    assert processor.files == [str(cached), str(generated)]
    assert processor.missing_files == [missing]
    assert cached.read_bytes() == cached_bytes
    assert_daily_amplitudes(
        pd.read_csv(generated, index_col=0, parse_dates=True), "2025-01-02"
    )
    assert not (daily_dir / "2025-01-04.csv").exists()
    assert processor.df.index.tolist() == [
        pd.Timestamp("2025-01-01"),
        pd.Timestamp("2025-01-02"),
        pd.Timestamp("2025-01-02 00:10:00"),
    ]
    assert processor.df.loc["2025-01-01", "mean"].iloc[0] == 9
    assert list(processor.df.columns) == METRICS
    expected_output = output_dir / "VG.OJN.00.EHZ_2025-01-01_2025-01-04.csv"
    assert processor.output_file == str(expected_output)
    pd.testing.assert_frame_equal(
        pd.read_csv(expected_output, index_col=0, parse_dates=True),
        processor.df,
        check_freq=False,
    )


@pytest.mark.parametrize("n_jobs", [1, 2])
def test_overwrite_recalculates_existing_output(processor, n_jobs):
    processor.n_jobs = n_jobs
    processor.overwrite = True
    write_day(processor)
    output_dir = Path(processor.daily_dir)
    output_dir.mkdir(parents=True)
    output = output_dir / "2025-01-01.csv"
    output.write_text("stale output", encoding="utf-8")

    processor.run()

    assert processor.files == [str(output)]
    assert len(processor.missing_files) == 3
    assert_daily_amplitudes(pd.read_csv(output, index_col=0, parse_dates=True))


@pytest.mark.parametrize("n_jobs", [1, 2])
def test_filtered_parallel_results_match_direct_calculation(processor, n_jobs):
    processor.n_jobs = n_jobs
    write_day(processor)
    processor.filter(0.05, 0.4, corners=2)
    expected = processor.calculate("2025-01-01")

    processor.run()

    assert len(processor.files) == 1
    actual = pd.read_csv(processor.files[0], index_col=0, parse_dates=True)
    assert list(actual.columns) == METRICS
    pd.testing.assert_frame_equal(actual, expected, check_freq=False)
    pd.testing.assert_frame_equal(processor.df, expected, check_freq=False)


@pytest.mark.parametrize("n_jobs", [1, 2])
def test_processing_error_reaches_caller(processor, n_jobs):
    processor.n_jobs = n_jobs
    write_day(processor)
    # Invalid at the waveform's sampling rate, even though bounds are ordered.
    processor.filter(0.6, 0.8)

    with pytest.raises(ValueError):
        processor.run()


@pytest.mark.parametrize("n_jobs", [1, 2])
def test_unreadable_waveforms_are_skipped(processor, n_jobs):
    processor.n_jobs = n_jobs
    path = write_day(processor)
    path.write_text("invalid miniSEED", encoding="utf-8")

    processor.run()

    assert processor.df.empty
    assert processor.files == []
    assert str(path) not in processor.missing_files


def test_calculate_missing_input_returns_empty_frame(processor):
    assert processor.calculate("2025-01-01").empty
    assert processor.files == []
    assert processor.missing_files == []


def test_zero_workers_is_rejected(tmp_path):
    with pytest.raises(ValueError, match="n_jobs must be nonzero"):
        RSAM(
            station="OJN",
            channel="EHZ",
            location="00",
            start_date="2025-01-01",
            end_date="2025-01-02",
            sds_dir=str(tmp_path),
            n_jobs=0,
        )


@pytest.mark.parametrize(
    ("available_cpus", "requested", "expected"),
    [
        (1, 8, 1),
        (2, -1, 1),
        (3, 2, 1),
        (8, 2, 2),
        (8, 6, 6),
        (8, 32, 6),
        (8, -1, 6),
        (8, -2, 6),
        (8, -4, 5),
        (8, -100, 1),
    ],
)
def test_worker_guardrail_at_construction(
    tmp_path, monkeypatch, available_cpus, requested, expected
):
    monkeypatch.setattr("rsam.rsam.cpu_count", lambda: available_cpus)
    processor = RSAM(
        station="OJN",
        channel="EHZ",
        location="00",
        start_date="2025-01-01",
        end_date="2025-01-02",
        sds_dir=str(tmp_path),
        output_dir=str(tmp_path / "output"),
        n_jobs=requested,
    )

    assert processor.n_jobs == expected


def test_run_reapplies_worker_limit_after_configuration_changes(processor, monkeypatch):
    processor.n_jobs = 100
    monkeypatch.setattr("rsam.rsam.cpu_count", lambda: 3)

    processor.run()

    assert processor.n_jobs == 1


@pytest.mark.parametrize("n_jobs", [1, 2])
def test_combined_output_with_no_data_has_headers_only(processor, n_jobs):
    processor.n_jobs = n_jobs

    processor.run()

    assert processor.df.empty
    assert list(processor.df.columns) == METRICS
    assert processor.df.index.name == "datetime"
    saved = pd.read_csv(processor.output_file, index_col=0)
    assert saved.empty
    assert list(saved.columns) == METRICS


@pytest.mark.parametrize("n_jobs", [1, 2])
def test_rerun_uses_cached_frames_without_duplicating_combined_rows(processor, n_jobs):
    processor.n_jobs = n_jobs
    source = write_day(processor)
    processor.run()
    original_df = processor.df.copy()
    source.unlink()  # A rerun must use the daily CSV, not reread the waveform.

    processor.run()

    pd.testing.assert_frame_equal(processor.df, original_df, check_freq=False)
    assert len(processor.df) == 2
    pd.testing.assert_frame_equal(
        pd.read_csv(processor.output_file, index_col=0, parse_dates=True),
        original_df,
        check_freq=False,
    )


def test_fresh_results_are_not_reloaded_from_csv(processor, monkeypatch):
    write_day(processor)

    def unexpected_read(*args, **kwargs):
        pytest.fail("New daily results should reach the parent directly.")

    monkeypatch.setattr(pd, "read_csv", unexpected_read)

    processor.run()

    assert_daily_amplitudes(processor.df)


def test_combined_output_preserves_nan_windows(processor, monkeypatch):
    write_day(processor)
    frame = pd.DataFrame(
        {metric: [2.0, np.nan, 2.0] for metric in METRICS},
        index=pd.date_range("2025-01-01", periods=3, freq="10min", name="datetime"),
    )
    monkeypatch.setattr(processor, "calculate", lambda *args: frame.copy())

    processor.run()

    pd.testing.assert_frame_equal(processor.df, frame)
    saved = pd.read_csv(processor.output_file, index_col=0, parse_dates=True)
    assert saved.iloc[1].isna().all()


def test_metrics_are_rounded_after_aggregation(processor, tmp_path, monkeypatch):
    trace = Trace(
        data=np.array([-1.2344, 1.2344, -1.2344, 1.2344, -1.2354, 1.2354]),
        header={"starttime": UTCDateTime("2025-01-01"), "sampling_rate": 1.0},
    )
    mock_waveforms(processor, monkeypatch, Stream([trace]))
    output = tmp_path / "rounded.csv"

    frame = processor.calculate("2025-01-01", str(output))

    assert frame.iloc[0].to_dict() == {
        "min": 1.234,
        "max": 1.235,
        "mean": 1.235,
        "median": 1.234,
        "std": 0.001,
    }
    assert output.read_text().splitlines()[1].split(",")[1:] == [
        "1.234",
        "1.235",
        "1.235",
        "1.234",
        "0.001",
    ]


@pytest.mark.parametrize("n_jobs", [1, 2])
def test_combined_output_rounds_cached_metrics(processor, n_jobs):
    processor.n_jobs = n_jobs
    output_dir = Path(processor.daily_dir)
    output_dir.mkdir(parents=True)
    daily_file = output_dir / "2025-01-01.csv"
    cached = pd.DataFrame(
        {metric: [1.23456, 2.0, np.nan] for metric in METRICS},
        index=pd.date_range("2025-01-01", periods=3, freq="10min", name="datetime"),
    )
    cached.to_csv(daily_file)

    processor.run()

    pd.testing.assert_frame_equal(processor.df, cached.round(3), check_freq=False)
    lines = Path(processor.output_file).read_text().splitlines()
    assert lines[1].split(",")[1:] == ["1.235"] * len(METRICS)
    assert lines[2].split(",")[1:] == ["2.000"] * len(METRICS)
    assert lines[3].split(",")[1:] == [""] * len(METRICS)


def synthetic_trace(processor, data, start="2025-01-01", sampling_rate=1.0):
    """Build a waveform with the configured channel identity."""
    return Trace(
        data=data,
        header={
            "network": processor.network,
            "station": processor.station,
            "location": processor.location,
            "channel": processor.channel,
            "starttime": UTCDateTime(start),
            "sampling_rate": sampling_rate,
        },
    )


@pytest.mark.parametrize("n_jobs", [1, 2])
@pytest.mark.parametrize("filtered", [False, True])
@pytest.mark.parametrize("dtype", [np.int32, np.float64])
def test_gaps_remain_missing_in_daily_and_parallel_results(
    processor, n_jobs, filtered, dtype
):
    source = write_day(processor)
    stream = Stream(
        [
            synthetic_trace(processor, np.array([-2, 2, -2, 2], dtype=dtype)),
            synthetic_trace(
                processor,
                np.array([-2, 2, -2, 2], dtype=dtype),
                "2025-01-01T00:20:00",
            ),
        ]
    )
    stream.write(str(source), format="MSEED")
    original = source.read_bytes()
    processor.n_jobs = n_jobs
    if filtered:
        processor.filter(0.05, 0.4, corners=2)

    processor.run()

    assert len(processor.df) == 3
    assert processor.df.iloc[1].isna().all()
    assert processor.df.iloc[[0, 2]].notna().all(axis=None)
    # Identical segments have identical filter responses, with state reset at gaps.
    np.testing.assert_array_equal(processor.df.iloc[0], processor.df.iloc[2])
    if not filtered:
        assert processor.df["mean"].iloc[[0, 2]].tolist() == [2.0, 2.0]
    assert source.read_bytes() == original


@pytest.mark.parametrize("missing", [np.nan, np.inf, -np.inf, "masked"])
@pytest.mark.parametrize("filtered", [False, True])
def test_nonfinite_and_masked_samples_do_not_discard_valid_data(
    processor, monkeypatch, missing, filtered
):
    if missing == "masked":
        data = np.ma.array([-2.0, 2.0, 1000.0, -2.0, 2.0], mask=[0, 0, 1, 0, 0])
    else:
        data = np.array([-2.0, 2.0, missing, -2.0, 2.0])
    trace = synthetic_trace(processor, data)
    original = trace.copy()
    mock_waveforms(processor, monkeypatch, Stream([trace]))
    if filtered:
        processor.filter(0.05, 0.4, corners=2)

    frame = processor.calculate("2025-01-01")

    assert len(frame) == 1
    assert frame.notna().all(axis=None)
    if not filtered:
        assert frame["mean"].iloc[0] == 2.0
    np.testing.assert_array_equal(trace.data, original.data)
    np.testing.assert_array_equal(
        np.ma.getmaskarray(trace.data), np.ma.getmaskarray(original.data)
    )
    assert trace.stats == original.stats
    assert get_completeness(trace) == 4 / 86400


def test_conflicting_overlaps_are_missing_and_agreeing_overlaps_count_once(
    processor, monkeypatch
):
    first = synthetic_trace(processor, np.array([-2, 2, -2, 2], dtype=np.int32))
    conflict = synthetic_trace(
        processor, np.array([5, 5, -2, 2], dtype=np.int32), "2025-01-01T00:00:02"
    )
    stream = Stream([first, conflict])
    original = stream.copy()
    mock_waveforms(processor, monkeypatch, stream)

    frame = processor.calculate("2025-01-01")

    assert frame["mean"].iloc[0] == 2.0
    assert get_completeness(stream) == 4 / 86400
    assert stream == original
    agreeing = first.copy()
    agreeing.stats.starttime += 2
    assert get_completeness(Stream([first, agreeing])) == 6 / 86400


@pytest.mark.parametrize("filtered", [False, True])
def test_all_missing_samples_return_empty_result(processor, monkeypatch, filtered):
    trace = synthetic_trace(processor, np.full(10, np.nan))
    mock_waveforms(processor, monkeypatch, Stream([trace]))
    processor.minimum_completion_ratio = 0
    if filtered:
        processor.filter(0.05, 0.4)

    assert processor.calculate("2025-01-01").empty


def test_complete_zero_waveform_is_valid(processor, monkeypatch):
    trace = synthetic_trace(processor, np.zeros(86400, dtype=np.int32))
    mock_waveforms(processor, monkeypatch, Stream([trace]))
    processor.minimum_completion_ratio = 1.0

    frame = processor.calculate("2025-01-01")

    assert get_completeness(trace) == 1.0
    assert len(frame) == 144
    assert (frame == 0).all(axis=None)


def test_daily_bounds_exclude_neighboring_days_in_real_archive(processor):
    source = write_day(processor)
    data = np.concatenate(([1000, 1000], np.tile([-2, 2], 43200), [1000, 1000]))
    trace = synthetic_trace(processor, data.astype(np.int32), "2024-12-31T23:59:58")
    Stream([trace]).write(str(source), format="MSEED")
    processor.minimum_completion_ratio = 1.0

    frame = processor.calculate("2025-01-01")

    assert len(frame) == 144
    assert frame.index.min() == pd.Timestamp("2025-01-01")
    assert frame.index.max() == pd.Timestamp("2025-01-01T23:50:00")
    assert frame["mean"].eq(2.0).all()


def test_to_series_preserves_source_and_missing_sample_times(processor):
    trace = synthetic_trace(
        processor,
        np.ma.array([-2.0, 1000.0, 2.0, np.inf], mask=[0, 1, 0, 0]),
        sampling_rate=3.0,
    )
    original = trace.copy()

    series = RSAM.to_series(trace)

    assert trace == original
    assert series.iloc[[0, 2]].tolist() == [2.0, 2.0]
    assert series.iloc[[1, 3]].isna().all()
    assert series.index[-1] == pd.Timestamp("2025-01-01T00:00:01")


def test_distinct_passbands_do_not_reuse_each_others_cache(processor):
    source = write_day(processor)
    times = np.arange(2000) / 100
    trace = synthetic_trace(
        processor,
        np.sin(2 * np.pi * 1.5 * times) + np.sin(2 * np.pi * 15 * times),
        sampling_rate=100.0,
    )
    Stream([trace]).write(str(source), format="MSEED")
    processor.filter(1.11, 2.22).run()
    first_dir = processor.filtered_dir
    first_frame = processor.df.copy()

    processor.filter(11.1, 22.2).run()

    assert first_dir != processor.filtered_dir
    assert Path(first_dir, "daily", "2025-01-01.csv").exists()
    assert Path(processor.filtered_dir, "daily", "2025-01-01.csv").exists()
    assert not first_frame.equals(processor.df)
    source.unlink()
    processor.filter(1.11, 2.22).run()
    pd.testing.assert_frame_equal(
        processor.df, first_frame, check_freq=False, check_index_type=False
    )


@pytest.mark.parametrize("n_jobs", [1, 2])
def test_metric_selection_applies_to_fresh_cached_and_empty_results(processor, n_jobs):
    source = write_day(processor)
    processor.n_jobs = n_jobs
    processor.metrics = ["mean"]
    assert processor.calculate("2025-01-01").columns.tolist() == ["mean"]
    processor.run()
    assert processor.df.columns.tolist() == ["mean"]
    assert pd.read_csv(processor.files[-1]).columns.tolist() == ["datetime", "mean"]

    # An existing cache without the newly requested statistic must be recomputed.
    processor.metrics = ["median", "mean"]
    processor.run()
    assert processor.df.columns.tolist() == ["median", "mean"]
    source.unlink()
    processor.metrics = ["mean"]
    processor.run()
    assert processor.df.columns.tolist() == ["mean"]
    assert processor.df["mean"].tolist() == [2.0, 2.0]


@pytest.mark.parametrize("metrics", ["bad", ["mean", "bad"], []])
def test_invalid_metric_selection_is_rejected(processor, metrics):
    settings = processor.config.to_init_kwargs()
    settings["metrics"] = metrics
    with pytest.raises(ValueError, match="metrics"):
        RSAM(**settings)


@pytest.mark.parametrize("metrics", ["max", ["min", "max", "median", "std"]])
def test_metric_selection_adds_mean_with_warning(processor, metrics, monkeypatch):
    settings = processor.config.to_init_kwargs()
    settings["metrics"] = metrics
    original = metrics.copy() if isinstance(metrics, list) else metrics
    messages = []
    monkeypatch.setattr("rsam.rsam.logger.warning", messages.append)

    actual = RSAM(**settings)

    expected = [metrics] if isinstance(metrics, str) else metrics
    assert actual.metrics == [*expected, "mean"]
    assert metrics == original
    assert len(messages) == 1
    assert "'mean' will be added automatically" in messages[0]


@pytest.mark.parametrize("metrics", [None, "mean", ["max", "mean", "mean"]])
def test_metric_selection_with_mean_is_accepted(processor, metrics):
    settings = processor.config.to_init_kwargs()
    settings["metrics"] = metrics
    actual = RSAM(**settings)
    expected = (
        METRICS
        if metrics is None
        else ["mean"]
        if metrics == "mean"
        else ["max", "mean"]
    )
    assert actual.metrics == expected


def test_configured_sds_type_is_used_in_directory_and_filename(processor):
    processor.channel_type = "R"
    source = write_day(processor)

    assert source.parent.name == "EHZ.R"
    assert source.name == "VG.OJN.00.EHZ.R.2025.001"
    assert_daily_amplitudes(processor.calculate("2025-01-01"))


@pytest.mark.parametrize("filtered", [False, True])
def test_missing_edge_windows_preserve_their_timestamps(
    processor, monkeypatch, filtered
):
    data = np.ma.masked_all(1800)
    data[600:1200] = np.tile([-2, 2], 300)
    trace = synthetic_trace(processor, data)
    mock_waveforms(processor, monkeypatch, Stream([trace]))
    if filtered:
        processor.filter(0.05, 0.4, corners=2)

    frame = processor.calculate("2025-01-01")

    assert frame.index.tolist() == list(
        pd.date_range("2025-01-01", periods=3, freq="10min")
    )
    assert frame.iloc[[0, 2]].isna().all(axis=None)
    assert frame.iloc[1].notna().all()


@pytest.mark.parametrize("extension", ["yaml", "json"])
def test_saved_filter_configuration_reproduces_calculated_amplitudes(
    processor, tmp_path, extension
):
    write_day(processor)
    processor.filter(0.05, 0.4, corners=2)
    processor.metrics = ["mean", "max"]
    processor.run()
    path = tmp_path / f"replay.{extension}"
    processor.config.save(str(path))

    restored = RSAM.from_config(RsamConfig.load(str(path)))

    pd.testing.assert_frame_equal(
        restored.calculate("2025-01-01"), processor.df, check_freq=False
    )
