import pytest
from sage_script.backends.pytorch_backend import PyTorchBackend
from sage_script.compiler.sir import SIRModel, SIRTrainingConfig, SIRTask, SIRLayer


def test_pytorch_checkpointing_generation():
    backend = PyTorchBackend()
    model = SIRModel(
        name="TestModel",
        input_shape=[1, 28, 28],
        layers=[SIRLayer(type="conv2d", params={"filters": 32, "kernel": 3})],
    )
    training = SIRTrainingConfig(optimizer="adam", epochs=5, learning_rate=0.001)
    task = SIRTask(name="test_task", model=model, training=training)

    generated_files = backend.generate_for_task(task, "output")
    main_py = generated_files["main.py"]

    # Check for checkpoint loading logic
    assert 'if os.path.exists("checkpoint.pt"):' in main_py
    assert 'torch.load("checkpoint.pt"' in main_py

    # Check for checkpoint saving logic
    assert "torch.save" in main_py
    assert '"checkpoint.pt"' in main_py
    assert "state_dict()" in main_py


def test_jax_backend_generation():
    from sage_script.backends.jax_backend import JaxBackend

    backend = JaxBackend()
    model = SIRModel(
        name="JAXModel",
        input_shape=[1, 28, 28, 1],
        layers=[SIRLayer(type="dense", params={"_args": [10]})],
    )
    training = SIRTrainingConfig(optimizer="adam", epochs=3, learning_rate=0.01)
    task = SIRTask(name="jax_task", model=model, training=training)

    generated_files = backend.generate_for_task(task, "output")

    # Verify model.py
    model_py = generated_files["model.py"]
    assert "class JAXModel(nn.Module):" in model_py
    assert "nn.Dense(features=10)" in model_py

    # Verify main.py
    main_py = generated_files["main.py"]
    assert "import jax" in main_py
    assert "import optax" in main_py
    assert "orbax.checkpoint" in main_py
    assert "ckpt_mgr = orbax.CheckpointManager" in main_py


def test_jax_backend_exists():
    from sage_script.backends.jax_backend import JaxBackend

    backend = JaxBackend()
    assert backend is not None
