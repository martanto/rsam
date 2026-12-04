"""Define marker, legend, and RSAM figure settings."""

from dataclasses import field, dataclass


@dataclass
class Marker:
    """Configure scatter marker appearance.

    Attributes:
        symbol (str): Matplotlib marker symbol; defaults to ``"o"``.
        size (int): Scatter marker area in points squared; defaults to ``2``.
        color (str): Matplotlib color; defaults to ``"black"``.
        alpha (float): Opacity from zero to one; defaults to ``0.1``.

    Example:
        >>> marker = Marker(color="red", alpha=0.5)
    """

    symbol: str = "o"
    size: int = 2
    color: str = "black"
    alpha: float = 0.1


@dataclass
class Legend:
    """Configure the figure legend.

    Attributes:
        n_cols (int): Number of legend columns; defaults to ``4``.
        fontsize (int): Text size in points; defaults to ``6``.
        frameon (bool): Whether to draw the frame; defaults to ``False``.

    Example:
        >>> legend = Legend(n_cols=2)
    """

    n_cols: int = 4
    fontsize: int = 6
    frameon: bool = False


@dataclass
class ConfigPlot:
    """Store RSAM figure settings.

    Attributes:
        title (str | None): Figure title, or ``None`` for ``"RSAM"``.
        width (float): Figure width in inches; defaults to ``12``.
        height (float): Figure height in inches; defaults to ``3``.
        rolling_window (str): Stored interval, currently unused by the renderer;
            centered medians use fixed ``6h`` and ``24h`` windows.
        x_days_interval (int): Days between major date ticks; defaults to ``2``.
        x_label_fontsize (int): Date tick text size in points; defaults to ``6``.
        x_label_rotation (int): Date tick rotation in degrees; defaults to ``-15``.
        y_min (float): Lower amplitude limit; defaults to ``0``.
        y_max (float | None): Upper limit, or 1.05 times the maximum mean.
        marker (Marker): Scatter appearance, created independently per instance.
        legend (Legend): Legend appearance, created independently per instance.

    Example:
        >>> config = ConfigPlot(title="Station OJN", width=10)
    """

    title: str | None = None
    width: float = 12.0
    height: float = 3.0
    rolling_window: str = "6h"
    x_days_interval: int = 2
    x_label_fontsize: int = 6
    x_label_rotation: int = -15
    y_min: float = 0
    y_max: float | None = None
    marker: Marker = field(default_factory=Marker)
    legend: Legend = field(default_factory=Legend)
