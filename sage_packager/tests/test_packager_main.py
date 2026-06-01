import os
import pytest
from pathlib import Path
from unittest.mock import MagicMock, patch
from click.testing import CliRunner
from sage_packager.main import main, _build_artifact


@pytest.fixture
def runner():
    return CliRunner()


def test_packager_help(runner):
    result = runner.invoke(main, ["--help"])
    assert result.exit_code == 0
    assert "Sage Packager" in result.output


def test_packager_build_cli_fail(runner):
    """Test build fails without args."""
    result = runner.invoke(main, ["build"])
    assert result.exit_code != 0


def test_build_artifact_logic(tmp_path):
    """Test the internal _build_artifact logic."""
    source = tmp_path / "src"
    source.mkdir()
    (source / "app.py").write_text("def main(): print('hi')")

    output = tmp_path / "dist" / "app.pyz"

    # Mock shiv call
    with patch("subprocess.check_call") as mock_run:
        _build_artifact(source, output, "app:main", "1.0.0")
        assert mock_run.called
        # Check if shiv was called
        cmd = mock_run.call_args[0][0]
        assert "shiv" in cmd
        assert str(output) in cmd
