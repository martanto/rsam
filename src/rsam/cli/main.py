"""Define the root command group for the RSAM CLI."""

import click


@click.group()
@click.version_option(package_name="rsam", prog_name="rsam")
def cli() -> None:
    """Calculate Real-time Seismic Amplitude Measurement (RSAM)."""
