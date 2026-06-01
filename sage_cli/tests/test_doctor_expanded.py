import sys
from unittest.mock import MagicMock, patch

import pytest
from click.testing import CliRunner

from sage_cli.main import Doctor, check_python_version, check_pyz_support, cli


@pytest.fixture
def runner():
    return CliRunner()


def test_doctor_class_initialization():
    doc = Doctor()
    assert len(doc.checks) == 0
    assert doc.context == {}


def test_check_python_version():
    doc = Doctor()
    passed, msg, prescription = check_python_version({})
    assert passed is True
    assert "Python" in msg


def test_check_pyz_support_missing():
    with patch("shiv.__version__", side_effect=ImportError):
        # We need to simulate shiv not being importable
        with patch.dict("sys.modules", {"shiv": None}):
            passed, msg, prescription = check_pyz_support({})
            assert passed is False
            assert "Shiv not found" in msg
            assert prescription["text"] == "Install shiv"


def test_doctor_report_formatting(runner):
    # This test just ensures the command runs without crashing
    # We mock most checks to keep it fast
    with patch("sage_cli.main.discover_server", return_value=None), patch(
        "sage_cli.main.discover_store", return_value=None
    ):
        # 'n' to every fix prompt — doctor may ask multiple times, one per
        # available remediation, so feed enough lines to cover them all.
        result = runner.invoke(cli, ["doctor"], input="n\n" * 20)
        assert result.exit_code == 0
        assert "Sage Doctor - Diagnostics Report" in result.output
        assert "Environment Checks:" in result.output


def test_fix_missing_dependency():
    # Mock subprocess.run to simulate pip install success
    with patch("subprocess.run") as mock_run:
        mock_run.return_value = MagicMock(returncode=0)

        # We need a check that has a fix. check_psutil_support is one.
        from sage_cli.main import check_psutil_support

        # Mocking import to fail
        with patch.dict("sys.modules", {"psutil": None}):
            passed, msg, prescription = check_psutil_support({})
            assert passed is False
            assert "fix" in prescription

            # Execute fix
            success, fix_msg = prescription["fix"]()
            assert success is True
            assert "Installed psutil" in fix_msg
            mock_run.assert_called_with(
                [sys.executable, "-m", "pip", "install", "psutil"], capture_output=True
            )
