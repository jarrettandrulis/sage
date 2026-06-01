import os
from unittest.mock import MagicMock, patch

import pytest
from sagent.system_info import get_config_labels


def test_get_config_labels_missing(tmp_path):
    """Test label gathering when CONFIG file is missing."""
    config_file = tmp_path / "CONFIG"
    # Ensure it doesn't exist
    labels = get_config_labels(str(config_file))
    assert labels == {}


def test_get_config_labels_present(tmp_path):
    """Test label gathering when CONFIG file has labels."""
    config_file = tmp_path / "CONFIG"
    config_file.write_text("SAGE_LABELS=region=us-west,hw=macmini\nOTHER_VAR=value")

    labels = get_config_labels(str(config_file))
    assert labels == {"region": "us-west", "hw": "macmini"}


def test_get_config_labels_malformed(tmp_path):
    """Test label gathering with malformed label string."""
    config_file = tmp_path / "CONFIG"
    config_file.write_text("SAGE_LABELS=invalid_format,good=label")

    labels = get_config_labels(str(config_file))
    assert labels == {"good": "label"}
