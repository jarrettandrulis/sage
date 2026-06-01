"""
Sagent - Agent for registering compute nodes with Sage Server.
"""

from pathlib import Path

# Try to read version from VERSION file
try:
    version_file = Path(__file__).parent.parent / "VERSION"
    if version_file.exists():
        __version__ = version_file.read_text().strip()
    else:
        __version__ = "1.1.0"
except:
    __version__ = "1.1.0"
