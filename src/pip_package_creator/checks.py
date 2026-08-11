"""Environment checks and live PyPI lookups.

All network access goes through the stdlib ``urllib`` with a short timeout and
a graceful fallback, so the tool never hard-fails because of a flaky network.
"""

from __future__ import annotations

import json
import shutil
import sys
import urllib.error
import urllib.parse
import urllib.request

_PYPI_JSON_URL = "https://pypi.org/pypi/{name}/json"


def check_pypi_availability(name: str, timeout: float = 5.0) -> tuple[bool | None, str | None]:
    """Check whether a package name is available on PyPI.

    Returns ``(available, error)``:

    * ``(True, None)``  — the name is free to use.
    * ``(False, None)`` — the name is already taken (message explains why).
    * ``(None, msg)``   — the check could not be performed (offline, etc).
    """
    if not name:
        return None, "No name given."
    url = _PYPI_JSON_URL.format(name=urllib.parse.quote(name))
    request = urllib.request.Request(
        url, headers={"User-Agent": "pip-package-creator/0.1 (scaffold checker)"}
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            data = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            return True, None
        return None, f"PyPI answered with HTTP {exc.code}."
    except urllib.error.URLError as exc:
        return None, f"Could not reach PyPI: {exc.reason}"
    except (TimeoutError, OSError) as exc:
        return None, f"Could not reach PyPI: {exc}"
    except ValueError as exc:
        return None, f"PyPI returned unexpected data: {exc}"

    latest = (data.get("info") or {}).get("version")
    summary = "unavailable to check" if latest is None else f"latest version {latest}"
    return False, f"Name already taken on PyPI ({summary})."


# ---------------------------------------------------------------------------
# Tool detection
# ---------------------------------------------------------------------------


def command_available(command: str) -> bool:
    """Return True if ``command`` is on the PATH."""
    return shutil.which(command) is not None


def git_available() -> bool:
    return command_available("git")


def github_cli_available() -> bool:
    return command_available("gh")


def build_module_available() -> bool:
    """Check that ``python -m build`` is importable (best-effort)."""
    try:
        __import__("build")
        return True
    except ImportError:
        return False


def detect_environment() -> dict:
    """Return a snapshot of the machine's capabilities for the wizard summary."""
    import platform

    return {
        "os": platform.system(),
        "python": platform.python_version(),
        "executable": sys.executable,
        "git": git_available(),
        "github_cli": github_cli_available(),
        "build_module": build_module_available(),
    }
