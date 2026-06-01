import os
import shutil
import tempfile
import pytest
import requests_mock
import unittest.mock as mock
import sys
import torch
import importlib
from sage_script.compiler.parser import SageParser
from sage_script.compiler.converter import Converter
from sage_script.backends.pytorch_backend import PyTorchBackend


def test_e2e_ai_training_resume():
    # 1. Prepare a .sage script
    script_content = """
model SimpleModel {
    input(1, 28, 28)
    flatten()
    dense(10)
    softmax()
}

train {
    optimizer: "adam"
    epochs: 2
    batch_size: 2
    learning_rate: 0.001
}
"""

    with tempfile.TemporaryDirectory() as tmpdir:
        # Create script file
        script_path = os.path.join(tmpdir, "test.sage")
        with open(script_path, "w") as f:
            f.write(script_content)

        # 2. Compile
        parser = SageParser()
        ast = parser.parse(script_content)
        converter = Converter()
        sir = converter.convert(ast)

        backend = PyTorchBackend()
        output_dir = os.path.join(tmpdir, "output")
        os.makedirs(output_dir, exist_ok=True)
        generated_files = backend.generate(sir, output_dir)

        for name, content in generated_files.items():
            with open(os.path.join(output_dir, name), "w") as f:
                f.write(content)

        # 3. Setup environment and mock
        store_url = "http://mock-store.local"
        task_id = "test-task-123"
        checkpoint_url = f"{store_url}/artifacts/{task_id}/checkpoint.pt"

        os.environ["SAGE_STORE_URL"] = store_url
        os.environ["SAGE_TASK_ID"] = task_id
        os.environ["SAGE_AUTH_TOKEN"] = "fake-token"

        # Mocking datasets to avoid downloading MNIST
        mock_dataset = mock.MagicMock()
        mock_dataset.__len__.return_value = 4
        mock_dataset.__getitem__.return_value = (torch.randn(1, 28, 28), 1)

        # We'll use requests_mock to catch the upload/download
        with requests_mock.Mocker() as m:
            # First run: Simulate failure after 1st epoch
            m.put(checkpoint_url, status_code=200)
            m.get(checkpoint_url, status_code=404)  # Not there yet

            # To simulate "killing", we'll let it finish 1 epoch and then raise
            with mock.patch(
                "torchvision.datasets.MNIST", return_value=mock_dataset
            ), mock.patch("torchvision.datasets.CIFAR10", return_value=mock_dataset):

                # CHDIR to output_dir so 'main' and 'checkpoint.pt' are in the same place
                original_cwd = os.getcwd()
                os.chdir(output_dir)
                if output_dir not in sys.path:
                    sys.path.insert(0, output_dir)

                try:
                    # Import the generated main
                    if "main" in sys.modules:
                        del sys.modules["main"]
                    main = importlib.import_module("main")

                    # We want to stop after 1 epoch.
                    original_upload = main.upload_to_store
                    upload_calls = []

                    def side_effect_upload(path):
                        upload_calls.append(path)
                        original_upload(path)
                        if len(upload_calls) == 1:
                            raise Exception("Simulated Failure")

                    with mock.patch(
                        "main.upload_to_store", side_effect=side_effect_upload
                    ):
                        try:
                            main.train()
                        except Exception as e:
                            if str(e) != "Simulated Failure":
                                raise e

                    assert len(upload_calls) == 1
                    assert m.called

                    # Find requests to checkpoint_url
                    checkpoint_requests = [
                        r for r in m.request_history if r.url == checkpoint_url
                    ]
                    assert len(checkpoint_requests) >= 2
                    assert checkpoint_requests[0].method == "GET"
                    assert checkpoint_requests[1].method == "PUT"

                    # 4. Second run: Resume
                    with open("checkpoint.pt", "rb") as f:
                        checkpoint_data = f.read()

                    current_count = len(m.request_history)
                    m.get(checkpoint_url, content=checkpoint_data)
                    m.put(checkpoint_url, status_code=200)

                    os.remove("checkpoint.pt")

                    # Run again.
                    main.train()

                    resume_requests = m.request_history[current_count:]
                    resume_get = [
                        r
                        for r in resume_requests
                        if r.method == "GET" and r.url == checkpoint_url
                    ]
                    assert len(resume_get) > 0

                    resume_put = [
                        r
                        for r in resume_requests
                        if r.method == "PUT" and r.url == checkpoint_url
                    ]
                    assert len(resume_put) > 0

                finally:
                    os.chdir(original_cwd)
                    if output_dir in sys.path:
                        sys.path.remove(output_dir)

        # Cleanup
        if "main" in sys.modules:
            del sys.modules["main"]
        if "model" in sys.modules:
            del sys.modules["model"]


def test_sage_syntax_error_diagnostics():
    parser = SageParser()
    bad_script = """
model Test {
    input(1, 28, 28)
    layers {
        flatten()
        THIS IS WRONG
    }
}
"""
    from sage_script.compiler.parser import SageSyntaxError

    with pytest.raises(SageSyntaxError) as excinfo:
        parser.parse(bad_script)

    assert "Syntax error at line 4" in str(excinfo.value)
    assert "Context:" in str(excinfo.value)
