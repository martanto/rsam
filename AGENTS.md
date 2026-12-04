# Project instructions

## Purpose

`rsam` calculates Real-time Seismic Amplitude Measurement (RSAM) from seismic
waveforms for volcano monitoring. The README describes the intended metric as
the mean absolute amplitude of a bandpass-filtered velocity signal over
10-minute intervals. Window length and filter settings are configurable in the
current API; inspect the implementation before describing a feature as complete.

## Environment and commands

- Target Python 3.11 or newer, as specified in `pyproject.toml`.
- Always use `uv` for Python dependencies and execution.
- Install the project and development tools with `uv sync`.
- Add runtime dependencies with `uv add <package>` and development tools with
  `uv add --dev <package>`.
- Run scripts with `uv run <script>` and tools with `uv run <tool>`.
- Do not use or suggest `pip` unless the user explicitly requests it.
- Keep `uv.lock` consistent with dependency changes.

## Repository layout

- `src/rsam/rsam.py`: `RSAM` class, SDS file discovery, waveform loading,
  optional bandpass filtering, amplitude statistics, and daily CSV output.
- `src/rsam/utils.py`: date validation, paths, and data completeness helpers.
- `src/rsam/config.py`: configuration dataclasses and serialization helpers.
- `src/rsam/logger.py`: shared Loguru configuration.
- `src/rsam/__init__.py`: public `RSAM` export and package metadata.
- `main.py`: local usage example with a machine-specific SDS data path.
- `ruff.toml` and `ty.toml`: linting, formatting, and type-check settings.

## Implementation conventions

- Keep reusable processing code inside `src/rsam`; keep examples thin.
- Use type annotations and Google-style docstrings for public APIs.
- Follow the existing Ruff configuration, including the 88-character line length.
- Use ObsPy for waveform operations, NumPy for numerical work, and pandas for
  indexed aggregation and tabular output.
- Preserve existing user changes and avoid unrelated refactors.
- Keep waveform archives, generated outputs, logs, and credentials out of commits.
- Use configurable data paths; do not depend on the path in `main.py`.

## Scientific correctness

- Make preprocessing order, filter parameters, amplitude units, window alignment,
  and timestamp conventions explicit when changing calculations.
- Distinguish raw instrument counts from calibrated ground velocity. Do not label
  output as physical velocity without an appropriate calibration step.
- Handle waveform gaps, masked samples, overlaps, and incomplete windows
  explicitly. Do not silently convert missing observations into measured zeros.
- Preserve source waveforms; document any intentional in-place transformations.
- Treat the current code as work in progress. Verify aggregation, return values,
  metric selection, and execution modes before relying on them.

## Validation

- For code changes, run `uv run ruff check .`, `uv run ruff format --check .`,
  and `uv run ty check` as appropriate to the affected code.
- `ty.toml` currently points to `.venv/bin/python`; account for the local
  platform if environment discovery fails.
- No test suite is present at initialization. Add focused tests under `tests/`
  for calculation changes, using synthetic waveforms and temporary output paths.
- Install pytest with `uv sync --extra dev` when needed, then run
  `uv run pytest` or a targeted test path.
- Test known amplitudes, window boundaries, and missing-data behavior without
  requiring the user's seismic archive or network access.
- Report checks actually run and any failures or unavailable prerequisites.
