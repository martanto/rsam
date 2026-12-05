"""Calculate windowed amplitude statistics from an SDS archive."""

import math
from typing import Any, TypeVar
from datetime import UTC, datetime, timedelta
from collections.abc import Callable

import yaml
import click
from pandas.tseries.frequencies import to_offset

from rsam import RSAM
from rsam.config import RsamConfig
from rsam.constants import METRICS


_Command = TypeVar("_Command", bound=Callable[..., None])


def _load_config(ctx: click.Context, param: click.Parameter, value: str | None) -> None:
    """Load saved settings as defaults, preserving explicit CLI overrides.

    Args:
        ctx (click.Context): Command context receiving the configuration defaults.
        param (click.Parameter): Configuration path option for error reporting.
        value (str | None): YAML or JSON path, or None when omitted.

    Raises:
        click.BadParameter: If the configuration cannot be loaded.
    """
    if value is None or ctx.resilient_parsing:
        return
    try:
        config = RsamConfig.load(value)
        defaults = config.to_init_kwargs()
        defaults["nslc"] = ".".join(
            defaults.pop(name) for name in ("network", "station", "location", "channel")
        )
        # YAML also accepts unquoted dates, decoded as datetime.date objects.
        for name in ("start_date", "end_date"):
            if defaults[name] is not None:
                defaults[name] = str(defaults[name])
        metrics = config.metrics
        if metrics is not None and not isinstance(metrics, (str, list)):
            raise ValueError("metrics must be a string, a list of strings, or null.")
        defaults["metrics"] = [metrics] if isinstance(metrics, str) else metrics or []
        if not isinstance(config.filter_enabled, bool):
            raise ValueError("filter_enabled must be a boolean.")
        if config.filter_enabled:
            if config.lower_freq is None or config.higher_freq is None:
                raise ValueError(
                    "Enabled filtering requires both passband frequencies."
                )
            defaults["lower_freq"] = config.lower_freq
            defaults["higher_freq"] = config.higher_freq
        defaults["corners"] = config.corners
    except (OSError, ValueError, TypeError, yaml.YAMLError) as exc:
        raise click.BadParameter(str(exc), ctx=ctx, param=param) from exc

    ctx.default_map = {**(ctx.default_map or {}), **defaults}


def _calculation_options(*, required: bool = True) -> Callable[[_Command], _Command]:
    """Share archive, configuration, filtering, and output options."""

    def decorate(command: _Command) -> _Command:
        options = [
            click.option(
                "--from-config",
                type=click.Path(exists=True, dir_okay=False, readable=True),
                callback=_load_config,
                is_eager=True,
                expose_value=False,
                help="Load YAML or JSON settings; explicit command-line options override them.",
            ),
            click.option(
                "--nslc", required=required, help="NET.STA.LOC.CHA; LOC may be empty."
            ),
            click.option(
                "--sds-dir",
                required=required,
                type=click.Path(exists=True, file_okay=False, readable=True),
                help="Root of the input SDS waveform archive.",
            ),
            click.option(
                "--window",
                default="10min",
                show_default=True,
                help="Pandas aggregation interval.",
            ),
            click.option(
                "--metric",
                "metrics",
                multiple=True,
                type=click.Choice(METRICS),
                help="Statistic to calculate; repeat for multiple. Defaults to all.",
            ),
            click.option(
                "--channel-type",
                default="D",
                show_default=True,
                help="SDS directory type.",
            ),
            click.option(
                "--minimum-completion-ratio",
                default=0.5,
                type=click.FloatRange(0, 1),
                show_default=True,
                help="Minimum daily fraction of finite, unmasked samples.",
            ),
            click.option(
                "--output-dir",
                type=click.Path(file_okay=False),
                help="Output root directory.",
            ),
            click.option(
                "--root-dir",
                type=click.Path(file_okay=False),
                help="Anchor for relative output paths; defaults to current directory.",
            ),
            click.option(
                "--overwrite", is_flag=True, help="Replace existing daily CSV files."
            ),
            click.option(
                "--n-jobs",
                default=1,
                type=int,
                show_default=True,
                help="Nonzero joblib worker count; negative values follow joblib conventions.",
            ),
            click.option(
                "--verbose", is_flag=True, help="Log detailed processing progress."
            ),
            click.option(
                "--lower-freq",
                type=float,
                help="Lower bandpass frequency in Hz; requires --higher-freq.",
            ),
            click.option(
                "--higher-freq",
                type=float,
                help="Upper bandpass frequency in Hz; requires --lower-freq.",
            ),
            click.option(
                "--corners",
                default=4,
                type=click.IntRange(min=1),
                show_default=True,
                help="Bandpass filter order.",
            ),
        ]
        for option in reversed(options):
            command = option(command)
        return command

    return decorate


