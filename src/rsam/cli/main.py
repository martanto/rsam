"""Define the root command group for the RSAM CLI."""

import click

from rsam.cli.commands.calculate import previous, calculate


@click.group()
@click.version_option(package_name="rsam", prog_name="rsam")
def cli() -> None:
    """Calculate Real-time Seismic Amplitude Measurement (RSAM)."""


cli.add_command(calculate)
cli.add_command(previous)
