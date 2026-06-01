import os
import pytest
from unittest.mock import MagicMock, patch
from sage_script.main import compile_script


def test_compile_script_interface(tmp_path):
    """Test the high-level compiler entry point."""
    script_file = tmp_path / "model.sage"
    script_file.write_text("model M { input(1) }")
    output_dir = tmp_path / "out"

    # Mocking parser and backend to just test wiring
    with (
        patch("sage_script.main.SageParser") as mock_parser_class,
        patch("sage_script.main.Converter") as mock_conv_class,
        patch("sage_script.main.PyTorchBackend") as mock_backend_class,
    ):

        compile_script(str(script_file), str(output_dir), "pytorch")

        assert mock_parser_class.called
        assert mock_conv_class.called
        assert mock_backend_class.called
