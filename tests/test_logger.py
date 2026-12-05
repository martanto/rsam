"""Exercise logging controls in isolated processes to protect shared handlers."""

import os
import sys
import subprocess
from pathlib import Path
from textwrap import dedent, indent

import pytest


LOGGER_PATH = Path(__file__).resolve().parents[1] / "src" / "rsam" / "logger.py"


@pytest.mark.parametrize(
    "scenario",
    [
        pytest.param(
            """
            assert not Path('logs').exists()
            module.set_log_level('warning')
            module.set_log_directory('deferred')
            module.logger.error('disabled message')
            assert not Path('deferred').exists()
            assert os.environ['DISABLE_LOGGING'] == '1'
            assert console.getvalue() == ''
            """,
            id="settings-do-not-enable-disabled-logging",
        ),
        pytest.param(
            """
            module.set_log_level('warning')
            module.enable_logging()
            module.set_log_directory('relocated')
            module.logger.info('hidden info')
            module.logger.warning('visible warning')
            module.disable_logging()
            module.enable_logging()
            module.enable_logging()
            module.logger.info('still hidden')
            module.logger.warning('restored warning')
            assert 'hidden' not in console.getvalue()
            assert console.getvalue().count('visible warning') == 1
            assert console.getvalue().count('restored warning') == 1
            assert 'DISABLE_LOGGING' not in os.environ
            """,
            id="console-level-survives-directory-change-and-toggle",
        ),
        pytest.param(
            """
            module.enable_logging()
            try:
                module.set_log_level('invalid-level')
            except ValueError:
                pass
            else:
                raise AssertionError('Expected ValueError')
            module.logger.info('logging still works')
            assert 'logging still works' in console.getvalue()
            """,
            id="invalid-level-preserves-handlers",
        ),
        pytest.param(
            """
            module.enable_logging()
            module.logger.debug('debug record')
            module.logger.bind(category='processing').error('error record')
            module.logger.complete()
            general = next(Path('logs').glob('rsam_*.log')).read_text()
            errors = next(Path('logs').glob('errors_*.log')).read_text()
            assert 'debug record' in general
            assert 'error record' in general
            assert 'error record' in errors
            assert 'debug record' not in errors
            assert 'debug record' not in console.getvalue()
            assert len(list(Path('logs').glob('*.log'))) == 2
            assert module.get_logger() is module.logger
            module.disable_logging()
            module.disable_logging()
            module.logger.error('disabled record')
            assert 'disabled record' not in console.getvalue()
            """,
            id="file-levels-and-disable",
        ),
    ],
)
def test_logging_controls(tmp_path, scenario):
    script = f"""
import importlib.util
import io
import os
import sys
from pathlib import Path

console = io.StringIO()
sys.stderr = console
spec = importlib.util.spec_from_file_location('isolated_logger', {str(LOGGER_PATH)!r})
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
try:
{indent(dedent(scenario), "    ")}
finally:
    sys.stderr = sys.__stderr__
    module.logger.remove()
"""
    result = subprocess.run(
        [sys.executable, "-c", script],
        cwd=tmp_path,
        env={**os.environ, "DISABLE_LOGGING": "1"},
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert result.returncode == 0, result.stdout + result.stderr
