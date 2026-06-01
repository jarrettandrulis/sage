"""
Tests to increase coverage for sage_script components:
- main.py: CLI entry point, compile/run/package commands
- compiler/sir.py: SIR data structures, estimation methods
- backends/jax_backend.py: JAX code generation, layer mapping
- backends/onnx_backend.py: ONNX export code generation
- backends/pytorch_backend.py: PyTorch code generation, layer mapping, DDP
"""

import json
import os
import tarfile
from unittest.mock import MagicMock, mock_open, patch, call

import pytest

from sage_script.compiler.sir import (
    SIR,
    SIRDataBlock,
    SIRLayer,
    SIRModel,
    SIRPythonBlock,
    SIRTask,
    SIRTrainingConfig,
)
from sage_script.backends.pytorch_backend import PyTorchBackend
from sage_script.backends.jax_backend import JaxBackend
from sage_script.backends.onnx_backend import ONNXBackend
from sage_script.main import compile_script, package_task, main as cli_main

# ---------------------------------------------------------------------------
# SIR data structures (sir.py)
# ---------------------------------------------------------------------------


class TestSIRLayer:
    def test_defaults(self):
        layer = SIRLayer(type="dense")
        assert layer.type == "dense"
        assert layer.params == {}

    def test_with_params(self):
        layer = SIRLayer(type="conv2d", params={"filters": 64, "kernel": 5})
        assert layer.params["filters"] == 64
        assert layer.params["kernel"] == 5


class TestSIRModel:
    def _simple_model(self):
        return SIRModel(
            name="TestNet",
            input_shape=[1, 28, 28],
            layers=[
                SIRLayer(type="conv2d", params={"filters": 32, "kernel": 3}),
                SIRLayer(type="maxpool", params={"size": 2}),
                SIRLayer(type="flatten"),
                SIRLayer(type="dense", params={"_args": [128]}),
                SIRLayer(type="dense", params={"_args": [10]}),
            ],
        )

    def test_estimate_parameters_conv2d(self):
        model = SIRModel(
            name="M",
            input_shape=[1, 28, 28],
            layers=[SIRLayer(type="conv2d", params={"filters": 32, "kernel": 3})],
        )
        params = model.estimate_parameters()
        # (3*3*1 + 1) * 32 = 320
        assert params == 320

    def test_estimate_parameters_dense(self):
        model = SIRModel(
            name="M",
            input_shape=[10],
            layers=[SIRLayer(type="dense", params={"_args": [5]})],
        )
        params = model.estimate_parameters()
        # (10 + 1) * 5 = 55
        assert params == 55

    def test_estimate_parameters_flatten(self):
        model = SIRModel(
            name="M",
            input_shape=[3, 4, 4],
            layers=[
                SIRLayer(type="flatten"),
                SIRLayer(type="dense", params={"_args": [10]}),
            ],
        )
        params = model.estimate_parameters()
        # flatten: 3*4*4 = 48 -> dense: (48+1)*10 = 490
        assert params == 490

    def test_estimate_parameters_maxpool(self):
        model = SIRModel(
            name="M",
            input_shape=[1, 8, 8],
            layers=[
                SIRLayer(type="maxpool", params={"size": 2}),
                SIRLayer(type="flatten"),
                SIRLayer(type="dense", params={"_args": [4]}),
            ],
        )
        params = model.estimate_parameters()
        # maxpool: [1, 4, 4] -> flatten: 16 -> dense: (16+1)*4 = 68
        assert params == 68

    def test_estimate_parameters_full_model(self):
        model = self._simple_model()
        params = model.estimate_parameters()
        assert params > 0

    def test_estimate_vram_usage(self):
        model = self._simple_model()
        vram = model.estimate_vram_usage(batch_size=32)
        assert vram > 0
        assert isinstance(vram, int)

    def test_estimate_vram_usage_custom_dtype(self):
        model = self._simple_model()
        vram_fp32 = model.estimate_vram_usage(batch_size=1, dtype_size=4)
        vram_fp16 = model.estimate_vram_usage(batch_size=1, dtype_size=2)
        assert vram_fp32 > vram_fp16

    def test_estimate_vram_conv2d_shape_tracking(self):
        """VRAM estimation tracks shapes through conv2d layers."""
        model = SIRModel(
            name="M",
            input_shape=[1, 16, 16],
            layers=[
                SIRLayer(type="conv2d", params={"filters": 8, "kernel": 3}),
            ],
        )
        vram = model.estimate_vram_usage(batch_size=4)
        assert vram > 0

    def test_estimate_vram_dense_shape_tracking(self):
        """VRAM estimation tracks shapes through dense layers."""
        model = SIRModel(
            name="M",
            input_shape=[10],
            layers=[
                SIRLayer(type="dense", params={"_args": [5]}),
            ],
        )
        vram = model.estimate_vram_usage(batch_size=2)
        assert vram > 0

    def test_estimate_vram_maxpool_shape_tracking(self):
        """VRAM estimation tracks shapes through maxpool layers."""
        model = SIRModel(
            name="M",
            input_shape=[2, 8, 8],
            layers=[
                SIRLayer(type="maxpool", params={"size": 2}),
            ],
        )
        vram = model.estimate_vram_usage(batch_size=1)
        assert vram > 0


