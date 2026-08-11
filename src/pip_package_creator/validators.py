"""Validation helpers and the license catalog for the scaffolder.

Everything in this module is dependency-light (stdlib + ``packaging``) so it can
be unit-tested in isolation and reused by both the interactive wizard and the
non-interactive ``--answers`` path.
"""

from __future__ import annotations

import re
from importlib import resources

from packaging.requirements import InvalidRequirement, Requirement
from packaging.version import InvalidVersion, Version

# ---------------------------------------------------------------------------
# Package / module naming
# ---------------------------------------------------------------------------

# PEP 503 / PyPI normalization regex. PyPI normalizes names to lowercase and
# maps ``-`` to ``_``; we keep the same character set but also accept mixed case
# (PyPI stores it normalized anyway).
_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")

# Matches a Python-requires expression like ">=3.9", ">=3.8,<4.0", ">=3.10".
_PYTHON_REQUIRES_RE = re.compile(r">=\s*(\d+)\.(\d+)")


def normalize_module_name(package_name: str) -> str:
    """Turn a PyPI distribution name into a valid Python module name.

    Hyphens become underscores. Dots are legal in package names but are not
    valid in module names, so they become underscores too. The result is also
    lowercased to keep imports predictable.
    """
    return package_name.replace("-", "_").replace(".", "_").lower()


def validate_package_name(name: str) -> tuple[bool, str]:
    """Validate a PyPI distribution name.

    Returns ``(ok, message)``. ``message`` is empty when valid, otherwise it
    explains exactly what is wrong.
    """
    if not name or not name.strip():
        return False, "Package name cannot be empty."
    name = name.strip()
    if len(name) < 2:
        return False, "Package name must be at least 2 characters long."
    if len(name) > 64:
        return False, "Package name must be 64 characters or fewer."
    if not _NAME_RE.match(name):
        return (
            False,
            "Invalid characters. Use letters, digits, dots, underscores and "
            "hyphens; must start with a letter or digit.",
        )
    if name.startswith(("-", "_", ".")) or name.endswith(("-", "_", ".")):
        return False, "Package name cannot start or end with a dash, underscore, or dot."
    if name.lower() in _BANNED_NAMES:
        return False, f"The name {name!r} is reserved and cannot be used on PyPI."
    return True, ""


# A handful of names that must never be used for a distribution.
_BANNED_NAMES = frozenset(
    {
        "pip",
        "setuptools",
        "wheel",
        "pypi",
        "python",
        "test",
        "tests",
        "setup",
        "build",
        "dist",
        "src",
        "docs",
        "examples",
        "example",
        "sample",
        "package",
        "project",
    }
)


# ---------------------------------------------------------------------------
# Versions
# ---------------------------------------------------------------------------


def validate_version(version: str) -> tuple[bool, str]:
    """Validate a PEP 440 version string."""
    version = version.strip()
    if not version:
        return False, "Version cannot be empty."
    try:
        Version(version)
    except InvalidVersion:
        return False, (
            f"{version!r} is not a valid PEP 440 version. Examples: 0.1.0, 1.2.3, 1.2.3rc1."
        )
    return True, ""


def suggest_next_version(current: str) -> str:
    """Given a valid PEP 440 version, suggest a safe next patch bump."""
    try:
        v = Version(current)
    except InvalidVersion:
        return "0.1.0"
    parts = [p for p in v.release]
    while len(parts) < 3:
        parts.append(0)
    parts[2] += 1
    return ".".join(str(p) for p in parts)


# ---------------------------------------------------------------------------
# Emails
# ---------------------------------------------------------------------------


def validate_email(email: str) -> tuple[bool, str]:
    """Lightweight email sanity check (not a full RFC 5322 parser)."""
    email = email.strip()
    if not email:
        return False, "Email cannot be empty."
    if not _EMAIL_RE.match(email):
        return False, f"{email!r} does not look like a valid email address."
    return True, ""


# ---------------------------------------------------------------------------
# Python requires
# ---------------------------------------------------------------------------


def validate_python_requires(value: str) -> tuple[bool, str]:
    """Validate a ``python_requires`` expression."""
    value = value.strip()
    if not value:
        return False, "Python requires cannot be empty."
    if not _PYTHON_REQUIRES_RE.search(value):
        return (
            False,
            "python_requires must include a minimum like '>=3.9' (e.g. '>=3.9' or '>=3.9,<4.0').",
        )
    return True, ""


