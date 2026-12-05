"""Regression tests for configuration persistence and processor replay."""

import json
import tomllib
from pathlib import Path
from importlib.metadata import PackageNotFoundError, version

import pandas as pd
import pytest

from rsam import RSAM
from rsam.config import RsamConfig, _package_version


def make_processor(tmp_path, **kwargs):
    return RSAM(
        station="OJN",
        channel="EHZ",
        location="00",
        start_date="2025-01-01",
        end_date="2025-01-02",
        sds_dir=str(tmp_path),
        output_dir=str(tmp_path / "output"),
        **kwargs,
    )


@pytest.mark.parametrize("extension", ["yaml", "yml", "json", "JSON"])
def test_save_load_infers_format_and_preserves_all_settings(tmp_path, extension):
    processor = make_processor(tmp_path, metrics="mean")
    processor.filter(0.05, 0.4, corners=2)
    processor.overwrite = True
    processor.minimum_completion_ratio = 0.75
    config = processor.config
    path = tmp_path / "nested" / f"config.{extension}"

    config.save(str(path))
    loaded = RsamConfig.load(str(path))
    restored = RSAM.from_config(loaded)

    assert loaded.to_dict() == config.to_dict()
    assert restored.config.to_init_kwargs() == processor.config.to_init_kwargs()
    assert restored.config.filter_enabled
    assert (restored.config.lower_freq, restored.config.higher_freq) == (0.05, 0.4)
    assert restored.config.corners == 2
    assert loaded.version == version("rsam")
    assert loaded.filter_enabled
    assert (loaded.lower_freq, loaded.higher_freq, loaded.corners) == (0.05, 0.4, 2)
    assert loaded.overwrite
    assert loaded.minimum_completion_ratio == 0.75
    assert loaded.metrics == ["mean"]
    if extension.lower() == "json":
        assert json.loads(path.read_text())["filter_enabled"] is True


def test_run_saves_current_settings_in_a_named_config_file(tmp_path, monkeypatch):
    processor = make_processor(tmp_path)
    processor.filter(0.05, 0.4, corners=2)
    processor.n_jobs = 99
    processor.verbose = True
    processor.overwrite = True
    processor.metrics = ["mean"]
    monkeypatch.setattr("rsam.rsam.cpu_count", lambda: 3)

    processor.run()

    config = RsamConfig.load(str(Path(processor.filtered_dir) / "config.yaml"))
    assert config.to_init_kwargs() == processor.config.to_init_kwargs()
    assert config.n_jobs == 1
    assert config.overwrite
    assert config.verbose
    assert config.filter_enabled
    assert config.metrics == ["mean"]
    assert processor.df.empty
    assert processor.df.columns.tolist() == ["mean"]
    assert pd.read_csv(processor.output_file).columns.tolist() == ["datetime", "mean"]


@pytest.mark.parametrize("as_string", [False, True])
@pytest.mark.parametrize("filtered", [False, True])
def test_from_config_accepts_path_saved_by_run(tmp_path, as_string, filtered):
    processor = make_processor(tmp_path, metrics="mean", window="5min")
    if filtered:
        processor.filter(0.05, 0.4, corners=2)
    processor.run()
    path = Path(processor.filtered_dir) / "config.yaml"

    restored = RSAM.from_config(str(path) if as_string else path)

    assert restored.config.to_init_kwargs() == processor.config.to_init_kwargs()
    assert restored.config.filter_enabled == filtered
    assert restored.config.lower_freq == processor.config.lower_freq
    assert restored.config.higher_freq == processor.config.higher_freq
    assert restored.config.corners == processor.config.corners


def test_from_config_missing_file_raises(tmp_path):
    with pytest.raises(FileNotFoundError, match="Config file not found"):
        RSAM.from_config(tmp_path / "missing.yaml")