class TestSIRTrainingConfig:
    def test_defaults(self):
        cfg = SIRTrainingConfig(optimizer="adam")
        assert cfg.batch_size == 32
        assert cfg.epochs == 10
        assert cfg.learning_rate == 0.001
        assert cfg.distributed is False
        assert cfg.mixed_precision is False
        assert cfg.precision == "float32"
        assert cfg.device_preference == "auto"
        assert cfg.dataset == "MNIST"

    def test_custom_values(self):
        cfg = SIRTrainingConfig(
            optimizer="sgd",
            batch_size=64,
            epochs=20,
            learning_rate=0.01,
            distributed=True,
            mixed_precision=True,
            precision="float16",
            device_preference="cuda",
            dataset={"type": "ImageFolder", "params": {"_args": ["./images"]}},
        )
        assert cfg.optimizer == "sgd"
        assert cfg.distributed is True
        assert isinstance(cfg.dataset, dict)


class TestSIRDataBlock:
    def test_defaults(self):
        d = SIRDataBlock()
        assert d.inputs == []
        assert d.outputs == []

    def test_with_data(self):
        d = SIRDataBlock(
            inputs=[{"name": "dataset", "path": "/data"}],
            outputs=[{"name": "model", "path": "/output"}],
        )
        assert len(d.inputs) == 1
        assert len(d.outputs) == 1


class TestSIRPythonBlock:
    def test_creation(self):
        b = SIRPythonBlock(code="print('hello')")
        assert b.code == "print('hello')"


class TestSIRTask:
    def test_defaults(self):
        model = SIRModel(name="M", input_shape=[1], layers=[])
        training = SIRTrainingConfig(optimizer="adam")
        task = SIRTask(name="t", model=model, training=training)
        assert task.data is None
        assert task.depends_on == []
        assert task.python_blocks == []

    def test_with_dependencies(self):
        model = SIRModel(name="M", input_shape=[1], layers=[])
        training = SIRTrainingConfig(optimizer="adam")
        task = SIRTask(
            name="t",
            model=model,
            training=training,
            depends_on=["preprocess"],
            python_blocks=[SIRPythonBlock(code="x = 1")],
        )
        assert task.depends_on == ["preprocess"]
        assert len(task.python_blocks) == 1


class TestSIR:
    def test_defaults(self):
        sir = SIR()
        assert sir.model is None
        assert sir.training is None
        assert sir.plugins == []
        assert sir.data is None
        assert sir.tasks == []
        assert sir.python_blocks == []

    def test_with_tasks(self):
        model = SIRModel(name="M", input_shape=[1], layers=[])
        training = SIRTrainingConfig(optimizer="adam")
        task = SIRTask(name="t", model=model, training=training)
        sir = SIR(tasks=[task], plugins=["wandb"])
        assert len(sir.tasks) == 1
        assert sir.plugins == ["wandb"]


