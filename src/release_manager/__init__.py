"""Release Manager package.

Automates GitHub release creation and Jira version management.
"""

from importlib.metadata import PackageNotFoundError, version

# Package version (syncs automatically with pyproject.toml)
try:
    __version__ = version("release-manager")
except PackageNotFoundError:
    __version__ = "0.0.0"  # fallback if not installed via pip

# Public API (optional, only if you want to expose these directly)
from .cli import main as release  # pylint: disable=import-outside-toplevel,wrong-import-position

__all__ = ["release", "__version__"]
