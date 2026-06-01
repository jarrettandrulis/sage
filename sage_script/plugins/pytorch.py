from sage_script.compiler.plugins import PluginRegistry

# Register PyTorch backend when this module is loaded
PluginRegistry.register_backend(
    "pytorch", "sage_script.backends.pytorch_backend.PyTorchBackend"
)