# ---------------------------------------------------------------------------
# PyTorch Backend (pytorch_backend.py)
# ---------------------------------------------------------------------------


class TestPyTorchBackend:
    def _make_task(self, **train_kwargs):
        model = SIRModel(
            name="Net",
            input_shape=[1, 28, 28],
            layers=[
                SIRLayer(type="conv2d", params={"filters": 16, "kernel": 3}),
                SIRLayer(type="relu"),
                SIRLayer(type="maxpool", params={"size": 2}),
                SIRLayer(type="batchnorm"),
                SIRLayer(type="flatten"),
                SIRLayer(type="dense", params={"_args": [64]}),
                SIRLayer(type="dropout", params={"_args": [0.3]}),
                SIRLayer(type="softmax"),
                SIRLayer(type="dense", params={"_args": [10]}),
            ],
        )
        training = SIRTrainingConfig(optimizer="adam", **train_kwargs)
        return SIRTask(name="train", model=model, training=training)

    def test_generate_for_task_files(self):
        backend = PyTorchBackend()
        task = self._make_task()
        files = backend.generate_for_task(task, "out")
        assert "model.py" in files
        assert "main.py" in files
        assert "requirements.txt" in files

    def test_model_generation_layers(self):
        backend = PyTorchBackend()
        task = self._make_task()
        model_py = backend._generate_model(task.model)
        assert "nn.LazyConv2d(16, kernel_size=3)" in model_py
        assert "nn.ReLU()" in model_py
        assert "nn.MaxPool2d(2)" in model_py
        assert "nn.LazyBatchNorm2d()" in model_py
        assert "nn.Flatten()" in model_py
        assert "nn.LazyLinear(64)" in model_py
        assert "nn.Dropout(0.3)" in model_py
        assert "nn.Softmax(dim=1)" in model_py

    def test_map_layer_lstm(self):
        backend = PyTorchBackend()
        result = backend._map_layer("lstm", {"input_size": 10, "hidden_size": 64})
        assert "nn.LSTM" in result
        assert "input_size=10" in result
        assert "hidden_size=64" in result

    def test_map_layer_transformer_encoder(self):
        backend = PyTorchBackend()
        result = backend._map_layer(
            "transformer_encoder", {"d_model": 256, "nhead": 4, "num_layers": 3}
        )
        assert "nn.TransformerEncoder" in result
        assert "d_model=256" in result
        assert "nhead=4" in result
        assert "num_layers=3" in result

    def test_map_layer_unknown(self):
        backend = PyTorchBackend()
        result = backend._map_layer("foobar", {})
        assert "Unknown layer" in result

    def test_distributed_training(self):
        backend = PyTorchBackend()
        task = self._make_task(distributed=True)
        files = backend.generate_for_task(task, "out")
        main_py = files["main.py"]
        assert "DistributedDataParallel" in main_py
        assert "setup_ddp()" in main_py
        assert "set_epoch(epoch)" in main_py

    def test_mixed_precision_float16(self):
        backend = PyTorchBackend()
        task = self._make_task(mixed_precision=True, precision="float16")
        files = backend.generate_for_task(task, "out")
        main_py = files["main.py"]
        assert "use_amp = True" in main_py
        assert "torch.float16" in main_py

    def test_precision_bfloat16(self):
        backend = PyTorchBackend()
        task = self._make_task(precision="bfloat16")
        main_py = backend._generate_training_loop(task)
        assert "torch.bfloat16" in main_py

    def test_sgd_optimizer(self):
        backend = PyTorchBackend()
        model = SIRModel(name="M", input_shape=[1], layers=[])
        training = SIRTrainingConfig(optimizer="sgd")
        task = SIRTask(name="t", model=model, training=training)
        main_py = backend._generate_training_loop(task)
        assert "optim.SGD" in main_py

    def test_dataset_dict_imagefolder(self):
        backend = PyTorchBackend()
        model = SIRModel(name="M", input_shape=[3, 32, 32], layers=[])
        training = SIRTrainingConfig(
            optimizer="adam",
            dataset={
                "type": "ImageFolder",
                "params": {"_args": ["./imgs"], "root": "./imgs"},
            },
        )
        task = SIRTask(name="t", model=model, training=training)
        main_py = backend._generate_training_loop(task)
        assert "ImageFolder" in main_py

    def test_dataset_dict_cifar10(self):
        backend = PyTorchBackend()
        model = SIRModel(name="M", input_shape=[3, 32, 32], layers=[])
        training = SIRTrainingConfig(
            optimizer="adam",
            dataset={"type": "CIFAR10", "params": {"root": "./data"}},
        )
        task = SIRTask(name="t", model=model, training=training)
        main_py = backend._generate_training_loop(task)
        assert "CIFAR10" in main_py

    def test_dataset_dict_unknown_type(self):
        backend = PyTorchBackend()
        model = SIRModel(name="M", input_shape=[3, 32, 32], layers=[])
        training = SIRTrainingConfig(
            optimizer="adam",
            dataset={"type": "CustomDS", "params": {}},
        )
        task = SIRTask(name="t", model=model, training=training)
        main_py = backend._generate_training_loop(task)
        # Falls back to MNIST
        assert "MNIST" in main_py

    def test_dataset_string_cifar10(self):
        backend = PyTorchBackend()
        model = SIRModel(name="M", input_shape=[3, 32, 32], layers=[])
        training = SIRTrainingConfig(optimizer="adam", dataset="cifar10")
        task = SIRTask(name="t", model=model, training=training)
        main_py = backend._generate_training_loop(task)
        assert "CIFAR10" in main_py

    def test_generate_legacy_no_model(self):
        backend = PyTorchBackend()
        sir = SIR()
        result = backend.generate(sir, "out")
        assert result == {}

    def test_generate_legacy_with_model(self):
        backend = PyTorchBackend()
        model = SIRModel(name="M", input_shape=[1], layers=[])
        training = SIRTrainingConfig(optimizer="adam")
        sir = SIR(model=model, training=training)
        result = backend.generate(sir, "out")
        assert "model.py" in result

    def test_dropout_default(self):
        backend = PyTorchBackend()
        result = backend._map_layer("dropout", {})
        assert "0.5" in result

    def test_map_layer_conv2d_defaults(self):
        backend = PyTorchBackend()
        result = backend._map_layer("conv2d", {})
        assert "32" in result
        assert "kernel_size=3" in result

    def test_map_layer_dense_with_args(self):
        backend = PyTorchBackend()
        result = backend._map_layer("dense", {"_args": [256]})
        assert "256" in result


