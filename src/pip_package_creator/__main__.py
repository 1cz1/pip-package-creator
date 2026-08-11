"""Allow running the wizard with ``python -m pip_package_creator``."""

from __future__ import annotations

from .cli import app

if __name__ == "__main__":
    app()
