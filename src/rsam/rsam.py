"""Calculate daily amplitude statistics from an SDS waveform archive.

Example:
    >>> from rsam import RSAM
    >>> processor = RSAM(
    ...     station="OJN", channel="EHZ", location="00",
    ...     start_date="2025-01-01", end_date="2025-01-03", sds_dir="data/sds",
    ... )
    >>> daily = processor.calculate("2025-01-01")
"""

import os
from typing import Self, Literal
from datetime import datetime
from functools import cached_property

import numpy as np
import pandas as pd
from obspy import Trace, Stream, UTCDateTime, read
from joblib import Parallel, delayed, cpu_count, parallel_config

import rsam
from rsam.utils import (
    ensure_dir,
    to_datetime,
    get_completeness,
    resolve_output_dir,
    validate_date_ranges,
)
from rsam.config import RsamConfig
from rsam.logger import logger
from rsam.constants import METRICS
from rsam.plot.plot_rsam import PlotRsam
from rsam.dataclass.job_result import JobResult


class RSAM:
    """Calculate and save daily windowed absolute-amplitude statistics.

    Samples retain their input amplitude units; instrument response is not
    removed. Date bounds are inclusive and refer to UTC archive days.

    Attributes:
        station (str): Uppercase station code.
        channel (str): Uppercase channel code.
        location (str): Uppercase location code.
        network (str): Uppercase network code.
        channel_type (str): Uppercase SDS directory type.
        nslc (str): Dot-separated network, station, location, and channel codes.
        sds_dir (str): Input SDS archive root.
        window (str): Pandas resampling interval.
        start_date_str (str): Original start date.
        end_date_str (str): Original end date.
        start_date (datetime): First archive day.
        end_date (datetime): Last archive day.
        n_days (int): Difference between the end and start dates in days.
        dates (pd.DatetimeIndex): Inclusive dates scheduled for processing.
        metrics (list[str]): Requested amplitude statistics in output column order.
        minimum_completion_ratio (float): Minimum daily completeness to process.
        output_dir (str): Resolved output root.
        station_dir (str): Output directory for this channel.
        filtered_dir (str): Directory for combined statistics and configuration.
        daily_dir (str): Directory for daily CSV files.
        root_dir (str | None): Anchor used to resolve relative output paths.
        overwrite (bool): Whether existing daily CSV files are replaced.
        n_jobs (int): Effective workers, capped at available CPUs minus two,
            with at least one worker on small machines.
        verbose (bool): Whether detailed progress is logged.
        files (list[str]): Saved or reused CSV paths collected by ``run()``.
        missing_files (list[str]): Missing input paths collected by ``run()``.
        df (pd.DataFrame): Combined statistics from the latest ``run()``.
        output_file (str | None): Latest combined CSV path, or None before a run.

    Example:
        >>> processor = RSAM(
        ...     station="OJN", channel="EHZ", location="00",
        ...     start_date="2025-01-01", end_date="2025-01-03",
        ...     sds_dir="data/sds", output_dir="output", n_jobs=2,
        ... )
        >>> processor.n_jobs >= 1
        True
    """

    def __init__(
        self,
        station: str,
        channel: str,
        location: str,
        start_date: str,
        end_date: str,
        sds_dir: str,
        channel_type: str = "D",
        network: str = "VG",
        window: str = "10min",
        metrics: str | list[str] | None = None,
        minimum_completion_ratio: float = 0.5,
        output_dir: str | None = None,
        root_dir: str | None = None,
        overwrite: bool = False,
        n_jobs: int = 1,
        verbose: bool = False,
    ) -> None:
        """Configure archive discovery, daily aggregation, and execution.

        Filtering is disabled until ``filter()`` is called.

        Args:
            station (str): Station code.
            channel (str): Channel code.
            location (str): Location code.
            start_date (str): First UTC archive day as ``YYYY-MM-DD``.
            end_date (str): Last UTC archive day, no earlier than ``start_date``.
            sds_dir (str): Input SDS archive root.
            channel_type (str, optional): SDS directory type; defaults to ``D``.
            network (str, optional): Network code; defaults to ``VG``.
            window (str, optional): Pandas interval; defaults to ``10min``.
            metrics (str | list[str] | None, optional): Requested metric names;
                ``mean`` is added automatically if omitted, with a warning.
                Defaults to all supported statistics.
            minimum_completion_ratio (float, optional): Required daily fraction;
                defaults to ``0.5``. Zeros are valid; gaps and non-finite samples
                are missing observations.
            output_dir (str | None, optional): Output root, defaulting to
                ``output`` under ``root_dir`` or the current directory.
            root_dir (str | None, optional): Anchor for relative output paths.
            overwrite (bool, optional): Replace existing CSVs; defaults to False.
            n_jobs (int, optional): Nonzero joblib worker count; ``1`` runs
                sequentially and negative values follow joblib conventions,
                capped at ``max(1, cpu_count() - 2)``.
            verbose (bool, optional): Log detailed progress; defaults to False.
        """
        self.station = station.upper()
        self.channel = channel.upper()
        self.location = location.upper()
        self.network = network.upper()
        self.channel_type = channel_type.upper()
        self.window = window.lower()
        self.sds_dir = sds_dir
        self.overwrite = overwrite
        self.n_jobs = self._resolve_n_jobs(n_jobs)
        self.verbose = verbose

        self.nslc = f"{self.network}.{self.station}.{self.location}.{self.channel}"

        if not os.path.exists(self.sds_dir):
            logger.error(f"SDS dir {sds_dir} does not exist.")

        self.start_date_str = start_date
        self.end_date_str = end_date
        self.start_date, self.end_date, self.n_days = validate_date_ranges(
            start_date, end_date
        )

        self.dates: pd.DatetimeIndex = pd.date_range(
            start=self.start_date, end=self.end_date
        )

        if metrics is None:
            metrics = METRICS

        if isinstance(metrics, str):
            metrics = [metrics]

        if not metrics or any(metric not in METRICS for metric in metrics):
            raise ValueError(f"metrics must contain names from {METRICS}.")

        self.metrics = list(dict.fromkeys(metrics))
        if "mean" not in self.metrics:
            logger.warning(
                "RSAM requires 'mean'; 'mean' will be added automatically to metrics."
            )
            self.metrics.append("mean")

        if not 0 <= minimum_completion_ratio <= 1:
            raise ValueError("minimum_completion_ratio must be between 0 and 1.")

        self.minimum_completion_ratio = minimum_completion_ratio
        self.root_dir = root_dir
        self.output_dir = os.path.abspath(
            resolve_output_dir(output_dir, root_dir, "output")
        )
        self.station_dir = os.path.join(self.output_dir, self.nslc)
        self.filtered_dir: str = os.path.join(
            self.station_dir, f"not-filtered_{self.window}"
        )
        self.daily_dir: str = os.path.join(self.filtered_dir, "daily")

        self.files: list[str] = []
        self.missing_files: list[str] = []
        self.df = pd.DataFrame(
            columns=self.metrics,
            index=pd.DatetimeIndex([], name="datetime"),
            dtype=float,
        )
        self.output_file: str | None = None

        logger.info(
            f"Running {self.nslc} using {self.n_jobs} jobs. From SDS: {self.sds_dir} using {self.window} window."
        )

        self._filtered: bool = False
        self._lower_freq: float | None = None
        self._higher_freq: float | None = None
        self._corners: int = 4

    @classmethod
    def from_config(cls, config: RsamConfig | str | os.PathLike[str]) -> Self:
        """Restore a processor and its optional filter from saved settings.

        Args:
            config (RsamConfig | str | os.PathLike[str]): Constructor and optional
                bandpass settings, or a path to a saved YAML or JSON config file,
                including ``config.yaml`` written by ``run()``.

        Returns:
            Self: A processor with the saved filter applied through ``filter()``.

        Raises:
            FileNotFoundError: If the configuration file does not exist.
            ValueError: If enabled filtering has missing or invalid settings.
                Also raised for unsupported file extensions or nonmapping content.

        Example:
            >>> processor = RSAM.from_config("config.yaml")
        """
        if isinstance(config, (str, os.PathLike)):
            config = RsamConfig.load(os.fspath(config))

        processor = cls(**config.to_init_kwargs())
        if config.filter_enabled:
            if config.lower_freq is None or config.higher_freq is None:
                raise ValueError(
                    "Enabled filtering requires both passband frequencies."
                )
            processor.filter(config.lower_freq, config.higher_freq, config.corners)
        return processor

    @property
    def config(self) -> RsamConfig:
        """A snapshot of the processor's current constructor and filter settings.

        Example:
            >>> restored = RSAM.from_config(processor.config)
        """
        config = RsamConfig(
            station=self.station,
            channel=self.channel,
            location=self.location,
            sds_dir=self.sds_dir,
            start_date=self.start_date_str,
            end_date=self.end_date_str,
            channel_type=self.channel_type,
            network=self.network,
            window=self.window,
            metrics=self.metrics.copy(),
            minimum_completion_ratio=self.minimum_completion_ratio,
            output_dir=self.output_dir,
            root_dir=self.root_dir,
            overwrite=self.overwrite,
            n_jobs=self.n_jobs,
            verbose=self.verbose,
        )

        if self._filtered:
            config.filter_enabled = True
            config.lower_freq = self._lower_freq
            config.higher_freq = self._higher_freq
            config.corners = self._corners
        return config

    @staticmethod
    def _resolve_n_jobs(n_jobs: int) -> int:
        """Resolve joblib worker counts while reserving two available CPUs.

        Args:
            n_jobs (int): Nonzero worker request using joblib conventions.

        Returns:
            int: Effective worker count, with a minimum of one.
        """
        if n_jobs == 0:
            raise ValueError("n_jobs must be nonzero.")

        available_cpus = cpu_count()
        max_jobs = max(1, available_cpus - 2)
        requested_jobs = max(1, available_cpus + 1 + n_jobs) if n_jobs < 0 else n_jobs
        if requested_jobs > max_jobs:
            logger.warning(
                f"Requested {requested_jobs} jobs; limiting to {max_jobs} "
                f"for {available_cpus} available CPUs."
            )

        return min(requested_jobs, max_jobs)

    def __str__(self) -> str:
        """Return the configured date range, channel, and execution summary."""
        return (
            f"{self.__class__.__name__}(Version: {rsam.__version__}). "
            f"Running on {self.n_jobs} job(s) from {self.start_date_str} "
            f"to {self.end_date_str} ({self.n_days} days). Using {self.nslc} "
            f"and SDS dir {self.sds_dir} "
        )

    def filter(
        self,
        lower_freq: float,
        higher_freq: float,
        corners: int = 4,
    ) -> Self:
        """Configure an optional causal bandpass filter for subsequent calls.

        Filtering precedes demeaning and absolute-amplitude aggregation.

        Args:
            lower_freq (float): Lower passband frequency in Hz.
            higher_freq (float): Upper passband frequency in Hz.
            corners (int, optional): Filter order; defaults to ``4``.

        Returns:
            Self: This configured processor.

        Raises:
            ValueError: If bounds are non-finite, non-positive, reversed, or the
                order is not a positive integer.

        Example:
            >>> processor = processor.filter(1.0, 10.0, corners=4)
        """
        if not (np.isfinite(lower_freq) and np.isfinite(higher_freq)) or not (
            0 < lower_freq < higher_freq
        ):
            raise ValueError("Filter bounds must satisfy 0 < lower_freq < higher_freq.")
        if isinstance(corners, bool) or not isinstance(corners, int) or corners < 1:
            raise ValueError("corners must be a positive integer.")
        self._filtered = True
        self._lower_freq = float(lower_freq)
        self._higher_freq = float(higher_freq)
        self._corners = corners
        return self

    @cached_property
    def jobs(self) -> list[tuple[int, pd.Timestamp]]:
        """The cached daily jobs in chronological order.

        Returns:
            list[tuple[int, pd.Timestamp]]: Job index and UTC archive date pairs.

        Example:
            >>> processor.jobs[0][1].strftime("%Y-%m-%d")
            '2025-01-01'
        """
        return [(job_index, date) for job_index, date in enumerate(self.dates)]

    def calculate(
        self,
        date: str | datetime,
        output_file: str | None = None,
    ) -> pd.DataFrame:
        """Calculate one day's statistics and optionally save a CSV.

        Copy and trim to the half-open UTC day, then merge matching traces.
        Gaps, conflicting overlaps, masks, NaNs, and infinities remain missing.
        Check daily completeness (including measured zeros), optionally apply
        a causal bandpass independently to each continuous segment, then remove
        the daily mean of valid samples and take absolute amplitudes. Filter
        state restarts at gaps; neither interpolation nor zero filling is used.
        Pandas resampling uses left-labeled, left-closed windows anchored to
        the start of the UTC day for fixed intervals such as ``10min``.
        The timezone-naive index represents UTC; values retain input units.
        No calibration or per-window completeness threshold is applied.
        Round metrics to three decimal places after aggregation; CSV values
        use three digits after the decimal point.

        Args:
            date (str | datetime): UTC archive day or ``YYYY-MM-DD`` string.
            output_file (str | None, optional): CSV path with an existing parent
                directory; ``None`` disables saving.

        Returns:
            pd.DataFrame: Requested amplitude statistics, or an empty frame
            for missing, empty, insufficient, or all-NaN data; path bookkeeping
            is performed by ``run()`` rather than this method.

        Example:
            >>> daily = processor.calculate("2025-01-01")
            >>> isinstance(daily, pd.DataFrame)
            True
        """
        date = to_datetime(date).replace(hour=0, minute=0, second=0, microsecond=0)
        date_str = date.strftime("%Y-%m-%d")

        stream = self._get_stream(date)

        if len(stream) == 0:
            return pd.DataFrame()

        completeness = get_completeness(stream[0])
        if completeness < self.minimum_completion_ratio:
            logger.warning(
                f"{date_str} :: Data completion ({completeness:.1%}) less than {self.minimum_completion_ratio:.1%}"
            )
            return pd.DataFrame()

        if self._filtered:
            if (
                self._higher_freq is None
                or self._higher_freq >= stream[0].stats.sampling_rate / 2
            ):
                raise ValueError("The upper filter frequency must be below Nyquist.")
            if self.verbose:
                logger.info(f"{date_str} :: Filtering...")
            segments = stream.split()
            if not segments:
                return pd.DataFrame()
            segments.filter(
                "bandpass",
                freqmin=self._lower_freq,
                freqmax=self._higher_freq,
                corners=self._corners,
                zerophase=False,
            )

            trace = stream[0]
            filtered_data = np.ma.masked_all(trace.stats.npts, dtype=float)

            for segment in segments:
                offset = round(
                    (segment.stats.starttime - trace.stats.starttime)
                    * trace.stats.sampling_rate
                )
                filtered_data[offset : offset + segment.stats.npts] = segment.data

            trace.data = filtered_data
            if self.verbose:
                logger.info(f"{date_str} :: Filtered")

        series = self.to_series(stream[0]).resample(self.window)
        df = series.agg({metric: metric for metric in self.metrics}).round(3)

        # Pass if df has no data to process (all columns are NaN)
        if df.empty or df.isna().all().all():
            if self.verbose:
                logger.info(f"{date_str} :: DF is empty. CSV not save.")
            return pd.DataFrame()

        if output_file:
            df.to_csv(output_file, float_format="%.3f")
            logger.info(f"{date_str} :: Saved to {output_file}")

        return df

    @staticmethod
    def to_series(trace: Trace) -> pd.Series:
        """Return absolute amplitudes after removing the valid samples' mean.

        The source trace is preserved. Masks and non-finite values become NaN
        and do not contribute to the mean or subsequent window statistics.

        Args:
            trace (Trace): Input waveform, which is not modified.

        Returns:
            pd.Series: Absolute samples in input units, indexed by timezone-naive
            UTC sample times; no instrument calibration is performed.

        Example:
            >>> trace = Trace(data=np.array([-2.0, 2.0, -2.0, 2.0]))
            >>> RSAM.to_series(trace).tolist()
            [2.0, 2.0, 2.0, 2.0]
        """
        data = np.ma.asarray(trace.data, dtype=float).filled(np.nan)
        valid = np.isfinite(data)
        values = np.full(data.shape, np.nan)
        if valid.any():
            values[valid] = np.abs(data[valid] - data[valid].mean())

        index_time = pd.DatetimeIndex(
            trace.stats.starttime.datetime
            + pd.to_timedelta(np.arange(trace.stats.npts) * trace.stats.delta, unit="s")
        )

        _series = pd.Series(
            data=values,
            index=index_time,
            name="values",
            dtype=float,
        )

        _series.index.name = "datetime"

        return _series

    def _run_job(
        self,
        job_index: int,
        date: datetime,
    ) -> JobResult:
        """Process one UTC day without mutating output bookkeeping.

        Args:
            job_index (int): Index used in progress messages.
            date (datetime): UTC archive day to process.

        Returns:
            JobResult: Daily statistics and saved/reused CSV path, a missing
            input path, or neither when the data does not qualify for output.
        """
        date_str = date.strftime("%Y-%m-%d")
        daily_file = os.path.join(self.daily_dir, f"{date_str}.csv")

        if self.verbose:
            logger.info(f"Running Jobs ID: {job_index}. Date: {date_str}")

        can_skip = not self.overwrite and os.path.exists(daily_file)

        if can_skip:
            if self.verbose:
                logger.info(f"{date_str} :: File Exists: {daily_file}")
            df = pd.read_csv(
                daily_file, index_col="datetime", parse_dates=["datetime"]
            ).round(3)
            if all(metric in df.columns for metric in self.metrics):
                return JobResult(
                    output_file=daily_file, dataframe=df.loc[:, self.metrics]
                )

        filepath = self._get_filepath(date)
        if not os.path.exists(filepath):
            logger.warning(f"{date_str} :: miniSEED file not found: {filepath}")
            return JobResult(missing_file=filepath)

        df = self.calculate(date, daily_file)

        if df.empty:
            return JobResult()

        return JobResult(output_file=daily_file, dataframe=df)

    def _get_filepath(self, date: datetime) -> str:
        """Construct the SDS miniSEED path for one UTC archive day.

        Args:
            date (datetime): Date for which to construct the filepath.

        Returns:
            str: Input path anchored to ``sds_dir``; existence is not checked.
        """
        year = date.year
        julian_day = date.strftime("%j")  # Day of year as zero-padded decimal (001-366)

        # Construct SDS directory structure
        data_dir = os.path.join(
            self.sds_dir,
            str(year),
            self.network,
            self.station,
            f"{self.channel}.{self.channel_type}",
        )

        # Construct filename
        filename = f"{self.nslc}.{self.channel_type}.{year}.{julian_day}"
        filepath = os.path.join(data_dir, filename)

        return filepath

    def _get_stream(self, date: datetime) -> Stream:
        """Read, trim, and merge one UTC day's waveform.

        Keep the half-open UTC day and mask non-finite samples before merging.
        Gaps and conflicting overlaps remain masked; no samples are filled.
        Path bookkeeping is unchanged.

        Args:
            date (datetime): UTC archive day to load.

        Returns:
            Stream: One merged trace, or an empty stream when the file is
            missing, unreadable, or has no samples in the requested day.

        Raises:
            ValueError: Traces do not share one channel and sampling rate.
        """
        date = date.replace(hour=0, minute=0, second=0, microsecond=0)
        date_str = date.strftime("%Y-%m-%d")

        filepath = self._get_filepath(date)

        if not os.path.exists(filepath):
            logger.warning(f"{date_str} :: miniSEED file not found: {filepath}")
            return Stream()

        try:
            stream = read(filepath)
        except Exception as e:
            logger.error(f"{date_str} :: Cannot read {filepath}. error: {e}")
            return Stream()

        day_start = UTCDateTime(date)
        day_end = day_start + 86400
        stream.trim(starttime=day_start, endtime=day_end, nearest_sample=False)
        for trace in stream:
            if trace.stats.npts and trace.stats.endtime >= day_end:
                trace.data = trace.data[:-1]
            trace.data = np.ma.masked_invalid(np.ma.asarray(trace.data, dtype=float))
        stream = Stream([trace for trace in stream if trace.stats.npts])

        if not stream:
            logger.warning(f"{date_str} :: No samples found in {filepath} for this day")
            return stream

        n_traces = len(stream)
        if n_traces > 1:
            stream.merge(method=0, fill_value=None)
            if self.verbose:
                logger.info(f"{date_str} :: {n_traces} traces merged.")

        if len(stream) != 1:
            raise ValueError("Expected one channel with a consistent sampling rate.")

        return stream

    def run(self) -> Self:
        """Process all scheduled days and save their combined statistics.

        Run sequentially for ``n_jobs=1`` or with joblib's ``loky`` processes
        otherwise, limiting supported native thread pools to one per worker.
        Workers are capped at ``max(1, cpu_count() - 2)`` on each call.
        Collect daily frames in date order and concatenate once; new results
        are returned by workers, while cached CSVs are read once unless
        ``overwrite`` is enabled. Missing days are omitted without zero filling.
        Metrics, including cached values, are rounded to three decimal places.

        Replace ``df`` with this run's statistics and always write a combined
        ``{nslc}_{start_date}_{end_date}.csv`` under ``filtered_dir``, using
        ``YYYY-MM-DD`` dates. If no data qualifies, save a header-only CSV.
        Save current settings as ``config.yaml`` alongside the combined CSV.
        Path lists accumulate across calls; combined rows use only this run.
        Unreadable waveforms are logged and skipped; other processing errors
        are logged and propagated to the caller.

        Returns:
            Self: This processor with combined ``df``, its ``output_file`` path,
            and updated daily ``files`` and ``missing_files``.

        Example:
            >>> processor = processor.run()
            >>> combined = processor.df
            >>> csv_path = processor.output_file
        """
        # Keep decimal points: removing them aliases distinct passbands.
        directory_name = (
            f"filtered_{self._lower_freq}-{self._higher_freq}"
            f"_corners-{self._corners}_window-{self.window}"
            if self._filtered
            else f"not-filtered_{self.window}"
        )
        self.filtered_dir = os.path.join(self.station_dir, directory_name)

        self.daily_dir = os.path.join(self.filtered_dir, "daily")
        ensure_dir(self.daily_dir)

        self.n_jobs = self._resolve_n_jobs(self.n_jobs)

        # Avoid serializing the previous combined result with every bound method.
        self.df = pd.DataFrame(
            columns=self.metrics,
            index=pd.DatetimeIndex([], name="datetime"),
            dtype=float,
        )
        self.output_file = None

        results: list[JobResult] = []
        if self.n_jobs == 1:
            results = [self._run_job(*job) for job in self.jobs]
        else:
            if self.verbose:
                logger.info(f"Running on {self.n_jobs} job(s)")

            with parallel_config(backend="loky", inner_max_num_threads=1):
                results = Parallel(n_jobs=self.n_jobs)(
                    delayed(self._run_job)(*job) for job in self.jobs
                )

        frames: list[pd.DataFrame] = []
        for result in results:
            if result.output_file is not None:
                self.files.append(result.output_file)
            if result.missing_file is not None:
                self.missing_files.append(result.missing_file)
            if result.dataframe is not None and not result.dataframe.empty:
                frames.append(result.dataframe)

        if frames:
            # Concatenate once to avoid repeatedly copying a growing table.
            self.df = pd.concat(frames)

        output_file = os.path.join(
            self.filtered_dir,
            f"{self.nslc}_{self.start_date:%Y-%m-%d}_{self.end_date:%Y-%m-%d}.csv",
        )

        self.df.to_csv(output_file)
        logger.info(f"Combined statistics saved to {output_file}")

        self.output_file = output_file

        self.config.save(
            os.path.join(self.filtered_dir, "config.yaml"),
        )

        return self

    def plot(
        self,
        title: str | None = None,
        width: float = 12.0,
        height: float = 3.0,
        median_hour: str = "6h",
        median_hour_color: str = "tab:red",
        median_day: str = "1d",
        median_day_color: str = "tab:blue",
        x_days_interval: int = 2,
        x_label_fontsize: int = 6,
        x_label_rotation: int = -15,
        y_min: float = 0,
        y_max: float | None = None,
        y_label_fontsize: int = 6,
        marker_symbol: str = "o",
        marker_size: int = 2,
        marker_color: str = "black",
        marker_alpha: float = 0.1,
        legend_n_cols: int = 4,
        legend_fontsize: int = 6,
        legend_frameon: bool = False,
        eruption_dates: list[str] | None = None,
        show: bool = True,
        save: bool = True,
        dpi: int = 300,
        file_type: Literal["pdf", "png"] = "png",
    ) -> PlotRsam:
        """Build and optionally save a figure from the latest combined statistics.

        Requires nonempty ``df`` with a ``mean`` column, normally populated by
        ``run()``. The plotter draws centered rolling medians alongside the samples.
        Median intervals and colors are configurable; defaults are ``"6h"`` and
        ``"1d"``. Amplitudes retain their input units without calibration.

        Args:
            title (str | None, optional): Title, defaulting to channel and date range.
            width (float, optional): Figure width in inches; defaults to ``12``.
            height (float, optional): Figure height in inches; defaults to ``3``.
            median_hour (str, optional): Centered hourly median interval accepted
                by pandas rolling windows; defaults to ``"6h"``.
            median_hour_color (str, optional): Hourly median line color;
                defaults to ``"tab:red"``.
            median_day (str, optional): Centered daily median interval accepted
                by pandas rolling windows; defaults to ``"1d"``.
            median_day_color (str, optional): Daily median line color;
                defaults to ``"tab:blue"``.
            x_days_interval (int, optional): Days between date ticks; defaults to ``2``.
            x_label_fontsize (int, optional): Date tick size in points;
                defaults to ``6``.
            x_label_rotation (int, optional): Date tick rotation in degrees;
                defaults to ``-15``.
            y_min (float, optional): Lower amplitude limit; defaults to ``0``.
            y_max (float | None, optional): Upper limit, or 1.05 times the maximum mean.
            y_label_fontsize (int, optional): Y-axis title and tick text size in
                points; defaults to ``6``.
            marker_symbol (str, optional): Scatter symbol; defaults to ``"o"``.
            marker_size (int, optional): Scatter area in points squared;
                defaults to ``2``.
            marker_color (str, optional): Scatter color; defaults to ``"black"``.
            marker_alpha (float, optional): Scatter opacity; defaults to ``0.1``.
            legend_n_cols (int, optional): Legend columns; defaults to ``4``.
            legend_fontsize (int, optional): Legend text size in points;
                defaults to ``6``.
            legend_frameon (bool, optional): Draw legend frame;
                defaults to ``False``.
            eruption_dates (list[str] | None, optional): ``YYYY-MM-DD`` eruption dates;
                dates outside the combined data range are skipped.
            show (bool, optional): Call the plotter's figure accessor; defaults to
                ``True`` and does not open a display window.
            save (bool, optional): Save under ``filtered_dir`` with the channel and
                date range as filename; defaults to ``True``.
            dpi (int, optional): Export resolution; defaults to ``300``.
            file_type (Literal["pdf", "png"], optional): Format; defaults to ``"png"``.

        Returns:
            PlotRsam: Configured plotter containing the generated figure.

        Example:
            >>> plotter = processor.run().plot(
            ...     save=False, y_label_fontsize=8, marker_alpha=0.3
            ... )
            >>> figure = plotter.show()
        """
        if self.df.empty:
            raise ValueError("Please run run() first.")

        plot_rsam = PlotRsam(
            df=self.df,
            verbose=self.verbose,
        ).set_config(
            title=(
                title
                if title
                else f"RSAM | {self.nslc} | {self.start_date_str} - {self.end_date_str}"
            ),
            width=width,
            height=height,
            median_hour=median_hour,
            median_hour_color=median_hour_color,
            median_day=median_day,
            median_day_color=median_day_color,
            x_days_interval=x_days_interval,
            x_label_fontsize=x_label_fontsize,
            x_label_rotation=x_label_rotation,
            y_min=y_min,
            y_max=y_max,
            y_label_fontsize=y_label_fontsize,
            marker_symbol=marker_symbol,
            marker_size=marker_size,
            marker_color=marker_color,
            marker_alpha=marker_alpha,
            legend_n_cols=legend_n_cols,
            legend_fontsize=legend_fontsize,
            legend_frameon=legend_frameon,
        )

        if eruption_dates and len(eruption_dates) > 0:
            plot_rsam.add_eruptions(eruption_dates)

        plot_rsam.plot()

        if save:
            plot_rsam.save(
                output_dir=self.filtered_dir,
                filename=f"{self.nslc}_{self.start_date:%Y-%m-%d}_{self.end_date:%Y-%m-%d}",
                dpi=dpi,
                file_type=file_type,
            )

        if show:
            plot_rsam.show()

        return plot_rsam