# ---------------------------------------------------------------------------
# JAX Backend (jax_backend.py)
# ---------------------------------------------------------------------------


class TestJaxBackend:
    def _make_task(self):
        model = SIRModel(
            name="JNet",
            input_shape=[1, 28, 28, 1],
            layers=[
                SIRLayer(type="conv2d", params={"filters": 16, "kernel": 3}),
                SIRLayer(type="relu"),
                SIRLayer(type="maxpool", params={"size": 2}),
                SIRLayer(type="flatten"),
                SIRLayer(type="dropout", params={"_args": [0.25]}),
                SIRLayer(type="batchnorm"),
                SIRLayer(type="dense", params={"_args": [10]}),
                SIRLayer(type="softmax"),
            ],
        )
        training = SIRTrainingConfig(optimizer="adam", epochs=5)
        return SIRTask(name="jax_train", model=model, training=training)

    def test_generate_for_task_files(self):
        backend = JaxBackend()
        task = self._make_task()
        files = backend.generate_for_task(task, "out")
        assert "model.py" in files
        assert "main.py" in files
        assert "requirements.txt" in files

    def test_model_layers(self):
        backend = JaxBackend()
        task = self._make_task()
        model_py = backend._generate_model(task.model)
        assert "nn.Conv(features=16" in model_py
        assert "nn.relu" in model_py
        assert "nn.max_pool" in model_py
        assert "nn.Dense(features=10)" in model_py
        assert "nn.softmax" in model_py
        assert "nn.Dropout(rate=0.25)" in model_py
        assert "nn.BatchNorm" in model_py

    def test_map_layer_flatten(self):
        backend = JaxBackend()
        result = backend._map_layer("flatten", {})
        assert "reshape" in result

    def test_map_layer_unknown(self):
        backend = JaxBackend()
        result = backend._map_layer("unknown_layer", {})
        assert "Unknown layer" in result

    def test_map_layer_dense_default(self):
        backend = JaxBackend()
        result = backend._map_layer("dense", {})
        assert "128" in result

    def test_map_layer_dropout_default(self):
        backend = JaxBackend()
        result = backend._map_layer("dropout", {})
        assert "0.5" in result

    def test_training_loop_sgd(self):
        backend = JaxBackend()
        model = SIRModel(name="M", input_shape=[1], layers=[])
        training = SIRTrainingConfig(optimizer="sgd", epochs=2, learning_rate=0.1)
        task = SIRTask(name="t", model=model, training=training)
        main_py = backend._generate_training_loop(task)
        assert "optax.sgd" in main_py

    def test_training_loop_adam(self):
        backend = JaxBackend()
        model = SIRModel(name="M", input_shape=[1], layers=[])
        training = SIRTrainingConfig(optimizer="adam", epochs=2)
        task = SIRTask(name="t", model=model, training=training)
        main_py = backend._generate_training_loop(task)
        assert "optax.adam" in main_py

    def test_generate_legacy_no_model(self):
        backend = JaxBackend()
        sir = SIR()
        result = backend.generate(sir, "out")
        assert result == {}

    def test_generate_legacy_with_model(self):
        backend = JaxBackend()
        model = SIRModel(name="M", input_shape=[1], layers=[])
        training = SIRTrainingConfig(optimizer="adam")
        sir = SIR(model=model, training=training, data=SIRDataBlock())
        result = backend.generate(sir, "out")
        assert "model.py" in result

    def test_training_loop_has_store_helpers(self):
        backend = JaxBackend()
        model = SIRModel(name="M", input_shape=[1], layers=[])
        training = SIRTrainingConfig(optimizer="adam")
        task = SIRTask(name="t", model=model, training=training)
        main_py = backend._generate_training_loop(task)
        assert "upload_to_store" in main_py
        assert "download_from_store" in main_py


