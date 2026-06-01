from abc import ABC, abstractmethod
from typing import Dict

from ..compiler.sir import SIR, SIRTask


class Backend(ABC):
    """Abstract base class for Sage Script backends."""

    @abstractmethod
    def generate(self, sir: SIR, output_dir: str) -> Dict[str, str]:
        """Generate code for legacy single-task scripts."""
        pass

    @abstractmethod
    def generate_for_task(self, task: SIRTask, output_dir: str) -> Dict[str, str]:
        """Generate code for a specific task."""
        pass
