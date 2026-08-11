"""Tests for name, version, email, python-requires, and dependency validation."""

from __future__ import annotations

import pytest

from pip_package_creator.validators import (
    LICENSES,
    normalize_module_name,
    python_requires_classifiers,
    suggest_keywords,
    validate_dependency_spec,
    validate_email,
    validate_package_name,
    validate_python_requires,
    validate_version,
)


@pytest.mark.parametrize(
    ("package_name", "module_name"),
    [
        ("demo-tool", "demo_tool"),
        ("My.Awesome-Package", "my_awesome_package"),
        ("simple", "simple"),
        ("tool2", "tool2"),
    ],
)
def test_normalize_module_name(package_name: str, module_name: str) -> None:
    assert normalize_module_name(package_name) == module_name


@pytest.mark.parametrize(
    "name",
    ["valid-name", "valid.name", "valid_name", "ValidName", "a1", "a" * 64],
)
def test_valid_package_names(name: str) -> None:
    ok, msg = validate_package_name(name)
    assert ok, msg


@pytest.mark.parametrize(
    "name",
    ["", "a", "x" * 65, "no spaces", "dash-at-end-", "-dash-start", ".dot", "pip", "test", "  "],
)
def test_invalid_package_names(name: str) -> None:
    ok, _ = validate_package_name(name)
    assert not ok


@pytest.mark.parametrize(
    "version", ["0.1.0", "1.2.3rc1", "2.0.0.dev1", "0.0.1", "v1.2.3", "1.0.0.0.0"]
)
def test_valid_versions(version: str) -> None:
    ok, msg = validate_version(version)
    assert ok, msg


@pytest.mark.parametrize("version", ["", "abc", "version 1"])
def test_invalid_versions(version: str) -> None:
    ok, _ = validate_version(version)
    assert not ok


@pytest.mark.parametrize("email", ["a@b.co", "first.last@example.com"])
def test_valid_emails(email: str) -> None:
    ok, msg = validate_email(email)
    assert ok, msg


@pytest.mark.parametrize("email", ["", "not-an-email", "a@b", "@b.co", "a b@c.co"])
def test_invalid_emails(email: str) -> None:
    ok, _ = validate_email(email)
    assert not ok


@pytest.mark.parametrize("value", [">=3.9", ">=3.8,<4.0", ">=3.10"])
def test_valid_python_requires(value: str) -> None:
    ok, msg = validate_python_requires(value)
    assert ok, msg


@pytest.mark.parametrize("value", ["", "3.9", "<=3.12"])
def test_invalid_python_requires(value: str) -> None:
    ok, _ = validate_python_requires(value)
    assert not ok


def test_python_requires_classifiers_contains_minimum() -> None:
    classifiers = python_requires_classifiers(">=3.9")
    assert "Programming Language :: Python :: 3.9" in classifiers
    assert "Programming Language :: Python :: 3.13" in classifiers


@pytest.mark.parametrize(
    ("spec", "valid"),
    [
        ("requests>=2.31", True),
        ("click>=8.0,<9", True),
        ("", False),
        ("not a requirement!!!", False),
    ],
)
def test_dependency_spec(spec: str, valid: bool) -> None:
    ok, _ = validate_dependency_spec(spec)
    assert ok is valid


def test_license_catalog_has_expected_keys() -> None:
    for key in ("MIT", "Apache-2.0", "BSD-3-Clause", "GPL-3.0-only", "ISC"):
        assert key in LICENSES
        assert LICENSES[key].spdx


def test_suggest_keywords() -> None:
    assert "demo" in suggest_keywords("my-demo-tool")