# ---------------------------------------------------------------------------
# ONNX Backend (onnx_backend.py)
# ---------------------------------------------------------------------------


class TestONNXBackend:
    def test_generate_for_task(self):
        backend = ONNXBackend()
        model = SIRModel(
            name="OnnxNet",
            input_shape=[1, 28, 28],
            layers=[SIRLayer(type="dense", params={"_args": [10]})],
        )
        training = SIRTrainingConfig(optimizer="adam")
        task = SIRTask(name="t", model=model, training=training)
        files = backend.generate_for_task(task, "out")
        assert "export_onnx.py" in files
        assert "model.py" in files
        assert "OnnxNet" in files["export_onnx.py"]
        assert "torch.onnx.export" in files["export_onnx.py"]

    def test_generate_legacy_no_model(self):
        backend = ONNXBackend()
        sir = SIR()
        result = backend.generate(sir, "out")
        assert result == {}

    def test_generate_legacy_with_model(self):
        backend = ONNXBackend()
        model = SIRModel(name="M", input_shape=[1], layers=[])
        training = SIRTrainingConfig(optimizer="adam")
        sir = SIR(model=model, training=training)
        result = backend.generate(sir, "out")
        assert "export_onnx.py" in result
        assert "model.py" in result

    def test_generate_legacy_no_training(self):
        """When training is None, ONNX backend creates a default SIRTrainingConfig."""
        backend = ONNXBackend()
        model = SIRModel(name="M", input_shape=[1], layers=[])
        sir = SIR(model=model, training=None)
        result = backend.generate(sir, "out")
        assert "export_onnx.py" in result

    def test_export_script_uses_input_shape(self):
        backend = ONNXBackend()
        model = SIRModel(name="MyModel", input_shape=[3, 224, 224], layers=[])
        training = SIRTrainingConfig(optimizer="adam")
        task = SIRTask(name="t", model=model, training=training)
        files = backend.generate_for_task(task, "out")
        assert "[3, 224, 224]" in files["export_onnx.py"]


