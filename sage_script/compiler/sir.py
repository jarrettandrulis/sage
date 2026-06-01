from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Union


@dataclass
class SIRLayer:
    """Represents a generic layer in the model."""

    type: str
    params: Dict[str, Any] = field(default_factory=dict)


@dataclass
class SIRModel:
    """Represents the complete model architecture."""

    name: str
    input_shape: List[int]
    layers: List[SIRLayer]

    def estimate_parameters(self) -> int:
        """
        Estimate the number of parameters in the model.
        This uses heuristics for Lazy layers where input size isn't known yet.
        """
        total_params = 0
        # In a real profiler, we'd track shapes through layers.
        # Since we use Lazy layers, we'll use a conservative estimate or
        # ask the user for input shape (which we have in self.input_shape).

        current_shape = self.input_shape  # e.g. [1, 28, 28]

        for layer in self.layers:
            if layer.type == "conv2d":
                filters = layer.params.get("filters", 32)
                kernel = layer.params.get("kernel", 3)
                in_channels = current_shape[0]
                # params = (kernel * kernel * in_channels + 1) * filters
                total_params += (kernel * kernel * in_channels + 1) * filters
                # Update shape (simplified, assumes padding=same/stride=1)
                current_shape = [filters, current_shape[1], current_shape[2]]

            elif layer.type == "dense":
                units = layer.params.get("_args", [128])[0]
                # Flatten current shape if needed
                in_features = 1
                for dim in current_shape:
                    in_features *= dim
                total_params += (in_features + 1) * units
                current_shape = [units]

            elif layer.type == "flatten":
                in_features = 1
                for dim in current_shape:
                    in_features *= dim
                current_shape = [in_features]

            elif layer.type == "maxpool":
                size = layer.params.get("size", 2)
                current_shape = [
                    current_shape[0],
                    current_shape[1] // size,
                    current_shape[2] // size,
                ]

        return total_params

    def estimate_vram_usage(self, batch_size: int, dtype_size: int = 4) -> int:
        """
        Estimate VRAM usage in bytes.
        Calculates: (Params * dtype) + (Activations * batch_size * dtype)
        """
        params = self.estimate_parameters()
        param_memory = params * dtype_size

        # Estimate activations (very rough heuristic: sum of all layer outputs)
        activation_elements = 0
        current_shape = self.input_shape
        for layer in self.layers:
            # Simplified shape tracking
            if layer.type == "conv2d":
                filters = layer.params.get("filters", 32)
                current_shape = [filters, current_shape[1], current_shape[2]]
            elif layer.type == "dense":
                units = layer.params.get("_args", [128])[0]
                current_shape = [units]
            elif layer.type == "maxpool":
                size = layer.params.get("size", 2)
                current_shape = [
                    current_shape[0],
                    current_shape[1] // size,
                    current_shape[2] // size,
                ]

            elements = 1
            for d in current_shape:
                elements *= d
            activation_elements += elements

        activation_memory = activation_elements * batch_size * dtype_size

        # Total = model + activations + buffer (20% overhead)
        return int((param_memory + activation_memory) * 1.2)


@dataclass
class SIRTrainingConfig:
    """Represents the training strategy and hyperparameters."""

    optimizer: str
    batch_size: int = 32
    epochs: int = 10
    learning_rate: float = 0.001
    distributed: bool = False
    mixed_precision: bool = False
    precision: str = "float32"  # float32, float16, bfloat16
    device_preference: str = "auto"  # auto, cuda, rocm, cpu

    # Dataset config
    # dataset can be a string ("MNIST") or a dict ({'type': 'ImageFolder', 'params': {...}})
    dataset: Union[str, Dict[str, Any]] = "MNIST"


@dataclass
class SIRDataBlock:
    """Represents input and output artifact requirements."""

    inputs: List[Dict[str, Any]] = field(default_factory=list)
    outputs: List[Dict[str, Any]] = field(default_factory=list)


@dataclass
class SIRPythonBlock:
    """Represents an arbitrary block of Python code."""

    code: str


@dataclass
class SIRTask:
    """Represents a discrete unit of work."""

    name: str
    model: SIRModel
    training: SIRTrainingConfig
    data: Optional[SIRDataBlock] = None
    depends_on: List[str] = field(default_factory=list)
    python_blocks: List[SIRPythonBlock] = field(default_factory=list)


@dataclass
class SIR:
    """
    Sage Intermediate Representation.
    The output of the frontend and input to the backend.
    """

    model: Optional[SIRModel] = None
    training: Optional[SIRTrainingConfig] = None
    plugins: List[str] = field(default_factory=list)
    data: Optional[SIRDataBlock] = None
    tasks: List[SIRTask] = field(default_factory=list)
    python_blocks: List[SIRPythonBlock] = field(default_factory=list)