@click.group(invoke_without_command=True)
@_calculation_options(required=False)
@click.option(
    "--start-date",
    type=click.DateTime(formats=["%Y-%m-%d"]),
    help="First UTC archive day (inclusive); required without a subcommand.",
)
@click.option(
    "--end-date",
    type=click.DateTime(formats=["%Y-%m-%d"]),
    help="Last UTC archive day (inclusive); on or after start date.",
)
@click.option(
    "--plot", is_flag=True, help="Also save a PNG figure; requires the mean metric."
)
@click.pass_context
def calculate(ctx: click.Context, **options: Any) -> None:
    """Calculate daily and combined CSV statistics for one NSLC channel.

    Input amplitude units are preserved; no instrument calibration is applied.
    Filtering is disabled unless both passband frequencies are supplied.

    Example:
        uv run rsam calculate --nslc VG.OJN..EHZ --sds-dir data/sds
        --start-date 2025-01-01 --end-date 2025-01-31
    """
    if ctx.invoked_subcommand is not None:
        # Options for subcommands belong after the subcommand name.
        if any(
            ctx.get_parameter_source(name) == click.core.ParameterSource.COMMANDLINE
            for name in ("from_config", *ctx.params)
        ):
            raise click.UsageError(
                "Place calculation options after the subcommand name."
            )
        return

    for name in ("nslc", "sds_dir", "start_date", "end_date"):
        if options[name] is None:
            raise click.MissingParameter(
                param_hint=f"--{name.replace('_', '-')}", param_type="option"
            )
    _run_calculation(**options)


@calculate.command()
@_calculation_options()
def today(**options: Any) -> None:
    """Calculate today's UTC archive day without plotting.

    Saved date bounds are ignored when loading a configuration file.

    Example:
        uv run rsam calculate today --nslc VG.OJN..EHZ --sds-dir data/sds

    \f
    Args:
        **options (Any): Validated archive, filtering, and output options.
    """
    day = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
    _run_calculation(start_date=day, end_date=day, plot=False, **options)


@click.command()
@click.option(
    "--days",
    required=True,
    type=click.IntRange(min=1),
    help="Number of UTC archive days, including today.",
)
@_calculation_options()
def previous(days: int, **options: Any) -> None:
    """Calculate recent UTC archive days through today without plotting.

    --days 3 includes today and the two preceding days. Saved date bounds
    are ignored when loading a configuration file.

    Example:
        uv run rsam previous --days 3 --nslc VG.OJN..EHZ --sds-dir data/sds

    \f
    Args:
        days (int): Positive number of UTC archive days, including today.
        **options (Any): Validated archive, filtering, and output options.
    """
    end = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
    try:
        start = end - timedelta(days=days - 1)
    except OverflowError as exc:
        raise click.BadParameter(
            "Exceeds the supported date range.", param_hint="--days"
        ) from exc
    _run_calculation(start_date=start, end_date=end, plot=False, **options)


def _run_calculation(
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
    """Validate settings and run the shared CSV calculation pipeline."""
    if end_date < start_date:
        raise click.BadParameter(
            "Must be on or after --start-date.", param_hint="--end-date"
        )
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