# ---------------------------------------------------------------------------
# main.py: compile_script, package_task, main CLI
# ---------------------------------------------------------------------------


class TestCompileScript:
    def _make_sir(self, with_tasks=True, with_data=False):
        model = SIRModel(
            name="TestModel",
            input_shape=[1, 28, 28],
            layers=[
                SIRLayer(type="conv2d", params={"filters": 32, "kernel": 3}),
                SIRLayer(type="flatten"),
                SIRLayer(type="dense", params={"_args": [10]}),
            ],
        )
        training = SIRTrainingConfig(optimizer="adam", batch_size=16, epochs=3)
        data = (
            SIRDataBlock(
                inputs=[{"name": "ds", "path": "/data"}],
                outputs=[{"name": "out", "path": "/output"}],
            )
            if with_data
            else None
        )

        sir = SIR()
        if with_tasks:
            sir.tasks = [
                SIRTask(name="task1", model=model, training=training, data=data)
            ]
        else:
            sir.model = model
            sir.training = training
            sir.data = data
        return sir

    @patch("sage_script.main.SageParser")
    @patch("sage_script.main.Converter")
    def test_compile_pytorch(self, mock_conv_cls, mock_parser_cls, tmp_path):
        sir = self._make_sir()
        mock_parser_cls.return_value.parse_file.return_value = "ast"
        mock_conv_cls.return_value.convert.return_value = sir

        compile_script(str(tmp_path / "test.sage"), str(tmp_path / "out"), "pytorch")

        task_dir = tmp_path / "out" / "task1"
        assert (task_dir / "MANIFEST.json").exists()
        manifest = json.loads((task_dir / "MANIFEST.json").read_text())
        assert manifest["entrypoint"] == "python3 main.py"
        assert manifest["resources"]["gpu"] == 1

    @patch("sage_script.main.SageParser")
    @patch("sage_script.main.Converter")
    def test_compile_onnx_backend(self, mock_conv_cls, mock_parser_cls, tmp_path):
        sir = self._make_sir()
        mock_parser_cls.return_value.parse_file.return_value = "ast"
        mock_conv_cls.return_value.convert.return_value = sir

        compile_script(str(tmp_path / "test.sage"), str(tmp_path / "out"), "onnx")

        manifest = json.loads(
            (tmp_path / "out" / "task1" / "MANIFEST.json").read_text()
        )
        assert manifest["entrypoint"] == "python3 export_onnx.py"

    @patch("sage_script.main.SageParser")
    @patch("sage_script.main.Converter")
    def test_compile_jax_backend(self, mock_conv_cls, mock_parser_cls, tmp_path):
        sir = self._make_sir()
        mock_parser_cls.return_value.parse_file.return_value = "ast"
        mock_conv_cls.return_value.convert.return_value = sir

        compile_script(str(tmp_path / "test.sage"), str(tmp_path / "out"), "jax")

        assert (tmp_path / "out" / "task1" / "MANIFEST.json").exists()

    @patch("sage_script.main.SageParser")
    @patch("sage_script.main.Converter")
    def test_compile_unknown_backend(self, mock_conv_cls, mock_parser_cls, tmp_path):
        sir = self._make_sir()
        mock_parser_cls.return_value.parse_file.return_value = "ast"
        mock_conv_cls.return_value.convert.return_value = sir

        with pytest.raises(ValueError, match="Unknown backend"):
            compile_script(
                str(tmp_path / "x.sage"), str(tmp_path / "out"), "tensorflow"
            )

    @patch("sage_script.main.SageParser")
    @patch("sage_script.main.Converter")
    def test_compile_legacy_single_task(self, mock_conv_cls, mock_parser_cls, tmp_path):
        """When SIR has no tasks but has model+training, create a default task."""
        sir = self._make_sir(with_tasks=False)
        mock_parser_cls.return_value.parse_file.return_value = "ast"
        mock_conv_cls.return_value.convert.return_value = sir

        compile_script(str(tmp_path / "test.sage"), str(tmp_path / "out"), "pytorch")

        assert (tmp_path / "out" / "default" / "MANIFEST.json").exists()

    @patch("sage_script.main.SageParser")
    @patch("sage_script.main.Converter")
    def test_compile_with_data_block(self, mock_conv_cls, mock_parser_cls, tmp_path):
        """Data block generates artifact sidecar JSON."""
        sir = self._make_sir(with_data=True)
        mock_parser_cls.return_value.parse_file.return_value = "ast"
        mock_conv_cls.return_value.convert.return_value = sir

        old_cwd = os.getcwd()
        try:
            os.chdir(str(tmp_path))
            compile_script(
                str(tmp_path / "test.sage"), str(tmp_path / "out"), "pytorch"
            )
            sidecar_path = tmp_path / ".sage" / "artifacts_task1.json"
            assert sidecar_path.exists()
            sidecar = json.loads(sidecar_path.read_text())
            assert "inputs" in sidecar
            assert "outputs" in sidecar
        finally:
            os.chdir(old_cwd)

    @patch("sage_script.main.SageParser")
    @patch("sage_script.main.Converter")
    def test_compile_distributed_manifest(
        self, mock_conv_cls, mock_parser_cls, tmp_path
    ):
        """Distributed training sets gpu=2 in manifest."""
        model = SIRModel(name="M", input_shape=[1, 28, 28], layers=[])
        training = SIRTrainingConfig(optimizer="adam", distributed=True)
        sir = SIR(tasks=[SIRTask(name="dist", model=model, training=training)])
        mock_parser_cls.return_value.parse_file.return_value = "ast"
        mock_conv_cls.return_value.convert.return_value = sir

        compile_script(str(tmp_path / "x.sage"), str(tmp_path / "out"), "pytorch")

        manifest = json.loads((tmp_path / "out" / "dist" / "MANIFEST.json").read_text())
        assert manifest["resources"]["gpu"] == 2


