"""Calculate windowed amplitude statistics from an SDS archive."""

import math
from datetime import datetime

import click
from pandas.tseries.frequencies import to_offset

from rsam import RSAM
from rsam.constants import METRICS


@click.command()
@click.option("--nslc", required=True, help="NET.STA.LOC.CHA; LOC may be empty.")
@click.option(
    "--sds-dir",
    required=True,
    type=click.Path(exists=True, file_okay=False, readable=True),
    help="Root of the input SDS waveform archive.",
)
@click.option(
    "--start-date",
    required=True,
    type=click.DateTime(formats=["%Y-%m-%d"]),
    help="First UTC archive day (inclusive).",
)
@click.option(
    "--end-date",
    required=True,
    type=click.DateTime(formats=["%Y-%m-%d"]),
    help="Last UTC archive day (inclusive); later than start date.",
)
@click.option(
    "--window", default="10min", show_default=True, help="Pandas aggregation interval."
)
@click.option(
    "--metric",
    "metrics",
    multiple=True,
    type=click.Choice(METRICS),
    help="Statistic to calculate; repeat for multiple. Defaults to all.",
)
@click.option(
    "--channel-type", default="D", show_default=True, help="SDS directory type."
)
@click.option(
    "--minimum-completion-ratio",
    default=0.5,
    type=click.FloatRange(0, 1),
    show_default=True,
    help="Minimum daily fraction of finite, unmasked samples.",
)
@click.option(
    "--output-dir", type=click.Path(file_okay=False), help="Output root directory."
)
@click.option(
    "--root-dir",
    type=click.Path(file_okay=False),
    help="Anchor for relative output paths; defaults to current directory.",
)
@click.option("--overwrite", is_flag=True, help="Replace existing daily CSV files.")
@click.option(
    "--n-jobs",
    default=1,
    type=int,
    show_default=True,
    help="Nonzero joblib worker count; negative values follow joblib conventions.",
)
@click.option("--verbose", is_flag=True, help="Log detailed processing progress.")
@click.option(
    "--lower-freq",
    type=float,
    help="Lower bandpass frequency in Hz; requires --higher-freq.",
)
@click.option(
    "--higher-freq",
    type=float,
    help="Upper bandpass frequency in Hz; requires --lower-freq.",
)
@click.option(
    "--corners",
    default=4,
    type=click.IntRange(min=1),
    show_default=True,
    help="Bandpass filter order.",
)
@click.option(
    "--plot", is_flag=True, help="Also save a PNG figure; requires the mean metric."
)
def calculate(
    nslc: str,
    sds_dir: str,
    start_date: datetime,
    end_date: datetime,
    window: str,
    metrics: tuple[str, ...],
    channel_type: str,
    minimum_completion_ratio: float,
    output_dir: str | None,
    root_dir: str | None,
    overwrite: bool,
    n_jobs: int,
    verbose: bool,
    lower_freq: float | None,
    higher_freq: float | None,
    corners: int,
    plot: bool,
) -> None:
    """Calculate daily and combined CSV statistics for one NSLC channel.

    Input amplitude units are preserved; no instrument calibration is applied.
    Filtering is disabled unless both passband frequencies are supplied.

    Example:
        uv run rsam calculate --nslc VG.OJN..EHZ --sds-dir data/sds
        --start-date 2025-01-01 --end-date 2025-01-31
    """
    codes = nslc.split(".")
    if (
        len(codes) != 4
        or any(not codes[i] for i in (0, 1, 3))
        or any(not code.isalnum() for code in codes if code)
    ):
        raise click.BadParameter(
            "Use NET.STA.LOC.CHA with alphanumeric codes; only LOC may be empty.",
            param_hint="--nslc",
        )
    if end_date <= start_date:
        raise click.BadParameter(
            "Must be later than --start-date.", param_hint="--end-date"
        )
    if n_jobs == 0:
        raise click.BadParameter("Must be nonzero.", param_hint="--n-jobs")
    if not math.isfinite(minimum_completion_ratio):
        raise click.BadParameter(
            "Must be finite.", param_hint="--minimum-completion-ratio"
        )
    try:
        interval = to_offset(window.lower())
        if interval is None or interval.n <= 0:
            raise ValueError("Interval must be positive.")
    except ValueError as exc:
        raise click.BadParameter(
            "Use a positive pandas interval, such as 10min.", param_hint="--window"
        ) from exc
    if (lower_freq is None) != (higher_freq is None):
        raise click.UsageError("Supply --lower-freq and --higher-freq together.")
    if (
        lower_freq is not None
        and higher_freq is not None
        and not (
            math.isfinite(lower_freq)
            and math.isfinite(higher_freq)
            and 0 < lower_freq < higher_freq
        )
    ):
        raise click.UsageError(
            "Filter frequencies must satisfy 0 < lower-freq < higher-freq."
        )
    if plot and metrics and "mean" not in metrics:
        raise click.UsageError(
            "--plot requires --metric mean (or the default metrics)."
        )

    network, station, location, channel = codes
    try:
        processor = RSAM(
            network=network,
            station=station,
            location=location,
            channel=channel,
            sds_dir=sds_dir,
            start_date=start_date.strftime("%Y-%m-%d"),
            end_date=end_date.strftime("%Y-%m-%d"),
            window=window,
            metrics=list(metrics) if metrics else None,
            channel_type=channel_type,
            minimum_completion_ratio=minimum_completion_ratio,
            output_dir=output_dir,
            root_dir=root_dir,
            overwrite=overwrite,
            n_jobs=n_jobs,
            verbose=verbose,
        )
        if lower_freq is not None and higher_freq is not None:
            processor.filter(lower_freq, higher_freq, corners=corners)
        processor.run()
        if plot and not processor.df.empty:
            processor.plot(show=False)
    except (ValueError, OSError) as exc:
        raise click.ClickException(str(exc)) from exc

    click.echo(f"Combined CSV: {processor.output_file}")
    if processor.df.empty:
        click.echo("No qualifying waveform data; wrote a header-only CSV.")