def test_relative_root_does_not_change_output_path_on_replay(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    processor = RSAM(
        station="OJN",
        channel="EHZ",
        location="00",
        sds_dir=".",
        start_date="2025-01-01",
        end_date="2025-01-02",
        root_dir="project",
    )

    restored = RSAM(**processor.config.to_init_kwargs())

    assert restored.output_dir == processor.output_dir
    assert Path(processor.output_dir).is_absolute()


def test_unfiltered_and_legacy_configs_can_be_replayed(tmp_path):
    settings = make_processor(tmp_path).config.to_dict()
    for name in ("filter_enabled", "lower_freq", "higher_freq", "corners"):
        settings.pop(name)
    config = RsamConfig.from_dict(settings | {"unknown_future_field": True})

    restored = RSAM.from_config(config)

    assert not restored.config.filter_enabled
    assert restored.config.lower_freq is None
    assert restored.config.higher_freq is None


def test_configuration_snapshot_does_not_share_mutable_metrics(tmp_path):
    processor = make_processor(tmp_path, metrics="mean")
    snapshot = processor.config

    processor.metrics.append("median")

    assert snapshot.metrics == ["mean"]
    assert processor.config.metrics == ["mean", "median"]


@pytest.mark.parametrize("extension,fmt", [("json", "yaml"), ("yaml", "json")])
def test_explicit_format_must_match_extension(tmp_path, extension, fmt):
    path = tmp_path / f"config.{extension}"
    with pytest.raises(ValueError, match="extension"):
        RsamConfig().save(str(path), fmt=fmt)
    assert not path.exists()


@pytest.mark.parametrize("extension,fmt", [("json", "json"), ("yaml", "yaml")])
def test_matching_explicit_format_round_trips(tmp_path, extension, fmt):
    path = tmp_path / f"config.{extension}"
    config = RsamConfig(station="OJN")
    config.save(str(path), fmt=fmt)
    assert RsamConfig.load(str(path)).to_dict() == config.to_dict()


@pytest.mark.parametrize("text", ["[]", "false", '"string"', "0"])
def test_nonmapping_configuration_is_rejected(tmp_path, text):
    path = tmp_path / "config.json"
    path.write_text(text, encoding="utf-8")
    with pytest.raises(ValueError, match="mapping"):
        RsamConfig.load(str(path))


def test_unknown_extensions_are_rejected(tmp_path):
    path = tmp_path / "config.txt"
    config = RsamConfig()
    with pytest.raises(ValueError, match="path"):
        config.save(str(path))
    path.write_text("{}", encoding="utf-8")
    with pytest.raises(ValueError, match="path"):
        RsamConfig.load(str(path))


def test_version_fallback_handles_an_uninstalled_distribution(monkeypatch):
    def missing(name):
        assert name == "rsam"
        raise PackageNotFoundError(name)

    monkeypatch.setattr("rsam.config._pkg_version", missing)
    assert _package_version() == "0.0.0"


def test_yaml_is_a_declared_runtime_dependency():
    project = Path(__file__).resolve().parents[1] / "pyproject.toml"
    metadata = tomllib.loads(project.read_text())
    assert any(
        dependency.lower().startswith("pyyaml")
        for dependency in metadata["project"]["dependencies"]
    )


@pytest.mark.parametrize(
    "kwargs",
    [
        {"filter_enabled": True},
        {"filter_enabled": True, "lower_freq": 0.1},
        {"filter_enabled": True, "lower_freq": 0.4, "higher_freq": 0.1},
    ],
)
def test_incomplete_or_invalid_filter_configs_are_rejected(tmp_path, kwargs):
    config = RsamConfig.from_dict(make_processor(tmp_path).config.to_dict() | kwargs)
    with pytest.raises(ValueError):
        RSAM.from_config(config)


def test_filter_is_opt_in_and_settings_are_excluded_from_constructor(tmp_path):
    processor = make_processor(tmp_path)
    assert not processor.config.filter_enabled

    assert processor.filter(0.05, 0.4, corners=2) is processor
    config = processor.config
    assert not {
        "filter_enabled",
        "lower_freq",
        "higher_freq",
        "corners",
    }.intersection(config.to_init_kwargs())
    assert not RSAM(**config.to_init_kwargs()).config.filter_enabled


@pytest.mark.parametrize(
    "kwargs",
    [
        {"filter_enabled": True},
        {"lower_freq": 0.05},
        {"higher_freq": 0.4},
        {"corners": 2},
    ],
)
def test_constructor_does_not_accept_filter_settings(tmp_path, kwargs):
    with pytest.raises(TypeError, match="unexpected keyword argument"):
        make_processor(tmp_path, **kwargs)
