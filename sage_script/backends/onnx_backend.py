from typing import Dict

from ..compiler.sir import SIR, SIRTask, SIRTrainingConfig
from .base import Backend


class ONNXBackend(Backend):
    """
    Generates code to export SIR models to ONNX.
    """

    def generate(self, sir: SIR, output_dir: str) -> Dict[str, str]:
        if not sir.model:
            return {}
        training = sir.training or SIRTrainingConfig(optimizer="adam")
        task = SIRTask(name="default", model=sir.model, training=training)
        return self.generate_for_task(task, output_dir)

    def generate_for_task(self, task: SIRTask, output_dir: str) -> Dict[str, str]:
        files = {}
        # Simple export script
        files["export_onnx.py"] = f"""
import torch
import torch.nn as nn
from model import {task.model.name}

model = {task.model.name}()
dummy_input = torch.randn(1, *{task.model.input_shape})
torch.onnx.export(model, dummy_input, "{task.model.name}.onnx")
print("Exported to {task.model.name}.onnx")
"""
        # Reuse pytorch model generation logic (simplified for MVP)
        from .pytorch_backend import PyTorchBackend

        files["model.py"] = PyTorchBackend()._generate_model(task.model)

        return files
