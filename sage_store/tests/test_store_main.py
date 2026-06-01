import os
import pytest
from unittest.mock import MagicMock, patch
from sage_store.main import main


@pytest.mark.asyncio
async def test_store_main_help():
    """Test store main entry point with help."""
    with patch("sys.argv", ["sage-store", "--help"]), pytest.raises(SystemExit) as e:
        await main()
    assert e.value.code == 0


@pytest.mark.asyncio
async def test_store_main_invalid_arg():
    """Test store main entry point with invalid args."""
    with (
        patch("sys.argv", ["sage-store", "--invalid-arg"]),
        pytest.raises(SystemExit) as e,
    ):
        await main()
    assert e.value.code != 0