class TestPackageTask:
    def test_package_task(self, tmp_path):
        source_dir = tmp_path / "src"
        source_dir.mkdir()
        (source_dir / "main.py").write_text("print('hello')")

        output_file = str(tmp_path / "task.tar.gz")
        package_task(str(source_dir), output_file)

        assert os.path.exists(output_file)
        with tarfile.open(output_file, "r:gz") as tar:
            names = tar.getnames()
            assert any("main.py" in n for n in names)


class TestMainCLI:
    @patch("sage_script.main.compile_script")
    def test_compile_command(self, mock_compile):
        with patch(
            "sys.argv",
            [
                "sage_script",
                "compile",
                "test.sage",
                "-o",
                "out",
                "--backend",
                "pytorch",
            ],
        ):
            cli_main()
        mock_compile.assert_called_once_with("test.sage", "out", "pytorch")

    @patch("sage_script.main.package_task")
    @patch("sage_script.main.compile_script")
    def test_run_command(self, mock_compile, mock_package):
        with patch(
            "sys.argv", ["sage_script", "run", "test.sage", "--backend", "pytorch"]
        ):
            cli_main()
        mock_compile.assert_called_once_with("test.sage", "build_test", "pytorch")
        mock_package.assert_called_once_with("build_test", "task.tar.gz")

    @patch("sage_script.main.compile_script")
    def test_no_command(self, mock_compile):
        """When no subcommand is given, nothing is called."""
        with patch("sys.argv", ["sage_script"]):
            cli_main()
        mock_compile.assert_not_called()

    @patch("sage_script.main.compile_script")
    def test_compile_default_output(self, mock_compile):
        with patch("sys.argv", ["sage_script", "compile", "model.sage"]):
            cli_main()
        mock_compile.assert_called_once_with("model.sage", "build", "pytorch")
