from unittest.mock import MagicMock, patch

import pytest

from sagent.main import Sagent


@pytest.fixture
def agent():
    s = Sagent()
    s.client = MagicMock()
    return s


def test_sagent_classify_exit_code(agent):
    assert agent.classify_exit_code(0) == "Exit code 0"
    assert agent.classify_exit_code(1) == "General error"
    assert agent.classify_exit_code(137) == "OOM killed (SIGKILL)"
    assert agent.classify_exit_code(139) == "Segmentation fault (SIGSEGV)"
    assert agent.classify_exit_code(127) == "Command not found"
    assert agent.classify_exit_code(999) == "Killed by signal 871"


@pytest.mark.asyncio
async def test_sagent_check_and_upgrade(agent):
    with patch("sagent.main.subprocess.run") as mock_run, patch(
        "sagent.main.__version__", "1.0.0"
    ), patch("platform.system", return_value="Linux"), patch("asyncio.create_task"):
        mock_run.return_value = MagicMock(returncode=0, stderr="", stdout="")

        # Case 1: same version
        assert await agent.check_and_upgrade("1.0.0") is False

        # Case 2: new version
        agent.client.server_url = "http://server"
        assert await agent.check_and_upgrade("1.1.0") is True
        run_calls = [c for c in mock_run.call_args_list if "systemd-run" in str(c)]
        assert len(run_calls) == 1


@pytest.mark.asyncio
async def test_sagent_upload_artifacts(agent, tmp_path):
    artifacts_dir = tmp_path / "artifacts"
    artifacts_dir.mkdir()
    (artifacts_dir / "res.txt").write_text("data")

    with patch("requests.post") as mock_post:
        mock_post.return_value.status_code = 200
        await agent.upload_artifacts("t1", "p1", artifacts_dir)
        assert mock_post.called