def parse_python_requires(value: str) -> dict[str, str | None]:
    """Extract the minimum supported Python (and upper bound) from requires.

    Returns keys ``min`` ("3.9"), ``max`` ("4.0" or None).
    """
    m = _PYTHON_REQUIRES_RE.search(value)
    if not m:
        return {"min": "3.9", "max": None}
    minimum = f"{m.group(1)}.{m.group(2)}"
    maximum: str | None = None
    upper = re.search(r"<\s*(\d+(?:\.\d+)?)", value)
    if upper:
        maximum = upper.group(1)
    return {"min": minimum, "max": maximum}


def python_requires_classifiers(value: str) -> list[str]:
    """Produce ``Programming Language :: Python :: X.Y`` classifiers."""
    data = parse_python_requires(value)
    minimum = data["min"]
    assert minimum is not None
    maximum = data["max"]
    min_major, min_minor = (int(p) for p in minimum.split("."))
    end_major = int(maximum.split(".")[0]) if maximum else min_major + 1
    classifiers: list[str] = []
    for major in range(min_major, end_major):
        start = min_minor if major == min_major else 0
        known = {3: 14, 2: 7}.get(major, start)
        for minor in range(start, known + 1):
            classifiers.append(f"Programming Language :: Python :: {major}.{minor}")
    classifiers.append(f"Programming Language :: Python :: {min_major}")
    return classifiers


# ---------------------------------------------------------------------------
# Dependencies
# ---------------------------------------------------------------------------


def validate_dependency_spec(spec: str) -> tuple[bool, str]:
    """Validate a single dependency spec string (PEP 508 requirement)."""
    spec = spec.strip()
    if not spec:
        return False, "Dependency spec cannot be empty."
    try:
        Requirement(spec)
    except InvalidRequirement as exc:
        return False, f"{spec!r} is not a valid requirement: {exc}"
    return True, ""


# ---------------------------------------------------------------------------
# License catalog
# ---------------------------------------------------------------------------


class LicenseInfo:
    """Static metadata about a supported license."""

    def __init__(
        self,
        key: str,
        spdx: str,
        name: str,
        classifier: str,
        filename: str,
    ) -> None:
        self.key = key
        self.spdx = spdx
        self.name = name
        self.classifier = classifier
        self.filename = filename

    @property
    def label(self) -> str:
        return f"{self.key} ({self.name})"

    def text(self) -> str:
        """Return the full license text embedded in this package."""
        ref = resources.files("pip_package_creator") / "licenses" / self.filename
        return ref.read_text(encoding="utf-8")


LICENSES: dict[str, LicenseInfo] = {}
for _meta in [
    ("MIT", "MIT", "MIT License", "License :: OSI Approved :: MIT License", "mit.txt"),
    (
        "Apache-2.0",
        "Apache-2.0",
        "Apache License 2.0",
        "License :: OSI Approved :: Apache Software License",
        "apache-2.0.txt",
    ),
    (
        "BSD-3-Clause",
        "BSD-3-Clause",
        "BSD 3-Clause License",
        "License :: OSI Approved :: BSD License",
        "bsd-3-clause.txt",
    ),
    (
        "GPL-3.0-only",
        "GPL-3.0-only",
        "GNU General Public License v3",
        "License :: OSI Approved :: GNU General Public License v3 (GPLv3)",
        "gpl-3.0-only.txt",
    ),
    (
        "LGPL-3.0-only",
        "LGPL-3.0-only",
        "GNU Lesser General Public License v3",
        "License :: OSI Approved :: GNU Lesser General Public License v3 (LGPLv3)",
        "lgpl-3.0-only.txt",
    ),
    ("ISC", "ISC", "ISC License", "License :: OSI Approved :: ISC License (ISCL)", "isc.txt"),
    (
        "MPL-2.0",
        "MPL-2.0",
        "Mozilla Public License 2.0",
        "License :: OSI Approved :: Mozilla Public License 2.0 (MPL 2.0)",
        "mpl-2.0.txt",
    ),
    (
        "CC0-1.0",
        "CC0-1.0",
        "Creative Commons Zero v1.0 Universal",
        "License :: OSI Approved :: Creative Commons Zero v1.0 Universal",
        "cc0-1.0.txt",
    ),
]:
    LICENSES[_meta[0]] = LicenseInfo(*_meta)


def license_choices() -> list[str]:
    return [info.label for info in LICENSES.values()]


def license_key_from_label(label: str) -> str:
    """Map a wizard label like ``MIT (MIT License)`` back to its short key."""
    for key, info in LICENSES.items():
        if info.label == label:
            return key
    return label  # already a key


# ---------------------------------------------------------------------------
# Misc derived helpers
# ---------------------------------------------------------------------------


def suggest_keywords(package_name: str) -> list[str]:
    """Derive a sensible keyword list from the package name."""
    words = re.split(r"[-_.]+", package_name.lower())
    words = [w for w in words if w and w not in ("py", "python", "lib", "tool")]
    return words or ["python"]
