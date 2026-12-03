import os
from typing import Self
from datetime import datetime
from functools import cached_property

import numpy as np
import pandas as pd
from obspy import Trace, Stream, read

import rsam
from rsam.utils import (
    slugify,
    ensure_dir,
    to_datetime,
    get_completeness,
    resolve_output_dir,
    validate_date_ranges,
)
from rsam.logger import logger


METRICS = ["min", "max", "mean", "median", "std"]


class RSAM:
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
    ):
        self.station = station.upper()
        self.channel = channel.upper()
        self.location = location.upper()
        self.network = network.upper()
        self.channel_type = channel_type.upper()
        self.window = window.lower()
        self.sds_dir = sds_dir
        self.overwrite = overwrite
        self.n_jobs = n_jobs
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

        if isinstance(metrics, str) and metrics in METRICS:
            metrics = [metrics]

        if isinstance(metrics, list):
            for metric in metrics:
                if metric not in METRICS:
                    logger.error(
                        f"Metric {metric} is not supported. Choose between {METRICS}"
                    )

        self.metrics = list(metrics)
        self.minimum_completion_ratio = minimum_completion_ratio
        self.output_dir = resolve_output_dir(output_dir, root_dir, "output")
        self.station_dir = os.path.join(self.output_dir, self.nslc)
        self.filtered_dir: str = os.path.join(
            self.station_dir, f"not-filtered_{self.window}"
        )

        self.files: list[str] = []
        self.missing_files: list[str] = []

        logger.info(
            f"Running {self.nslc} using {n_jobs} jobs. From SDS: {self.sds_dir} using {self.window} window."
        )

        self._filtered: bool = False
        self._lower_freq: float | None = None
        self._higher_freq: float | None = None
        self._corners: int = 4

    def __str__(self):
        return (
            f"{self.__class__.__name__}(Version: {rsam.__version__}). "
            f"Running on {self.n_jobs} job(s) from {self.start_date_str} "
            f"to {self.end_date_str} ({self.n_days} days). Using {self.nslc} "
            f"and SDS dir {self.sds_dir} "
        )

    def create_directories(self) -> None:
        """Create all required output directories."""
        ensure_dir(self.output_dir)
        ensure_dir(self.station_dir)
        return None

    def filter(
        self,
        lower_freq: float,
        higher_freq: float,
        corners: int = 4,
    ) -> Self:
        self._filtered = True
        self._lower_freq = lower_freq
        self._higher_freq = higher_freq
        self._corners = corners
        return self

    @cached_property
    def jobs(self) -> list[tuple[int, pd.Timestamp]]:
        """Generate jobs for multiprocessing.

        Returns:
            list[tuple[int, datetime]]: List of (job_index, date) tuples.
        """
        return [(job_index, date) for job_index, date in enumerate(self.dates)]

    def calculate(
        self, date: str | datetime, output_file: str | None = None
    ) -> pd.DataFrame:
        date = to_datetime(date)
        date_str = date.strftime("%Y-%m-%d")

        stream = self._get_stream(date)

        if len(stream) == 0:
            return pd.DataFrame()

        n_traces = len(stream)
        stream = stream.merge()

        if self.verbose:
            logger.info(f"{date_str} :: {n_traces} traces merged.")

        completeness = get_completeness(stream)
        if completeness < self.minimum_completion_ratio:
            logger.warning(
                f"{date_str} :: Data completion ({completeness:.1%}) less than {self.minimum_completion_ratio:.1%f}"
            )
            return pd.DataFrame()

        if self._filtered:
            if self.verbose:
                logger.info(f"{date_str} :: Filtering...")
            stream.filter(
                "bandpass",
                freqmin=self._lower_freq,
                freqmax=self._higher_freq,
                corners=self._corners,
            )
            if self.verbose:
                logger.info(f"{date_str} :: Filtered")

        df: pd.DataFrame = pd.DataFrame()
        series = self.to_series(stream[0]).resample(self.window)

        for metric in METRICS:
            df[metric] = series.apply(metric)

        # Pass if df has no data to process (all columns are NaN)
        if df.empty or df.isna().all(axis=None):
            if self.verbose:
                logger.info(f"{date_str} :: DF is empty. CSV not save.")
            return pd.DataFrame()

        if output_file:
            df.to_csv(output_file)
            logger.info(f"{date_str} :: Saved to {output_file}")
            self.files.append(output_file)

        return pd.DataFrame()

    @staticmethod
    def to_series(trace: Trace) -> pd.Series:
        trace.detrend(type="demean")

        index_time = pd.date_range(
            start=trace.stats.starttime.datetime,
            periods=trace.stats.npts,
            freq=f"{trace.stats.delta * 1000}ms",
        )

        _series = pd.Series(
            data=np.abs(trace.data),
            index=index_time,
            name="values",
            dtype=trace.data.dtype,
        )

        _series.index.name = "datetime"

        return _series

    @logger.catch
    def _run_job(self, job_index: int, date: datetime) -> str | None:
        date_str = date.strftime("%Y-%m-%d")
        daily_file = os.path.join(self.filtered_dir, f"{date_str}.csv")

        if self.verbose:
            logger.info(f"Running Jobs ID: {job_index}. Date: {date_str}")

        can_skip = not self.overwrite and os.path.exists(daily_file)

        if can_skip:
            if self.verbose:
                logger.info(f"{date_str} :: File Exists: {daily_file}")
            return daily_file

        df = self.calculate(date, daily_file)

        if df.empty:
            return None

        return daily_file

    def _get_filepath(self, date: datetime) -> str:
        """Construct SDS filepath for a specific date.

        Builds the file path following SDS structure:
        {sds_dir}/{year}/{network}/{station}/{channel}.D/{nslc}.D.{year}.{julian_day}

        Args:
            date (datetime): Date for which to construct the filepath.

        Returns:
            str: Absolute path to the SDS miniSEED file.

        Raises:
            TypeError: If date is not a datetime object.

        Examples:
            >>> sds.get_filepath(datetime(2025, 1, 15))
            '/data/sds/2025/VG/OJN/EHZ.D/VG.OJN.00.EHZ.D.2025.015'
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
        filename = f"{self.nslc}.D.{year}.{julian_day}"
        filepath = os.path.join(data_dir, filename)

        return filepath

    def _get_stream(self, date: datetime) -> Stream:
        stream = Stream()
        date_str = date.strftime("%Y-%m-%d")

        filepath = self._get_filepath(date)

        if not os.path.exists(filepath):
            logger.warning(f"{date_str} :: miniSEED file not found: {filepath}")
            self.missing_files.append(filepath)
            return Stream()

        stream = read(filepath)
        if len(stream) == 0:
            logger.warning(f"{date_str} :: No traces found in {filepath}")
        elif self.verbose:
            trace: Trace = stream[0]
            n_samples = len(trace.data)
            sampling_rate = trace.stats.sampling_rate
            duration = n_samples / sampling_rate if sampling_rate > 0 else 0

            logger.info(f"{date_str} :: Stream loaded successfully")
            logger.info(
                f"{date_str} :: {len(stream)} trace(s), {n_samples} samples, "
                f"{float(duration):.1f}s duration @ {sampling_rate}Hz."
            )

        return stream

    def run(
        self,
        plot_as_log: bool = False,
        plot_rolling_window: str | None = None,
        plot_day_interval: int = 2,
        plot_eruption_dates: list[str] | None = None,
    ) -> Self:
        filtered_dir = (
            slugify(
                f"filtered_{self._lower_freq}-{self._higher_freq}_corners-{self._corners}_window-{self.window}"
            )
            if (self._filtered and self._lower_freq and self._higher_freq)
            else None
        )

        self.filtered_dir = (
            os.path.join(self.station_dir, filtered_dir)
            if filtered_dir
            else self.filtered_dir
        )
        ensure_dir(self.filtered_dir)

        if self.n_jobs == 1:
            for job in self.jobs:
                daily_file = self._run_job(*job)
                if daily_file is not None:
                    self.files.append(daily_file)

        if self.n_jobs > 1:
            pass

        return self
