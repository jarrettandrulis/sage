import importlib
import logging
from typing import Dict

logger = logging.getLogger(__name__)


class PluginRegistry:
    """Registry for Sage Script plugins."""

    _backends: Dict[str, str] = {}
    _loaded_plugins: set = set()

    @classmethod
    def register_backend(cls, name: str, backend_class_path: str):
        """Register a backend for a plugin."""
        cls._backends[name] = backend_class_path
        logger.info(f"Registered backend '{name}' -> {backend_class_path}")

    @classmethod
    def load_plugin(cls, name: str):
        """Dynamically load a plugin module."""
        if name in cls._loaded_plugins:
            return

        try:
            # Try to import sage_script.plugins.{name}
            importlib.import_module(f"sage_script.plugins.{name}")
            cls._loaded_plugins.add(name)
            logger.info(f"Loaded plugin: {name}")
        except ImportError as e:
            logger.error(f"Failed to load plugin '{name}': {e}")
            raise ImportError(f"Plugin '{name}' not found.") from e

    @classmethod
    def get_backend(cls, name: str) -> str:
        """Get the backend class path for a plugin name."""
        if name not in cls._backends:
            # Try to load it if not registered
            cls.load_plugin(name)

        backend = cls._backends.get(name)
        if not backend:
            raise KeyError(f"Backend '{name}' not found after loading plugin.")
        return backend

    @classmethod
    def list_plugins(cls) -> list:
        """List all loaded plugins."""
        return list(cls._loaded_plugins)
