import pytest
import json
import os
import subprocess
from pathlib import Path
from unittest.mock import MagicMock, patch, AsyncMock
import pytest
import httpx


@pytest.mark.skip(reason="sagescript sidecar merging deprecated")
def test_end_to_end_sidecar_submission():
    project_name = "test_e2e_data"
    script_path = "model.sage"

    # 1. Create project
    if os.path.exists(project_name):
        shutil = __import__("shutil")
        shutil.rmtree(project_name)

    # export PYTHONPATH to include current dir for sage_cli
    env = os.environ.copy()
    env["PYTHONPATH"] = f"{os.getcwd()}:{env.get('PYTHONPATH', '')}"

    os.makedirs(project_name)
    os.makedirs(f"{project_name}/.sage")

    with open(f"{project_name}/MANIFEST.json", "w") as f:
        json.dump(
            {
                "name": project_name,
                "version": "0.1.0",
                "type": "SAGESCRIPT",
                "entrypoint": [script_path],
            },
            f,
        )

    with open(f"{project_name}/{script_path}", "w") as f:
        f.write(f"""
        task {project_name} {{
            data {{
                inputs {{
                    {{ source: "store://datasets/mnist", path: "/data" }}
                }}
                outputs {{
                    {{ path: "/output", destination: "store://results" }}
                }}
            }}
            model M {{ input(1) Dense(1) }}
            train {{ epochs: 1 }}
        }}
        """)

    # 2. Build (generates sidecar)
    original_cwd = os.getcwd()
    os.chdir(project_name)
    try:
        subprocess.run(["python3", "-m", "sage_cli.main", "build"], env=env, check=True)

        # Ensure state file exists
        state_path = Path(".sage") / "state"
        if not state_path.exists():
            with open(state_path, "w") as f:
                json.dump(
                    {
                        "project_name": project_name,
                        "last_build": f"{project_name}-0.1.0.tar.gz",
                        "last_hash": "dummy-hash",
                    },
                    f,
                )

        # 3. Deploy (Mocking the server request)
        from click.testing import CliRunner
        from sage_cli.main import deploy

        runner = CliRunner()

        # Mock URLs
        server_url = "http://localhost:54321"
        store_url = "http://localhost:54322"

        # Setup Async Mocks
        mock_resp_404 = MagicMock(spec=httpx.Response)
        mock_resp_404.status_code = 404

        mock_resp_200 = MagicMock(spec=httpx.Response)
        mock_resp_200.status_code = 200
        mock_resp_200.json.return_value = {"status": "ok", "task_id": "test-uuid"}
        mock_resp_200.raise_for_status = MagicMock()

        with patch(
            "httpx.AsyncClient.get", new_callable=AsyncMock, return_value=mock_resp_404
        ), patch(
            "httpx.AsyncClient.post", new_callable=AsyncMock, return_value=mock_resp_200
        ) as mock_post, patch(
            "sage_cli.main._upload_to_store",
            new_callable=AsyncMock,
            return_value={"url": "http://dummy-store/pkg.tar.gz"},
        ), patch(
            "sage_cli.main.discover_server", return_value=server_url
        ), patch(
            "sage_cli.main.discover_store", return_value=store_url
        ):

            result = runner.invoke(
                deploy,
                ["--server", server_url, "--store", store_url],
            )

            assert result.exit_code == 0
            assert "Merged artifact sidecar" in result.output

            # Find the submit call (last post to /submit)
            mock_post.assert_called()
            # args, kwargs = mock_post.call_args
            # Find the call that contains "/submit"
            submit_call = None
            for call_args in mock_post.call_args_list:
                if "/submit" in call_args[0][0]:
                    submit_call = call_args
                    break

            assert submit_call is not None
            payload = submit_call[1]["json"]
            assert len(payload["artifacts"]) == 1
            assert payload["artifacts"][0]["mount_path"] == "/data"
            assert payload["artifacts"][0]["store_path"] == "datasets/mnist"
            assert payload["output_artifacts"][0]["destination"] == "store://results"

    finally:
        os.chdir(original_cwd)
        if os.path.exists(project_name):
            shutil = __import__("shutil")
            shutil.rmtree(project_name)
