from typing import Dict

from ..compiler.sir import SIR, SIRModel, SIRTask
from .base import Backend


class PyTorchBackend(Backend):
    """
    Generates PyTorch code from SIR.
    Supports single-node and DistributedDataParallel (DDP) execution.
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

        # 2. Generate main.py (training loop)
        files["main.py"] = self._generate_training_loop(task)

        # 3. Generate requirements.txt
        # ROCm requires installing from the PyTorch ROCm index; CUDA uses the default index.
        files["requirements.txt"] = "torch>=2.0.0\ntorchvision\nrequests\n"
        files["install_deps.sh"] = self._generate_install_script()

        return files

    def _generate_model(self, model: SIRModel) -> str:
        code = ["import torch", "import torch.nn as nn\n"]
        code.append(f"class {model.name}(nn.Module):")
        code.append("    def __init__(self):")
        code.append("        super().__init__()")
        code.append("        self.layers = nn.Sequential(")

        # Generate layers
        for layer in model.layers:
            layer_code = self._map_layer(layer.type, layer.params)
            if layer_code:
                code.append(f"            {layer_code},")

        code.append("        )")
        code.append("")
        code.append("    def forward(self, x):")
        code.append("        return self.layers(x)")

        return "\n".join(code)

    def _map_layer(self, type_name: str, params: dict) -> str:
        """Map generic SIR layer to PyTorch nn.Module."""
        args = params.get("_args", [])
        kwargs = {k: v for k, v in params.items() if k != "_args"}

        # Helper to format args
        def fmt_args():
            arg_str = ", ".join(map(str, args))
            kwarg_str = ", ".join(f"{k}={v}" for k, v in kwargs.items())
            if arg_str and kwarg_str:
                return f"{arg_str}, {kwarg_str}"
            return arg_str or kwarg_str

        name = type_name.lower()
        if name == "dense":
            return f"nn.LazyLinear({args[0]})"

        if name == "flatten":
            return "nn.Flatten()"

        if name == "conv2d":
            return f"nn.LazyConv2d({kwargs.get('filters', 32)}, kernel_size={kwargs.get('kernel', 3)})"

        if name == "relu":
            return "nn.ReLU()"

        if name == "softmax":
            return "nn.Softmax(dim=1)"

        if name == "maxpool":
            return f"nn.MaxPool2d({kwargs.get('size', 2)})"

        if name == "dropout":
            return f"nn.Dropout({args[0] if args else 0.5})"

        if name == "batchnorm":
            return f"nn.LazyBatchNorm2d()"

        if name == "lstm":
            input_size = kwargs.get("input_size", 1)
            hidden = kwargs.get("hidden_size", 128)
            return f"nn.LSTM(input_size={input_size}, hidden_size={hidden}, batch_first=True)"

        if name == "transformer_encoder":
            dim = kwargs.get("d_model", 512)
            heads = kwargs.get("nhead", 8)
            layers = kwargs.get("num_layers", 6)
            return f"nn.TransformerEncoder(nn.TransformerEncoderLayer(d_model={dim}, nhead={heads}), num_layers={layers})"

        return f"# Unknown layer: {type_name}"

    def _generate_install_script(self) -> str:
        """Generate a shell script that installs PyTorch with the correct GPU backend."""
        return "\n".join(
            [
                "#!/bin/bash",
                "set -e",
                "",
                "# Detect GPU backend and install PyTorch from the correct index",
                "if [ -f /opt/rocm/.info/version ] || command -v rocminfo > /dev/null 2>&1; then",
                "    ROCM_VER=$(cat /opt/rocm/.info/version 2>/dev/null | grep -oE '^[0-9]+\\.[0-9]+' || echo '')",
                '    if [ -z "$ROCM_VER" ] && command -v rocminfo > /dev/null 2>&1; then',
                "        ROCM_VER=$(rocminfo 2>/dev/null | grep -oE 'ROCm-[0-9]+\\.[0-9]+' | head -1 | sed 's/ROCm-//')",
                "    fi",
                '    ROCM_INDEX="rocm${ROCM_VER:-7.2}"',
                '    echo "ROCm detected (${ROCM_VER:-unknown}) — installing PyTorch from $ROCM_INDEX index"',
                "    pip install torch torchvision --index-url https://download.pytorch.org/whl/$ROCM_INDEX",
                "elif command -v nvidia-smi > /dev/null 2>&1; then",
                "    CUDA_VER=$(nvcc --version 2>/dev/null | grep -oE 'V[0-9]+\\.[0-9]+' | sed 's/V//' || echo '')",
                '    if [ -z "$CUDA_VER" ]; then',
                "        CUDA_VER=$(nvidia-smi 2>/dev/null | grep -oE 'CUDA Version: [0-9]+\\.[0-9]+' | grep -oE '[0-9]+\\.[0-9]+')",
                "    fi",
                "    CUDA_INDEX=\"cu$(echo ${CUDA_VER:-13.1} | tr -d '.')\"",
                '    echo "NVIDIA detected (CUDA ${CUDA_VER:-unknown}) — installing PyTorch from $CUDA_INDEX index"',
                "    pip install torch torchvision --index-url https://download.pytorch.org/whl/$CUDA_INDEX",
                "else",
                '    echo "No GPU detected — installing CPU-only PyTorch"',
                "    pip install torch torchvision --index-url https://download.pytorch.org/whl/cpu",
                "fi",
                "pip install requests",
                "",
            ]
        )

    def _generate_training_loop(self, task: SIRTask) -> str:
        t = task.training
        model_name = task.model.name

        code = [
            "import os",
            "import torch",
            "import torch.nn as nn",
            "import torch.optim as optim",
            "from torch.utils.data import DataLoader",
            "from torchvision import datasets, transforms",
            "from model import " + model_name,
            "import requests",
            "import time",
            "",
        ]

        # Hardware Info Helper
        code.extend(
            [
                "def log_hardware_info():",
                "    if torch.cuda.is_available():",
                "        backend = 'ROCm/HIP' if getattr(torch.version, 'hip', None) else 'CUDA'",
                "        print(f'Detected {backend} backend')",
                "        for i in range(torch.cuda.device_count()):",
                "            print(f'  Device {i}: {torch.cuda.get_device_name(i)}')",
                "    else:",
                "        print('Using CPU backend')",
                "",
            ]
        )

        # Metrics Helper
        code.extend(
            [
                "def report_metrics(epoch, loss):",
                "    sage_server = os.environ.get('SAGE_SERVER_URL')",
                "    task_id = os.environ.get('SAGE_TASK_ID')",
                "    if not sage_server or not task_id: return",
                "    try:",
                "        requests.post(f'{sage_server}/tasks/{task_id}/status', json={",
                f"            'progress': int((epoch + 1) / {t.epochs} * 100),",
                "            'progress_message': f'Epoch {epoch}, Loss: {loss:.4f}'",
                "        }, timeout=2)",
                "    except Exception: pass",
                "",
                "def upload_to_store(file_path):",
                "    store_url = os.environ.get('SAGE_STORE_URL')",
                "    task_id = os.environ.get('SAGE_TASK_ID')",
                "    auth_token = os.environ.get('SAGE_AUTH_TOKEN')",
                "    if not store_url or not task_id: return",
                "    try:",
                "        with open(file_path, 'rb') as f:",
                "            headers = {'Authorization': f'Bearer {auth_token}'} if auth_token else {}",
                "            requests.put(f'{store_url}/artifacts/{task_id}/{os.path.basename(file_path)}', data=f, headers=headers, timeout=10)",
                "    except Exception: pass",
                "",
                "def download_from_store(file_path):",
                "    store_url = os.environ.get('SAGE_STORE_URL')",
                "    task_id = os.environ.get('SAGE_TASK_ID')",
                "    auth_token = os.environ.get('SAGE_AUTH_TOKEN')",
                "    if not store_url or not task_id or os.path.exists(file_path): return",
                "    try:",
                "        headers = {'Authorization': f'Bearer {auth_token}'} if auth_token else {}",
                "        resp = requests.get(f'{store_url}/artifacts/{task_id}/{os.path.basename(file_path)}', headers=headers, timeout=10, stream=True)",
                "        if resp.status_code == 200:",
                "            with open(file_path, 'wb') as f:",
                "                for chunk in resp.iter_content(chunk_size=8192): f.write(chunk)",
                "    except Exception: pass",
                "",
            ]
        )

        # DDP Setup
        if t.distributed:
            code.extend(
                [
                    "import torch.distributed as dist",
                    "from torch.nn.parallel import DistributedDataParallel as DDP",
                    "",
                    "def setup_ddp():",
                    "    dist.init_process_group(backend='nccl')",
                    "    torch.cuda.set_device(int(os.environ['LOCAL_RANK']))",
                    "",
                ]
            )

        code.append("def train():")
        code.append("    log_hardware_info()")
        if t.distributed:
            code.append("    setup_ddp()")
            code.append("    device = int(os.environ['LOCAL_RANK'])")
        else:
            code.append(
                "    device = torch.device('cuda' if torch.cuda.is_available() else 'cpu')"
            )

        code.append(f"    print(f'Training on {{device}}')")

        # Model Init
        code.append(f"    model = {model_name}().to(device)")

        # Precision Config
        code.append(f"    use_amp = {t.mixed_precision}")
        code.append(
            f"    scaler = torch.cuda.amp.GradScaler() if use_amp and torch.cuda.is_available() else None"
        )
        if t.precision == "float16":
            code.append("    amp_dtype = torch.float16")
        elif t.precision == "bfloat16":
            code.append("    amp_dtype = torch.bfloat16")
        else:
            code.append("    amp_dtype = torch.float32")

        if t.distributed:
            code.append("    model = DDP(model, device_ids=[device])")

        # Data
        code.append("    transform = transforms.Compose([transforms.ToTensor()])")

        # Dataset Selection
        if isinstance(t.dataset, dict):
            ds_type = t.dataset["type"]
            params = t.dataset["params"]
            args = params.get("_args", [])
            kwargs = {k: v for k, v in params.items() if k != "_args"}

            if ds_type == "ImageFolder":
                root = kwargs.get("root", args[0] if args else "./data")
                code.append(
                    f"    dataset = datasets.ImageFolder('{root}', transform=transform)"
                )
            elif ds_type == "CIFAR10":
                root = kwargs.get("root", "./data")
                code.append(
                    f"    dataset = datasets.CIFAR10('{root}', train=True, download=True, transform=transform)"
                )
            else:
                code.append(
                    "    dataset = datasets.MNIST('./data', train=True, download=True, transform=transform)"
                )
        elif isinstance(t.dataset, str) and t.dataset.lower() == "cifar10":
            code.append(
                "    dataset = datasets.CIFAR10('./data', train=True, download=True, transform=transform)"
            )
        else:
            code.append(
                "    dataset = datasets.MNIST('./data', train=True, download=True, transform=transform)"
            )

        code.extend(
            [
                "    sampler = torch.utils.data.distributed.DistributedSampler(dataset) if "
                + str(t.distributed)
                + " else None",
                f"    dataloader = DataLoader(dataset, batch_size={t.batch_size}, sampler=sampler, pin_memory=torch.cuda.is_available())",
            ]
        )

        # Optimizer
        if t.optimizer.lower() == "adam":
            code.append(
                f"    optimizer = optim.Adam(model.parameters(), lr={t.learning_rate})"
            )
        else:
            code.append(
                f"    optimizer = optim.SGD(model.parameters(), lr={t.learning_rate})"
            )

        code.append("    criterion = nn.CrossEntropyLoss()")

        # Checkpoint restoration
        code.append("    start_epoch = 0")
        code.append('    download_from_store("checkpoint.pt")')
        code.append('    if os.path.exists("checkpoint.pt"):')
        code.append('        print("Loading checkpoint from checkpoint.pt")')
        code.append(
            '        checkpoint = torch.load("checkpoint.pt", map_location=device)'
        )
        code.append("        model.load_state_dict(checkpoint['model_state_dict'])")
        code.append(
            "        optimizer.load_state_dict(checkpoint['optimizer_state_dict'])"
        )
        code.append("        start_epoch = checkpoint['epoch'] + 1")
        code.append("        print(f'Resuming from epoch {start_epoch}')")

        # Loop
        code.append(f"    for epoch in range(start_epoch, {t.epochs}):")
        if t.distributed:
            code.append("        dataloader.sampler.set_epoch(epoch)")

        code.extend(
            [
                "        model.train()",
                "        for batch_idx, (data, target) in enumerate(dataloader):",
                "            data, target = data.to(device, non_blocking=True), target.to(device, non_blocking=True)",
                "            optimizer.zero_grad()",
                "            if use_amp:",
                "                with torch.cuda.amp.autocast(dtype=amp_dtype):",
                "                    output = model(data)",
                "                    loss = criterion(output, target)",
                "                scaler.scale(loss).backward()",
                "                scaler.step(optimizer)",
                "                scaler.update()",
                "            else:",
                "                output = model(data)",
                "                loss = criterion(output, target)",
                "                loss.backward()",
                "                optimizer.step()",
                "",
                "            if batch_idx % 100 == 0:",
                "                print(f'Epoch {epoch}: {batch_idx}/{len(dataloader)} Loss: {loss.item()}')",
                "        report_metrics(epoch, loss.item())",
                "        # Save checkpoint",
                "        torch.save({",
                "            'epoch': epoch,",
                "            'model_state_dict': model.state_dict(),",
                "            'optimizer_state_dict': optimizer.state_dict(),",
                "            'loss': loss.item(),",
                '        }, "checkpoint.pt")',
                '        upload_to_store("checkpoint.pt")',
            ]
        )

        code.extend(["", "if __name__ == '__main__':", "    train()"])

        return "\n".join(code)
