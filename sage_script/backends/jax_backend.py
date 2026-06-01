from typing import Dict

from ..compiler.sir import SIR, SIRModel, SIRTask
from .base import Backend


class JaxBackend(Backend):
    """
    Generates JAX/Flax code from SIR.
    """

    def generate(self, sir: SIR, output_dir: str) -> Dict[str, str]:
        # Legacy single-task support
        if not sir.model or not sir.training:
            return {}
        task = SIRTask(
            name="default", model=sir.model, training=sir.training, data=sir.data
        )
        return self.generate_for_task(task, output_dir)

    def generate_for_task(self, task: SIRTask, output_dir: str) -> Dict[str, str]:
        files = {}

        # 1. Generate model.py
        files["model.py"] = self._generate_model(task.model)

        # 2. Generate main.py (training loop outline)
        files["main.py"] = self._generate_training_loop(task)

        # 3. Generate requirements.txt
        files["requirements.txt"] = "jax\njaxlib\nflax\norbax-checkpoint\noptax\n"

        return files

    def _generate_model(self, model: SIRModel) -> str:
        code = [
            "import jax",
            "import jax.numpy as jnp",
            "from flax import linen as nn",
            "",
            f"class {model.name}(nn.Module):",
            "    @nn.compact",
            "    def __call__(self, x):",
        ]

        # Generate layers
        for layer in model.layers:
            layer_code = self._map_layer(layer.type, layer.params)
            if layer_code:
                code.append(f"        x = {layer_code}(x)")

        code.append("        return x")

        return "\n".join(code)

    def _map_layer(self, type_name: str, params: dict) -> str:
        """Map generic SIR layer to Flax linen Module."""
        args = params.get("_args", [])
        # kwargs = {k: v for k, v in params.items() if k != "_args"}

        name = type_name.lower()
        if name == "dense":
            features = args[0] if args else 128
            return f"nn.Dense(features={features})"

        if name == "flatten":
            return "lambda x: x.reshape((x.shape[0], -1))"

        if name == "conv2d":
            filters = params.get("filters", 32)
            kernel = params.get("kernel", 3)
            return f"nn.Conv(features={filters}, kernel_size=({kernel}, {kernel}))"

        if name == "relu":
            return "nn.relu"

        if name == "softmax":
            return "nn.softmax"

        if name == "maxpool":
            size = params.get("size", 2)
            return f"lambda x: nn.max_pool(x, window_shape=({size}, {size}), strides=({size}, {size}))"

        if name == "dropout":
            rate = args[0] if args else 0.5
            return f"nn.Dropout(rate={rate})"

        if name == "batchnorm":
            return "nn.BatchNorm(use_running_average=not train)"

        return f"# Unknown layer: {type_name}"

    def _generate_training_loop(self, task: SIRTask) -> str:
        t = task.training
        model_name = task.model.name

        code = [
            "import os",
            "import jax",
            "import jax.numpy as jnp",
            "from flax import linen as nn",
            "from flax.training import train_state",
            "import optax",
            "import orbax.checkpoint as orbax",
            "from model import " + model_name,
            "import requests",
            "import time",
            "import tarfile",
            "import io",
            "",
            "def upload_to_store(path):",
            "    store_url = os.environ.get('SAGE_STORE_URL')",
            "    task_id = os.environ.get('SAGE_TASK_ID')",
            "    auth_token = os.environ.get('SAGE_AUTH_TOKEN')",
            "    if not store_url or not task_id or not os.path.exists(path): return",
            "    try:",
            "        headers = {'Authorization': f'Bearer {auth_token}'} if auth_token else {}",
            "        if os.path.isfile(path):",
            "            with open(path, 'rb') as f:",
            "                requests.put(f'{store_url}/artifacts/{task_id}/{os.path.basename(path)}', data=f, headers=headers, timeout=30)",
            "        else:",
            "            tar_buffer = io.BytesIO()",
            "            with tarfile.open(fileobj=tar_buffer, mode='w:gz') as tar:",
            "                tar.add(path, arcname=os.path.basename(path))",
            "            requests.put(f'{store_url}/artifacts/{task_id}/{os.path.basename(path)}.tar.gz', data=tar_buffer.getvalue(), headers=headers, timeout=30)",
            "    except Exception: pass",
            "",
            "def download_from_store(path):",
            "    store_url = os.environ.get('SAGE_STORE_URL')",
            "    task_id = os.environ.get('SAGE_TASK_ID')",
            "    auth_token = os.environ.get('SAGE_AUTH_TOKEN')",
            "    if not store_url or not task_id or os.path.exists(path): return",
            "    try:",
            "        headers = {'Authorization': f'Bearer {auth_token}'} if auth_token else {}",
            "        resp = requests.get(f'{store_url}/artifacts/{task_id}/{os.path.basename(path)}', headers=headers, timeout=10, stream=True)",
            "        if resp.status_code == 200:",
            "            with open(path, 'wb') as f:",
            "                for chunk in resp.iter_content(chunk_size=8192): f.write(chunk)",
            "            return",
            "        resp = requests.get(f'{store_url}/artifacts/{task_id}/{os.path.basename(path)}.tar.gz', headers=headers, timeout=10)",
            "        if resp.status_code == 200:",
            "            with tarfile.open(fileobj=io.BytesIO(resp.content), mode='r:gz') as tar:",
            "                tar.extractall(path=os.path.dirname(os.path.abspath(path)))",
            "    except Exception: pass",
            "",
            "def create_train_state(rng, learning_rate):",
            f"    model = {model_name}()",
            "    params = model.init(rng, jnp.ones([1, 28, 28, 1]))['params']",
            f"    tx = optax.adam(learning_rate) if '{t.optimizer.lower()}' == 'adam' else optax.sgd(learning_rate)",
            "    return train_state.TrainState.create(apply_fn=model.apply, params=params, tx=tx)",
            "",
            "@jax.jit",
            "def train_step(state, batch):",
            "    def loss_fn(params):",
            "        logits = state.apply_fn({'params': params}, batch['image'])",
            "        loss = optax.softmax_cross_entropy_with_integer_labels(logits=logits, labels=batch['label']).mean()",
            "        return loss, logits",
            "    ",
            "    grad_fn = jax.value_and_grad(loss_fn, has_aux=True)",
            "    (loss, logits), grads = grad_fn(state.params)",
            "    state = state.apply_gradients(grads=grads)",
            "    return state, loss",
            "",
            "def train():",
            "    print('JAX Backend training start...')",
            f"    rng = jax.random.PRNGKey(0)",
            f"    state = create_train_state(rng, {t.learning_rate})",
            "",
            "    # Orbax checkpointer setup (Foundation)",
            "    download_from_store('checkpoints')",
            "    ckpt_mgr = orbax.CheckpointManager(",
            "        os.path.abspath('checkpoints'),",
            "        orbax.Checkpointer(orbax.PyTreeCheckpointHandler())",
            "    )",
            "",
            f"    for epoch in range({t.epochs}):",
            "        print(f'Epoch {epoch}')",
            "        # Training loop logic would go here",
            "        # ckpt_mgr.save(epoch, state)",
            "        # upload_to_store('checkpoints')",
            "        pass",
            "",
            "if __name__ == '__main__':",
            "    train()",
        ]

        return "\n".join(code)
