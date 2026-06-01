from sage_script.compiler.plugins import PluginRegistry

# Register JAX backend when this module is loaded
PluginRegistry.register_backend("jax", "sage_script.backends.jax_backend.JaxBackend")
