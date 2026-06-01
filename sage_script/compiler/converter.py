from typing import Optional

from .parser import DataBlock, ModelBlock, PythonBlock, Script, TrainBlock
from .sir import (
    SIR,
    SIRDataBlock,
    SIRLayer,
    SIRModel,
    SIRPythonBlock,
    SIRTask,
    SIRTrainingConfig,
)


class Converter:
    """Converts AST to SIR."""

    def convert(self, script: Script) -> SIR:
        # Convert Global Data
        sir_data = self._convert_data(script.data) if script.data else None

        # Convert Global Model
        sir_model = self._convert_model(script.model) if script.model else None

        # Convert Global Training Config
        sir_training = self._convert_training(script.train) if script.train else None

        # Convert Global Python Blocks
        sir_python_blocks = [
            self._convert_python_block(pb) for pb in script.python_blocks
        ]

        # Convert Tasks
        sir_tasks = []
        for t in script.tasks:
            # Merge task data with global data
            task_data = self._merge_data(
                sir_data, self._convert_data(t.data) if t.data else None
            )

            task_python_blocks = [
                self._convert_python_block(pb) for pb in t.python_blocks
            ]

            sir_tasks.append(
                SIRTask(
                    name=t.name,
                    model=self._convert_model(t.model),
                    training=self._convert_training(t.train),
                    data=task_data,
                    depends_on=t.depends_on,
                    python_blocks=task_python_blocks,
                )
            )

        return SIR(
            model=sir_model,
            training=sir_training,
            plugins=script.plugins,
            data=sir_data,
            tasks=sir_tasks,
            python_blocks=sir_python_blocks,
        )

    def _merge_data(
        self, global_data: Optional[SIRDataBlock], task_data: Optional[SIRDataBlock]
    ) -> Optional[SIRDataBlock]:
        if not global_data:
            return task_data
        if not task_data:
            return global_data

        # Helper to merge lists of dicts based on a key
        def merge_lists(global_list, task_list, key):
            merged = {item[key]: item for item in global_list}
            for item in task_list:
                merged[item[key]] = item  # Task overrides global
            return list(merged.values())

        # For inputs, use 'path' as unique identifier (cannot mount two things to same path)
        merged_inputs = merge_lists(global_data.inputs, task_data.inputs, "path")

        # For outputs, use 'path' as unique identifier
        merged_outputs = merge_lists(global_data.outputs, task_data.outputs, "path")

        return SIRDataBlock(inputs=merged_inputs, outputs=merged_outputs)

    def _convert_model(self, model: ModelBlock) -> SIRModel:
        layers = []
        for layer in model.layers:
            layers.append(SIRLayer(type=layer.name, params=layer.args))

        return SIRModel(name=model.name, input_shape=model.input_shape, layers=layers)

    def _convert_training(self, train: TrainBlock) -> SIRTrainingConfig:
        tc = train.config
        dataset_config = tc.get("dataset", "MNIST")

        return SIRTrainingConfig(
            optimizer=tc.get("optimizer", "adam"),
            batch_size=tc.get("batch_size", 32),
            epochs=tc.get("epochs", 10),
            learning_rate=tc.get("lr", 0.001),
            distributed=tc.get("distributed", False),
            mixed_precision=tc.get("mixed_precision", False)
            or tc.get("precision") in ["float16", "bfloat16"],
            precision=tc.get("precision", "float32"),
            device_preference=tc.get("device", "auto"),
            dataset=dataset_config,
        )

    def _convert_data(self, data: DataBlock) -> SIRDataBlock:
        return SIRDataBlock(inputs=data.inputs, outputs=data.outputs)

    def _convert_python_block(self, pb: PythonBlock) -> SIRPythonBlock:
        return SIRPythonBlock(code=pb.code)
